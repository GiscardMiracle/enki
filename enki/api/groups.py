"""Groups: student promotions and staff teams with permissions."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import access, auth, db
from ..auth import Viewer

router = APIRouter(prefix="/api/groups", tags=["groups"])
manage = auth.require("groups.manage")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class GroupIn(BaseModel):
    slug: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["students", "staff"]
    description: str = Field(default="", max_length=400)
    permissions: list[str] = Field(default_factory=list)  # staff groups only
    scope: list[int] = Field(default_factory=list)        # staff groups only: student group ids, empty = all


class GroupPatch(BaseModel):
    slug: str | None = Field(default=None, min_length=2, max_length=48)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=400)
    permissions: list[str] | None = None
    scope: list[int] | None = None


class MembersIn(BaseModel):
    user_ids: list[int] = Field(max_length=5000)


def _check_permissions(v: Viewer, perms: list[str], current: set[str] = frozenset()) -> set[str]:
    """Nobody can grant (or take away) a permission they do not hold themselves."""
    wanted = set(perms)
    unknown = wanted - set(access.PERMISSIONS)
    if unknown:
        raise HTTPException(400, f"Unknown permission(s): {', '.join(sorted(unknown))}.")
    touched = wanted ^ set(current)
    if not v.access.is_owner and not touched <= v.access.permissions:
        raise HTTPException(403, "You can only grant or remove permissions you hold yourself.")
    return wanted


def _check_scope(c: db.Conn, ids: list[int]) -> set[int]:
    for gid in set(ids):
        g = db.row(c, "SELECT kind FROM groups WHERE id=?", gid)
        if not g or g["kind"] != "students":
            raise HTTPException(400, f"Group {gid} is not a student group.")
    return set(ids)


def _slug(value: str) -> str:
    s = value.strip().lower()
    if not SLUG_RE.match(s):
        raise HTTPException(400, "Slug: lowercase letters, digits and dashes (e.g. students-2031).")
    return s


@router.get("")
def list_groups(v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        groups = db.rows(c, "SELECT * FROM groups ORDER BY kind DESC, name")
        counts = {r["group_id"]: r["n"] for r in db.rows(c, "SELECT group_id, COUNT(*) n FROM group_members GROUP BY group_id")}
        perms = db.rows(c, "SELECT group_id, permission FROM group_permissions")
        scopes = db.rows(c, "SELECT staff_group_id, student_group_id FROM group_scopes")
    for g in groups:
        g["members"] = counts.get(g["id"], 0)
        g["permissions"] = sorted(p["permission"] for p in perms if p["group_id"] == g["id"])
        g["scope"] = sorted(s["student_group_id"] for s in scopes if s["staff_group_id"] == g["id"])
    return {"groups": groups, "catalog": access.PERMISSIONS}


@router.get("/{gid}/members")
def members(gid: int, v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        return db.rows(
            c,
            "SELECT u.id, u.username, u.first_name, u.last_name, u.email, u.github_login, u.kind, u.active, m.added_at "
            "FROM group_members m JOIN users u ON u.id=m.user_id WHERE m.group_id=? ORDER BY u.last_name, u.first_name",
            gid,
        )


@router.get("/{gid}/candidates")
def candidates(gid: int, v: Viewer = Depends(manage)):
    """Active accounts of the right kind that are not in the group yet."""
    with db.read() as c:
        g = db.row(c, "SELECT kind FROM groups WHERE id=?", gid)
        if not g:
            raise HTTPException(404, "Group not found.")
        return db.rows(
            c,
            "SELECT id, username, first_name, last_name, github_login FROM users "
            "WHERE kind=? AND active=1 AND is_owner=0 AND id NOT IN (SELECT user_id FROM group_members WHERE group_id=?) "
            "ORDER BY last_name, first_name",
            "staff" if g["kind"] == "staff" else "student", gid,
        )


def _write_settings(c: db.Conn, gid: int, perms: set[str] | None, scope: set[int] | None) -> None:
    if perms is not None:
        c.execute("DELETE FROM group_permissions WHERE group_id=?", gid)
        for p in sorted(perms):
            c.execute("INSERT INTO group_permissions (group_id, permission) VALUES (?, ?)", gid, p)
    if scope is not None:
        c.execute("DELETE FROM group_scopes WHERE staff_group_id=?", gid)
        for s in sorted(scope):
            c.execute("INSERT INTO group_scopes (staff_group_id, student_group_id) VALUES (?, ?)", gid, s)


@router.post("")
def create_group(body: GroupIn, v: Viewer = Depends(manage)):
    slug = _slug(body.slug)
    with db.tx() as c:
        if db.row(c, "SELECT id FROM groups WHERE slug=?", slug):
            raise HTTPException(400, f"A group named {slug} already exists.")
        perms = _check_permissions(v, body.permissions) if body.kind == "staff" else set()
        scope = _check_scope(c, body.scope) if body.kind == "staff" else set()
        gid = c.execute(
            "INSERT INTO groups (slug, name, kind, description, created_at) VALUES (?, ?, ?, ?, ?)",
            slug, body.name.strip(), body.kind, body.description.strip(), db.now(),
        ).lastrowid
        _write_settings(c, gid, perms, scope)
        db.audit(c, v.id, "group.create", slug, body.kind)
    return {"id": gid}


@router.patch("/{gid}")
def update_group(gid: int, body: GroupPatch, v: Viewer = Depends(manage)):
    with db.tx() as c:
        g = db.row(c, "SELECT * FROM groups WHERE id=?", gid)
        if not g:
            raise HTTPException(404, "Group not found.")
        changes = {}
        if body.slug is not None:
            slug = _slug(body.slug)
            other = db.row(c, "SELECT id FROM groups WHERE slug=?", slug)
            if other and other["id"] != gid:
                raise HTTPException(400, f"A group named {slug} already exists.")
            changes["slug"] = slug
        if body.name is not None:
            changes["name"] = body.name.strip()
        if body.description is not None:
            changes["description"] = body.description.strip()
        if changes:
            c.execute(f"UPDATE groups SET {', '.join(f'{k}=?' for k in changes)} WHERE id=?", *changes.values(), gid)
        if g["kind"] == "staff":
            current = {r["permission"] for r in db.rows(c, "SELECT permission FROM group_permissions WHERE group_id=?", gid)}
            perms = _check_permissions(v, body.permissions, current) if body.permissions is not None else None
            scope = _check_scope(c, body.scope) if body.scope is not None else None
            _write_settings(c, gid, perms, scope)
        db.audit(c, v.id, "group.update", g["slug"])
    return {"ok": True}


@router.delete("/{gid}")
def delete_group(gid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        g = db.row(c, "SELECT * FROM groups WHERE id=?", gid)
        if not g:
            raise HTTPException(404, "Group not found.")
        if g["kind"] == "staff":
            perms = {r["permission"] for r in db.rows(c, "SELECT permission FROM group_permissions WHERE group_id=?", gid)}
            _check_permissions(v, [], perms)
        c.execute("DELETE FROM groups WHERE id=?", gid)
        db.audit(c, v.id, "group.delete", g["slug"])
    return {"ok": True}


@router.post("/{gid}/members")
def add_members(gid: int, body: MembersIn, v: Viewer = Depends(manage)):
    with db.tx() as c:
        g = db.row(c, "SELECT * FROM groups WHERE id=?", gid)
        if not g:
            raise HTTPException(404, "Group not found.")
        if g["kind"] == "staff":
            perms = {r["permission"] for r in db.rows(c, "SELECT permission FROM group_permissions WHERE group_id=?", gid)}
            if not v.access.is_owner and not perms <= v.access.permissions:
                raise HTTPException(403, "This group grants permissions you do not hold.")
        want = "staff" if g["kind"] == "staff" else "student"
        added, skipped = 0, []
        for uid in dict.fromkeys(body.user_ids):
            u = db.row(c, "SELECT username, kind FROM users WHERE id=?", uid)
            if not u:
                continue
            if u["kind"] != want:
                skipped.append(u["username"])
                continue
            added += c.execute(
                "INSERT OR IGNORE INTO group_members (group_id, user_id, added_at) VALUES (?, ?, ?)", gid, uid, db.now(),
            ).rowcount
        db.audit(c, v.id, "group.add", g["slug"], f"{added} added")
    return {"added": added, "skipped": skipped}


@router.post("/{gid}/members/remove")
def remove_members(gid: int, body: MembersIn, v: Viewer = Depends(manage)):
    with db.tx() as c:
        g = db.row(c, "SELECT * FROM groups WHERE id=?", gid)
        if not g:
            raise HTTPException(404, "Group not found.")
        if g["kind"] == "staff" and not v.access.is_owner:
            perms = {r["permission"] for r in db.rows(c, "SELECT permission FROM group_permissions WHERE group_id=?", gid)}
            if not perms <= v.access.permissions:
                raise HTTPException(403, "This group grants permissions you do not hold.")
        marks = ",".join("?" * len(body.user_ids)) or "NULL"
        removed = c.execute(
            f"DELETE FROM group_members WHERE group_id=? AND user_id IN ({marks})", gid, *body.user_ids,
        ).rowcount
        db.audit(c, v.id, "group.remove", g["slug"], f"{removed} removed")
    return {"removed": removed}
