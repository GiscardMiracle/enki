"""Accounts: created only by staff with users.manage, one by one or from a CSV file. No self sign-up."""
import csv
import io
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import auth, db, mailer, naming
from ..auth import PUBLIC_USER_FIELDS, Viewer

router = APIRouter(prefix="/api/users", tags=["users"])
manage = auth.require("users.manage")

Kind = Literal["staff", "student"]
MAX_IMPORT_ROWS = 2000


class UserIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    github_login: str = Field(default="", max_length=39)
    username: str = Field(default="", max_length=64)  # empty = firstname.lastname
    kind: Kind
    groups: list[int] = Field(default_factory=list)
    send_invite: bool = True


class UserPatch(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    github_login: str | None = Field(default=None, max_length=39)
    username: str | None = Field(default=None, max_length=64)
    active: bool | None = None


# ---------------- validation ----------------

def _email(value: str) -> str:
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized
    except EmailNotValidError as e:
        raise ValueError(f"invalid email: {e}") from None


def _github(value: str) -> str | None:
    value = value.strip().lstrip("@")
    if value.startswith(("https://github.com/", "github.com/")):
        value = value.rstrip("/").rsplit("/", 1)[-1]
    if not value:
        return None
    if not naming.valid_github(value):
        raise ValueError(f"invalid GitHub username: {value!r}")
    return value


def _taken(c: db.Conn, column: str, value: str, except_id: int | None = None) -> bool:
    r = db.row(c, f"SELECT id FROM users WHERE {column}=?", value)
    return bool(r) and r["id"] != except_id


def _prepare(c: db.Conn, data: UserIn) -> dict:
    """Validates one account against the database. Raises ValueError with a readable message."""
    first, last = data.first_name.strip(), data.last_name.strip()
    email = _email(data.email)
    github = _github(data.github_login)
    if data.username.strip():
        username = data.username.strip().lower()
        if not naming.valid_username(username):
            raise ValueError(f"invalid username: {username!r} (lowercase letters, digits, '.' and '-')")
        if _taken(c, "username", username):
            raise ValueError(f"username {username} is already used")
    else:
        username = naming.unique_username(naming.default_username(first, last), lambda n: _taken(c, "username", n))
    if _taken(c, "email", email):
        raise ValueError(f"email {email} is already used")
    if github and _taken(c, "github_login", github):
        raise ValueError(f"GitHub username {github} is already linked to another account")
    return {"username": username, "first_name": first, "last_name": last, "email": email,
            "github_login": github, "kind": data.kind}


def _check_groups(c: db.Conn, kind: str, group_ids: list[int]) -> None:
    want = "staff" if kind == "staff" else "students"
    for gid in set(group_ids):
        g = db.row(c, "SELECT kind, name FROM groups WHERE id=?", gid)
        if not g:
            raise ValueError(f"group {gid} does not exist")
        if g["kind"] != want:
            raise ValueError(f"group {g['name']} is a {g['kind']} group: it cannot hold {kind} accounts")


def _insert(c: db.Conn, actor: Viewer, u: dict, group_ids: list[int]) -> int:
    uid = c.execute(
        "INSERT INTO users (username, first_name, last_name, email, github_login, kind, created_at, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        u["username"], u["first_name"], u["last_name"], u["email"], u["github_login"], u["kind"], db.now(), actor.id,
    ).lastrowid
    for gid in set(group_ids):
        c.execute("INSERT INTO group_members (group_id, user_id, added_at) VALUES (?, ?, ?)", gid, uid, db.now())
    db.audit(c, actor.id, "user.create", u["username"], u["kind"])
    return uid


# ---------------- routes ----------------

@router.get("")
def list_users(v: Viewer = Depends(manage)):
    with db.read() as c:
        users = db.rows(c, f"SELECT {PUBLIC_USER_FIELDS} FROM users ORDER BY kind, last_name, first_name")
        members = db.rows(c, "SELECT user_id, group_id FROM group_members")
    by_user: dict[int, list[int]] = {}
    for m in members:
        by_user.setdefault(m["user_id"], []).append(m["group_id"])
    for u in users:
        u["groups"] = by_user.get(u["id"], [])
        u["is_owner"] = bool(u["is_owner"])
        u["has_password"] = bool(u["has_password"])
        u["active"] = bool(u["active"])
    return users


@router.get("/suggest-username")
def suggest_username(first_name: str, last_name: str, v: Viewer = Depends(manage)):
    try:
        base = naming.default_username(first_name, last_name)
    except ValueError:
        return {"username": ""}
    with db.read() as c:
        return {"username": naming.unique_username(base, lambda n: _taken(c, "username", n))}


@router.post("")
async def create_user(body: UserIn, v: Viewer = Depends(manage)):
    with db.tx() as c:
        try:
            u = _prepare(c, body)
            _check_groups(c, body.kind, body.groups)
        except ValueError as e:
            raise HTTPException(400, str(e)[:1].upper() + str(e)[1:])
        uid = _insert(c, v, u, body.groups)
        link = auth.issue_link(c, uid, "invite")
    sent = await auth.send_invite(u, link) if body.send_invite else False
    # Without mail the admin hands the link over themselves.
    return {"id": uid, "username": u["username"], "mailed": sent, "link": None if sent else link}


def _read_csv(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise HTTPException(400, "The file is empty.")
    aliases = {
        "first_name": {"first_name", "firstname", "first name", "prenom", "prénom"},
        "last_name": {"last_name", "lastname", "last name", "nom", "name"},
        "email": {"email", "mail", "e-mail"},
        "github_login": {"github", "github_login", "github username", "github_username"},
        "username": {"username", "login"},
        "groups": {"groups", "group"},
    }
    cols = {}
    for f in reader.fieldnames:
        key = (f or "").strip().lower()
        for target, names in aliases.items():
            if key in names:
                cols[f] = target
    missing = {"first_name", "last_name", "email"} - set(cols.values())
    if missing:
        raise HTTPException(400, f"Missing column(s): {', '.join(sorted(missing))}. "
                                 "Expected header: first_name,last_name,email,github[,username][,groups]")
    out = []
    for i, r in enumerate(reader, start=2):
        if i - 1 > MAX_IMPORT_ROWS:
            raise HTTPException(400, f"At most {MAX_IMPORT_ROWS} rows per file.")
        row = {t: (r.get(src) or "").strip() for src, t in cols.items()}
        if not any(row.values()):
            continue
        row["line"] = i
        out.append(row)
    return out


@router.post("/import")
async def import_users(
    file: UploadFile = File(...),
    kind: Kind = Form(...),
    groups: str = Form(""),                   # group ids, comma separated, added to every row
    dry_run: bool = Form(True),
    send_invites: bool = Form(True),
    v: Viewer = Depends(manage),
):
    """CSV import. dry_run=1 returns what would happen; then the same file is sent with dry_run=0.
    Valid rows are created even if others fail; each row reports its own error."""
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(400, "File too large (2 MB max).")
    rows = _read_csv(raw)
    common = [int(x) for x in groups.split(",") if x.strip().isdigit()]
    report, created = [], []
    with db.tx() as c:
        slugs = {g["slug"].lower(): g["id"] for g in db.rows(c, "SELECT id, slug FROM groups")}
        try:
            _check_groups(c, kind, common)
        except ValueError as e:
            raise HTTPException(400, str(e))
        seen: set[str] = set()
        for r in rows:
            entry = {"line": r["line"], "first_name": r.get("first_name", ""), "last_name": r.get("last_name", ""),
                     "email": r.get("email", "")}
            try:
                extra = []
                for s in (r.get("groups") or "").replace("|", " ").replace(",", " ").split():
                    if s.lower() not in slugs:
                        raise ValueError(f"unknown group {s!r}")
                    extra.append(slugs[s.lower()])
                gids = common + extra
                _check_groups(c, kind, gids)
                data = UserIn(first_name=r.get("first_name") or "-", last_name=r.get("last_name") or "-",
                              email=r.get("email", ""), github_login=r.get("github_login", ""),
                              username=r.get("username", ""), kind=kind, groups=gids)
                if not r.get("first_name") or not r.get("last_name"):
                    raise ValueError("first and last name are required")
                u = _prepare(c, data)
                # Duplicates inside the file itself.
                for key in (u["username"], u["email"].lower(), (u["github_login"] or "").lower()):
                    if key and key in seen:
                        raise ValueError(f"{key} appears twice in the file")
                for key in (u["username"], u["email"].lower(), (u["github_login"] or "").lower()):
                    if key:
                        seen.add(key)
                entry.update(username=u["username"], github_login=u["github_login"], status="ok")
                if not dry_run:
                    uid = _insert(c, v, u, gids)
                    created.append((u, auth.issue_link(c, uid, "invite")))
            except ValueError as e:
                entry.update(status="error", error=str(e))
            report.append(entry)
        if dry_run:
            # Usernames are only reserved by inserting: roll everything back.
            raise _DryRun(report)
    links = []
    for u, link in created:
        sent = await auth.send_invite(u, link) if send_invites else False
        links.append({"username": u["username"], "email": u["email"], "mailed": sent, "link": None if sent else link})
    return {"dry_run": False, "rows": report, "created": links}


class _DryRun(Exception):
    def __init__(self, report: list[dict]):
        self.report = report


def dry_run_handler(_, exc: _DryRun):
    from fastapi.responses import JSONResponse
    return JSONResponse({"dry_run": True, "rows": exc.report, "created": []})


def _target(c: db.Conn, uid: int, v: Viewer) -> dict:
    u = db.row(c, "SELECT * FROM users WHERE id=?", uid)
    if not u:
        raise HTTPException(404, "Account not found.")
    if u["is_owner"] and not v.access.is_owner:
        raise HTTPException(403, "The owner account can only be changed by the owner.")
    return u


@router.patch("/{uid}")
def update_user(uid: int, body: UserPatch, v: Viewer = Depends(manage)):
    with db.tx() as c:
        u = _target(c, uid, v)
        changes: dict = {}
        try:
            if body.first_name is not None:
                changes["first_name"] = body.first_name.strip()
            if body.last_name is not None:
                changes["last_name"] = body.last_name.strip()
            if body.email is not None:
                email = _email(body.email)
                if _taken(c, "email", email, uid):
                    raise ValueError(f"email {email} is already used")
                changes["email"] = email
            if body.github_login is not None:
                gh = _github(body.github_login)
                if gh and _taken(c, "github_login", gh, uid):
                    raise ValueError(f"GitHub username {gh} is already linked to another account")
                changes["github_login"] = gh
                if (gh or "").lower() != (u["github_login"] or "").lower():
                    changes["github_id"] = None  # re-verified at the next GitHub sign-in
            if body.username is not None:
                name = body.username.strip().lower()
                if not naming.valid_username(name):
                    raise ValueError(f"invalid username: {name!r}")
                if _taken(c, "username", name, uid):
                    raise ValueError(f"username {name} is already used")
                changes["username"] = name
            if body.active is not None:
                if u["is_owner"] and not body.active:
                    raise ValueError("the owner cannot be deactivated")
                if uid == v.id and not body.active:
                    raise ValueError("you cannot deactivate your own account")
                changes["active"] = int(body.active)
        except ValueError as e:
            raise HTTPException(400, str(e)[:1].upper() + str(e)[1:])
        if changes:
            sets = ", ".join(f"{k}=?" for k in changes)
            extra = ", session_version=session_version+1" if changes.get("active") == 0 else ""
            c.execute(f"UPDATE users SET {sets}{extra} WHERE id=?", *changes.values(), uid)
            db.audit(c, v.id, "user.update", u["username"], ",".join(changes))
    return {"ok": True}


@router.post("/{uid}/invite")
async def resend_invite(uid: int, v: Viewer = Depends(manage)):
    """New activation link (also works as an admin-initiated password reset)."""
    with db.tx() as c:
        u = _target(c, uid, v)
        link = auth.issue_link(c, uid, "invite")
        db.audit(c, v.id, "user.invite", u["username"])
    sent = await auth.send_invite(u, link)
    return {"mailed": sent, "link": None if sent else link, "mail_enabled": mailer.enabled()}


@router.delete("/{uid}")
def delete_user(uid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        u = _target(c, uid, v)
        if u["is_owner"]:
            raise HTTPException(403, "The owner account cannot be deleted.")
        if uid == v.id:
            raise HTTPException(400, "You cannot delete your own account.")
        c.execute("DELETE FROM users WHERE id=?", uid)
        db.audit(c, v.id, "user.delete", u["username"])
    return {"ok": True}
