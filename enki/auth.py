"""Sessions, login, password links and the request dependencies that guard the API."""
import asyncio
import hmac
import time
from collections import defaultdict, deque
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from . import access, config, db, github, mailer, security

PUBLIC_USER_FIELDS = (
    "id, username, first_name, last_name, email, github_login, kind, is_owner, active, "
    "password_hash IS NOT NULL AS has_password, created_at, last_login"
)


# ---------------- request dependencies ----------------

class Viewer:
    """The signed-in user and what they can do."""

    def __init__(self, user: dict, acc: access.Access):
        self.user = user
        self.access = acc

    @property
    def id(self) -> int:
        return self.user["id"]

    def can(self, permission: str) -> bool:
        return self.access.can(permission)


def current_viewer(request: Request) -> Viewer | None:
    uid = request.session.get("uid")
    if uid is None:
        return None
    with db.read() as c:
        u = db.row(c, f"SELECT {PUBLIC_USER_FIELDS}, session_version FROM users WHERE id=?", uid)
        if not u or not u["active"] or u["session_version"] != request.session.get("sv"):
            return None
        return Viewer(u, access.resolve(c, u))


def require_user(request: Request) -> Viewer:
    v = current_viewer(request)
    if not v:
        raise HTTPException(401, "Not signed in.")
    return v


def require_member(v: Viewer = Depends(require_user)) -> Viewer:
    """Signed in and in at least one group (or the owner)."""
    if v.access.role == "pending":
        raise HTTPException(403, "Your account is not in a group yet.")
    return v


def require_staff(v: Viewer = Depends(require_member)) -> Viewer:
    if v.access.role not in ("owner", "staff"):
        raise HTTPException(403, "Staff only.")
    return v


def require_student(v: Viewer = Depends(require_member)) -> Viewer:
    if v.access.role != "student":
        raise HTTPException(403, "Students only.")
    return v


def require(permission: str):
    def dep(v: Viewer = Depends(require_staff)) -> Viewer:
        if not v.can(permission):
            raise HTTPException(403, f"Missing permission: {permission}.")
        return v
    return dep


def me_payload(v: Viewer) -> dict:
    u = dict(v.user)
    u.pop("session_version", None)
    u["is_owner"] = bool(u["is_owner"])
    u["has_password"] = bool(u["has_password"])
    return {
        "user": u,
        "role": v.access.role,
        "permissions": sorted(v.access.permissions),
        "groups": v.access.group_ids,
    }


# ---------------- brute-force guard ----------------

class RateLimiter:
    """At most `limit` failures per key in `window` seconds."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def _trim(self, key: str) -> deque:
        q = self.hits[key]
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        return len(self._trim(key)) >= self.limit

    def fail(self, key: str) -> None:
        self._trim(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self.hits.pop(key, None)


login_guard = RateLimiter(limit=8, window=15 * 60)
reset_guard = RateLimiter(limit=5, window=60 * 60)


def _client(request: Request) -> str:
    return request.client.host if request.client else "?"


# ---------------- one-time links ----------------

def issue_link(conn: db.Conn, user_id: int, purpose: str) -> str:
    """Creates an activation/reset link, revoking the previous unused ones of the same purpose."""
    token, h = security.new_token()
    hours = config.INVITE_HOURS if purpose == "invite" else 2
    conn.execute("DELETE FROM tokens WHERE user_id=? AND purpose=? AND used_at IS NULL", user_id, purpose)
    conn.execute(
        "INSERT INTO tokens (hash, user_id, purpose, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        h, user_id, purpose, db.now() + hours * 3600, db.now(),
    )
    return f"{config.BASE_URL}/set-password?token={token}"


async def send_invite(user: dict, link: str) -> bool:
    return await mailer.send(
        user["email"],
        "Your ENKI account is ready",
        [
            f"Hello {user['first_name']},",
            f"An ENKI account has been created for you. Your username is {user['username']}.",
            f"Choose your password with the link below (valid {config.INVITE_HOURS} hours). "
            "You can also sign in with GitHub once your GitHub username is linked to your account.",
        ],
        ("Set my password", link),
    )


# ---------------- routes ----------------

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=254)  # username or email
    password: str = Field(min_length=1, max_length=256)


@router.post("/login")
def login(body: LoginIn, request: Request):
    key = _client(request)
    if login_guard.blocked(key):
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    ident = body.login.strip()
    with db.read() as c:
        u = db.row(
            c, "SELECT id, password_hash, session_version, active FROM users WHERE username=? OR email=?", ident, ident,
        )
    ok = security.verify_password(body.password, u["password_hash"] if u else None)
    if not (u and ok and u["active"]):
        login_guard.fail(key)
        raise HTTPException(401, "Wrong username or password.")
    login_guard.reset(key)
    start_session(request, u["id"], u["session_version"])
    v = current_viewer(request)
    assert v
    return me_payload(v)


def start_session(request: Request, user_id: int, session_version: int) -> None:
    request.session.clear()
    request.session.update({"uid": user_id, "sv": session_version})
    with db.tx() as c:
        c.execute("UPDATE users SET last_login=? WHERE id=?", db.now(), user_id)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(v: Viewer = Depends(require_user)):
    return me_payload(v)


class ResetIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.post("/forgot")
async def forgot(body: ResetIn, request: Request):
    """Always answers the same way, so it cannot be used to find which emails have an account."""
    key = _client(request)
    if reset_guard.blocked(key):
        raise HTTPException(429, "Too many requests. Try again later.")
    reset_guard.fail(key)
    with db.tx() as c:
        u = db.row(c, "SELECT id, first_name, email FROM users WHERE email=? AND active=1", body.email.strip())
        link = issue_link(c, u["id"], "reset") if u else None
    if u and link:
        await mailer.send(
            u["email"], "Reset your ENKI password",
            [f"Hello {u['first_name']},", "Someone asked to reset your ENKI password. The link is valid 2 hours. "
             "If it was not you, ignore this email."],
            ("Choose a new password", link),
        )
    return {"ok": True, "mail": mailer.enabled()}


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


def _token_row(conn: db.Conn, token: str) -> dict:
    t = db.row(
        conn,
        "SELECT t.*, u.username, u.first_name, u.active FROM tokens t JOIN users u ON u.id=t.user_id WHERE t.hash=?",
        security.token_hash(token),
    )
    if not t or t["used_at"] or t["expires_at"] < db.now() or not t["active"]:
        raise HTTPException(400, "This link is invalid or has expired. Ask an administrator for a new one.")
    return t


@router.post("/link")
def check_link(body: TokenIn):
    """Tells the set-password page who the link is for."""
    with db.read() as c:
        t = _token_row(c, body.token)
    return {"username": t["username"], "first_name": t["first_name"], "purpose": t["purpose"]}


class SetPasswordIn(TokenIn):
    password: str = Field(min_length=1, max_length=256)


@router.post("/set-password")
def set_password(body: SetPasswordIn, request: Request):
    if problem := security.password_problem(body.password):
        raise HTTPException(400, problem)
    with db.tx() as c:
        t = _token_row(c, body.token)
        c.execute("UPDATE tokens SET used_at=? WHERE hash=?", db.now(), t["hash"])
        c.execute(
            "UPDATE users SET password_hash=?, session_version=session_version+1 WHERE id=?",
            security.hash_password(body.password), t["user_id"],
        )
        sv = db.row(c, "SELECT session_version FROM users WHERE id=?", t["user_id"])["session_version"]
        db.audit(c, t["user_id"], "password.set", t["username"], t["purpose"])
    start_session(request, t["user_id"], sv)
    v = current_viewer(request)
    assert v
    return me_payload(v)


class ChangePasswordIn(BaseModel):
    current: str = Field(default="", max_length=256)
    password: str = Field(min_length=1, max_length=256)


@router.post("/password")
def change_password(body: ChangePasswordIn, request: Request, v: Viewer = Depends(require_user)):
    if problem := security.password_problem(body.password):
        raise HTTPException(400, problem)
    with db.tx() as c:
        stored = db.row(c, "SELECT password_hash FROM users WHERE id=?", v.id)["password_hash"]
        if stored and not security.verify_password(body.current, stored):
            raise HTTPException(400, "Current password is wrong.")
        c.execute(
            "UPDATE users SET password_hash=?, session_version=session_version+1 WHERE id=?",
            security.hash_password(body.password), v.id,
        )
        sv = db.row(c, "SELECT session_version FROM users WHERE id=?", v.id)["session_version"]
    request.session["sv"] = sv  # keep this session, close the others
    return {"ok": True}


# ---------------- sign in with GitHub ----------------

@router.get("/config")
def auth_config():
    """What the login page can offer."""
    return {"github": github.oauth_configured(), "mail": mailer.enabled()}


@router.get("/github/start")
def github_start(request: Request):
    if not github.oauth_configured():
        raise HTTPException(404, "GitHub sign-in is not configured.")
    state = security.new_token()[0]
    request.session["gh_state"] = state
    return RedirectResponse(github.oauth_url(state), status_code=302)


def _login_error(message: str):
    return RedirectResponse(f"/?error={quote(message)}", status_code=302)


@router.get("/github/callback")
async def github_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    """GitHub proves who the person is; the account must already exist with that GitHub username."""
    expected = request.session.pop("gh_state", None)
    if error:
        return _login_error("GitHub sign-in was cancelled.")
    if not code or not expected or not hmac.compare_digest(expected, state):
        return _login_error("The GitHub sign-in expired. Please try again.")
    key = _client(request)
    if login_guard.blocked(key):
        return _login_error("Too many attempts. Try again in a few minutes.")
    try:
        gh_user = await asyncio.to_thread(github.oauth_user, code)
    except github.GitHubError as e:
        return _login_error(str(e))
    with db.tx() as c:
        # The numeric id is definitive once seen; before that, match the username set by an admin.
        u = db.row(c, "SELECT id, session_version, active, github_id FROM users WHERE github_id=?", gh_user["id"])
        if not u:
            u = db.row(
                c, "SELECT id, session_version, active, github_id FROM users WHERE github_login=? AND github_id IS NULL",
                gh_user["login"],
            )
            if u:
                c.execute("UPDATE users SET github_id=?, github_login=? WHERE id=?", gh_user["id"], gh_user["login"], u["id"])
        elif u:
            # Renamed on GitHub: follow the new username.
            c.execute(
                "UPDATE users SET github_login=? WHERE id=? AND NOT EXISTS (SELECT 1 FROM users WHERE github_login=? AND id!=?)",
                gh_user["login"], u["id"], gh_user["login"], u["id"],
            )
    if not u or not u["active"]:
        login_guard.fail(key)
        return _login_error(f"No active ENKI account is linked to the GitHub user @{gh_user['login']}.")
    start_session(request, u["id"], u["session_version"])
    return RedirectResponse("/", status_code=302)
