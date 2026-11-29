"""Assignments: created by staff, given to student groups, one GitHub repository per student."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import auth, config, db, github, tasks
from ..auth import Viewer

router = APIRouter(prefix="/api/assignments", tags=["assignments"])
student_router = APIRouter(prefix="/api/me/assignments", tags=["student"])
manage = auth.require("assignments.manage")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TEMPLATE_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")


class AssignmentIn(BaseModel):
    slug: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=100_000)
    starts_at: float | None = None
    due_at: float
    lock_at_due: bool = True
    template_repo: str = Field(default="", max_length=140)
    groups: list[int] = Field(min_length=1)


class AssignmentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=100_000)
    starts_at: float | None = None
    clear_start: bool = False
    due_at: float | None = None
    lock_at_due: bool | None = None
    template_repo: str | None = Field(default=None, max_length=140)
    groups: list[int] | None = None
    slug: str | None = Field(default=None, min_length=2, max_length=40)


# ---------------- helpers ----------------

def _groups_of(c: db.Conn, aid: int) -> list[int]:
    return [r["group_id"] for r in db.rows(c, "SELECT group_id FROM assignment_groups WHERE assignment_id=?", aid)]


def _visible(v: Viewer, groups: list[int]) -> bool:
    return v.access.scope is None or any(g in v.access.scope for g in groups)


def _get(c: db.Conn, aid: int, v: Viewer) -> dict:
    a = db.row(c, "SELECT * FROM assignments WHERE id=?", aid)
    if not a:
        raise HTTPException(404, "Assignment not found.")
    a["groups"] = _groups_of(c, aid)
    if not _visible(v, a["groups"]):
        raise HTTPException(404, "Assignment not found.")
    return a


def _check_groups(c: db.Conn, v: Viewer, groups: list[int]) -> None:
    for gid in set(groups):
        g = db.row(c, "SELECT kind FROM groups WHERE id=?", gid)
        if not g or g["kind"] != "students":
            raise HTTPException(400, f"Group {gid} is not a student group.")
        if not v.access.sees_student_group(gid):
            raise HTTPException(403, "You cannot give an assignment to a group outside your scope.")


def _check_fields(slug: str | None, template: str | None, starts: float | None, due: float | None) -> None:
    if slug is not None and not SLUG_RE.match(slug):
        raise HTTPException(400, "Slug: lowercase letters, digits and dashes (e.g. my-printf). It names the repositories.")
    if template and not TEMPLATE_RE.match(template):
        raise HTTPException(400, "Template repository: owner/name (e.g. academia-ingenii/my-printf-template).")
    if starts is not None and due is not None and starts >= due:
        raise HTTPException(400, "The deadline must come after the start.")


def _counts(c: db.Conn, aid: int) -> dict:
    out = {r["state"]: r["n"] for r in db.rows(c, "SELECT state, COUNT(*) n FROM repos WHERE assignment_id=? GROUP BY state", aid)}
    students = c.execute(
        "SELECT COUNT(DISTINCT u.id) FROM users u JOIN group_members m ON m.user_id=u.id "
        "JOIN assignment_groups ag ON ag.group_id=m.group_id WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1",
        aid,
    ).fetchone()[0]
    return {"students": students, "repos": out}


# ---------------- staff ----------------

@router.get("")
def list_assignments(v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        out = []
        for a in db.rows(c, "SELECT * FROM assignments ORDER BY due_at DESC"):
            a["groups"] = _groups_of(c, a["id"])
            if not _visible(v, a["groups"]):
                continue
            a.pop("description")
            a.update(_counts(c, a["id"]))
            out.append(a)
    return {"assignments": out, "github": {"org": config.GITHUB_ORG, "configured": github.configured(), "prefix": config.REPO_PREFIX}}


@router.post("")
def create_assignment(body: AssignmentIn, v: Viewer = Depends(manage)):
    slug = body.slug.strip().lower()
    _check_fields(slug, body.template_repo.strip(), body.starts_at, body.due_at)
    with db.tx() as c:
        _check_groups(c, v, body.groups)
        if db.row(c, "SELECT id FROM assignments WHERE slug=?", slug):
            raise HTTPException(400, f"An assignment named {slug} already exists.")
        if tasks.slug_taken(c, slug, "exams"):
            raise HTTPException(400, f"An exam is already named {slug} (they share the repository names).")
        now = db.now()
        aid = c.execute(
            "INSERT INTO assignments (slug, title, summary, description, starts_at, due_at, lock_at_due, template_repo, "
            "created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            slug, body.title.strip(), body.summary.strip(), body.description, body.starts_at, body.due_at,
            int(body.lock_at_due), body.template_repo.strip(), v.id, now, now,
        ).lastrowid
        for g in set(body.groups):
            c.execute("INSERT INTO assignment_groups (assignment_id, group_id) VALUES (?, ?)", aid, g)
        db.audit(c, v.id, "assignment.create", slug)
    return {"id": aid}


@router.get("/{aid}")
def get_assignment(aid: int, v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        a = _get(c, aid, v)
        a.update(_counts(c, aid))
        a["repos"] = db.rows(
            c,
            "SELECT r.id, r.name, r.url, r.state, r.error, r.updated_at, u.id AS user_id, u.username, u.first_name, "
            "u.last_name, u.github_login FROM repos r JOIN users u ON u.id=r.user_id WHERE r.assignment_id=? "
            "ORDER BY u.last_name, u.first_name",
            aid,
        )
        a["pending_tasks"] = c.execute(
            "SELECT COUNT(*) FROM gh_tasks WHERE assignment_id=? AND status IN ('queued', 'running')", aid,
        ).fetchone()[0]
        a["team_error"] = (db.row(
            c, "SELECT error FROM gh_tasks WHERE assignment_id=? AND kind='team' AND error IS NOT NULL "
               "AND status IN ('queued', 'failed') ORDER BY id DESC LIMIT 1", aid,
        ) or {}).get("error")
    a["prefix"] = config.REPO_PREFIX
    a["team_url"] = f"https://github.com/orgs/{config.GITHUB_ORG}/teams/{a['team_slug']}" if a["team_slug"] and config.GITHUB_ORG else None
    return a


@router.patch("/{aid}")
def update_assignment(aid: int, body: AssignmentPatch, v: Viewer = Depends(manage)):
    with db.tx() as c:
        a = _get(c, aid, v)
        changes: dict = {}
        if body.slug is not None and body.slug != a["slug"]:
            if a["status"] != "draft":
                raise HTTPException(400, "The slug names the GitHub repositories: it cannot change once published.")
            slug = body.slug.strip().lower()
            _check_fields(slug, None, None, None)
            if db.row(c, "SELECT id FROM assignments WHERE slug=? AND id!=?", slug, aid):
                raise HTTPException(400, f"An assignment named {slug} already exists.")
            if tasks.slug_taken(c, slug, "exams"):
                raise HTTPException(400, f"An exam is already named {slug} (they share the repository names).")
            changes["slug"] = slug
        for k in ("title", "summary", "description"):
            if (val := getattr(body, k)) is not None:
                changes[k] = val.strip() if k != "description" else val
        if body.template_repo is not None:
            _check_fields(None, body.template_repo.strip(), None, None)
            changes["template_repo"] = body.template_repo.strip()
        if body.clear_start:
            changes["starts_at"] = None
        elif body.starts_at is not None:
            changes["starts_at"] = body.starts_at
        if body.due_at is not None:
            changes["due_at"] = body.due_at
        if body.lock_at_due is not None:
            changes["lock_at_due"] = int(body.lock_at_due)
        starts = changes.get("starts_at", a["starts_at"])
        due = changes.get("due_at", a["due_at"])
        _check_fields(None, None, starts, due)
        # A deadline moved to the future after the lock: give push access back.
        if a["locked_at"] is not None and due > db.now() and "due_at" in changes:
            changes["locked_at"] = None
            for r in db.rows(c, "SELECT id FROM repos WHERE assignment_id=? AND state='locked'", aid):
                tasks.enqueue(c, "unlock", aid, r["id"])
        if changes:
            changes["updated_at"] = db.now()
            c.execute(f"UPDATE assignments SET {', '.join(f'{k}=?' for k in changes)} WHERE id=?", *changes.values(), aid)
        if body.groups is not None:
            _check_groups(c, v, body.groups)
            c.execute("DELETE FROM assignment_groups WHERE assignment_id=?", aid)
            for g in set(body.groups):
                c.execute("INSERT INTO assignment_groups (assignment_id, group_id) VALUES (?, ?)", aid, g)
        db.audit(c, v.id, "assignment.update", a["slug"], ",".join(changes))
        tasks.reconcile(c, aid)
    return {"ok": True}


@router.post("/{aid}/publish")
def publish(aid: int, v: Viewer = Depends(manage)):
    if not github.configured() and not github._client:
        raise HTTPException(400, "Configure the GitHub App first (Integrations page): publishing creates the repositories.")
    with db.tx() as c:
        a = _get(c, aid, v)
        if a["status"] == "published":
            return {"ok": True}
        c.execute("UPDATE assignments SET status='published', updated_at=? WHERE id=?", db.now(), aid)
        db.audit(c, v.id, "assignment.publish", a["slug"])
        tasks.reconcile(c, aid)
    return {"ok": True}


@router.post("/{aid}/sync")
def sync(aid: int, v: Viewer = Depends(manage)):
    """Re-applies team membership (staff who joined since) and creates missing repositories."""
    with db.tx() as c:
        a = _get(c, aid, v)
        if a["status"] != "published":
            raise HTTPException(400, "Publish the assignment first.")
        tasks.enqueue(c, "team", aid)
        tasks.reconcile(c, aid)
    return {"ok": True}


@router.post("/{aid}/lock")
def lock(aid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        a = _get(c, aid, v)
        c.execute("UPDATE assignments SET locked_at=?, updated_at=? WHERE id=?", db.now(), db.now(), aid)
        for r in db.rows(c, "SELECT id FROM repos WHERE assignment_id=? AND state IN ('invited', 'active')", aid):
            tasks.enqueue(c, "lock", aid, r["id"])
        db.audit(c, v.id, "assignment.lock", a["slug"], "manual")
    return {"ok": True}


@router.post("/{aid}/unlock")
def unlock(aid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        a = _get(c, aid, v)
        # Without moving the deadline, keep the automatic lock from firing again.
        c.execute("UPDATE assignments SET locked_at=NULL, lock_at_due=CASE WHEN due_at<=? THEN 0 ELSE lock_at_due END, "
                  "updated_at=? WHERE id=?", db.now(), db.now(), aid)
        for r in db.rows(c, "SELECT id FROM repos WHERE assignment_id=? AND state='locked'", aid):
            tasks.enqueue(c, "unlock", aid, r["id"])
        db.audit(c, v.id, "assignment.unlock", a["slug"])
    return {"ok": True}


@router.post("/{aid}/repos/{rid}/retry")
def retry(aid: int, rid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        _get(c, aid, v)
        r = db.row(c, "SELECT * FROM repos WHERE id=? AND assignment_id=?", rid, aid)
        if not r:
            raise HTTPException(404, "Repository not found.")
        c.execute("UPDATE repos SET state='queued', error=NULL, updated_at=? WHERE id=?", db.now(), rid)
        tasks.enqueue(c, "repo", aid, rid)
    return {"ok": True}


@router.post("/{aid}/archive")
def archive(aid: int, v: Viewer = Depends(manage)):
    with db.tx() as c:
        a = _get(c, aid, v)
        c.execute("UPDATE assignments SET status='archived', updated_at=? WHERE id=?", db.now(), aid)
        db.audit(c, v.id, "assignment.archive", a["slug"])
    return {"ok": True}


@router.delete("/{aid}")
def delete(aid: int, keep_github: bool = False, v: Viewer = Depends(manage)):
    """Deletes the assignment and everything attached to it in ENKI (repositories list, defense, test results),
    and by default its repositories and secret team on GitHub too (in the background). keep_github leaves GitHub as is."""
    with db.tx() as c:
        a = _get(c, aid, v)
        repos = db.rows(c, "SELECT name, url FROM repos WHERE assignment_id=?", aid)
        c.execute("DELETE FROM assignments WHERE id=?", aid)  # cascades; queued GitHub work for it goes too
        deleted = 0
        if not keep_github:
            for r in repos:  # all of them: one may exist on GitHub without its url recorded (404 counts as done)
                tasks.enqueue_deletion(c, "delete-repo", r["name"])
            if a["status"] != "draft" or a["team_slug"]:  # the team exists from publication, before any repository
                tasks.enqueue_deletion(c, "delete-team", a["team_slug"] or tasks.team_name(a["slug"]))
            deleted = len(repos)
        db.audit(c, v.id, "assignment.delete", a["slug"],
                 "GitHub repositories kept" if keep_github else f"{deleted} GitHub repositories and the team deleted")
    return {"ok": True, "github_deleted": deleted}


# ---------------- students ----------------

def _student_rows(c: db.Conn, v: Viewer, slug: str | None = None) -> list[dict]:
    marks = ",".join("?" * len(v.access.group_ids)) or "NULL"
    extra = " AND a.slug=?" if slug else ""
    rows = db.rows(
        c,
        "SELECT DISTINCT a.id, a.slug, a.title, a.summary, a.description, a.starts_at, a.due_at, a.lock_at_due, a.locked_at "
        "FROM assignments a JOIN assignment_groups ag ON ag.assignment_id=a.id "
        f"WHERE a.status='published' AND ag.group_id IN ({marks}) AND (a.starts_at IS NULL OR a.starts_at<=?){extra} "
        "ORDER BY a.due_at",
        *v.access.group_ids, db.now(), *([slug] if slug else []),
    )
    for a in rows:
        r = db.row(c, "SELECT name, url, state FROM repos WHERE assignment_id=? AND user_id=?", a["id"], v.id)
        if r and r["state"] == "invited" and config.GITHUB_ORG:
            r["invitation_url"] = f"https://github.com/{config.GITHUB_ORG}/{r['name']}/invitations"
        a["repo"] = r
    return rows


@student_router.get("")
def my_assignments(v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        rows = _student_rows(c, v)
    for a in rows:
        a.pop("description")
    return {"assignments": rows, "github_login": v.user["github_login"]}


@student_router.get("/{slug}")
def my_assignment(slug: str, v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        rows = _student_rows(c, v, slug)
    if not rows:
        raise HTTPException(404, "Assignment not found.")
    return rows[0]
