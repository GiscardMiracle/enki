"""GitHub provisioning: a durable task queue, one worker, and a reconciliation loop.

Nothing talks to GitHub inside a web request. Requests (and the loop) only write rows into `gh_tasks`;
the worker runs them one at a time (GitHub asks integrations to create content serially), retries
transient failures with backoff and records permanent ones on the repository row, where staff see them.

reconcile(assignment) is idempotent and decides what should exist:
- the assignment's secret team (staff members with a GitHub username),
- one private repository per student of its groups, once the assignment has started,
- read-only access for every student once the deadline is past (when lock_at_due is set).

reconcile_exams() does the same for live exams: a session whose time is over is closed by the server, and every
submitted session is pushed (one commit) to its own private repository AI-ENKI-<exam>-<username>, attached to the
exam's secret team, so Agora tests exams like assignments. Students get no access to these repositories.
"""
import asyncio
import json
import logging

from . import config, db, github, notify

log = logging.getLogger("enki.tasks")

POLL = 2            # seconds between queue polls when idle
RECONCILE_EVERY = 60
MAX_ATTEMPTS = 6
CHECK_INVITES_EVERY = 10 * 60
EXAM_GRACE = 30     # seconds of network slack accepted on an exam's last save


def team_name(slug: str) -> str:
    return f"{config.REPO_PREFIX}-{slug}"


def repo_name(slug: str, username: str) -> str:
    return f"{config.REPO_PREFIX}-{slug}-{username}"[:100]


# ---------------- queue ----------------

def enqueue(c: db.Conn, kind: str, assignment_id: int | None = None, repo_id: int | None = None, delay: float = 0,
            exam_id: int | None = None, session_id: int | None = None) -> None:
    """Adds a task unless the same one is already waiting."""
    dup = db.row(
        c, "SELECT id FROM gh_tasks WHERE status='queued' AND kind=? AND assignment_id IS ? AND repo_id IS ? "
           "AND exam_id IS ? AND session_id IS ?",
        kind, assignment_id, repo_id, exam_id, session_id,
    )
    if not dup:
        c.execute(
            "INSERT INTO gh_tasks (kind, assignment_id, repo_id, exam_id, session_id, run_after, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            kind, assignment_id, repo_id, exam_id, session_id, db.now() + delay, db.now(),
        )


def slug_taken(c: db.Conn, slug: str, table: str, own_id: int | None = None) -> bool:
    """Assignments and exams share the repository namespace AI-ENKI-<slug>-<username>."""
    assert table in ("assignments", "exams")
    r = db.row(c, f"SELECT id FROM {table} WHERE slug=?", slug)
    return bool(r and r["id"] != own_id)


def enqueue_deletion(c: db.Conn, kind: str, target: str) -> None:
    """delete-repo / delete-team: carries the GitHub name itself, since the assignment rows are deleted at once."""
    c.execute(
        "INSERT INTO gh_tasks (kind, target, run_after, created_at) VALUES (?, ?, ?, ?)",
        kind, target, db.now(), db.now(),
    )


def _students(c: db.Conn, assignment_id: int) -> list[dict]:
    return db.rows(
        c,
        "SELECT DISTINCT u.id, u.username, u.github_login FROM users u "
        "JOIN group_members m ON m.user_id=u.id JOIN assignment_groups ag ON ag.group_id=m.group_id "
        "WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1",
        assignment_id,
    )


def team_staff(c: db.Conn, assignment_id: int | None = None, exam_id: int | None = None) -> list[str]:
    """GitHub usernames of the staff working on this assignment's (or exam's) groups, and the owner."""
    if exam_id is not None:
        groups = [r["group_id"] for r in db.rows(c, "SELECT group_id FROM exam_groups WHERE exam_id=?", exam_id)]
    else:
        groups = [r["group_id"] for r in db.rows(c, "SELECT group_id FROM assignment_groups WHERE assignment_id=?", assignment_id)]
    marks = ",".join("?" * len(groups)) or "NULL"
    rows = db.rows(
        c,
        "SELECT DISTINCT u.github_login FROM users u JOIN group_members m ON m.user_id=u.id JOIN groups g ON g.id=m.group_id "
        "WHERE g.kind='staff' AND u.active=1 AND u.github_login IS NOT NULL AND ("
        "  NOT EXISTS (SELECT 1 FROM group_scopes s WHERE s.staff_group_id=g.id)"
        f"  OR EXISTS (SELECT 1 FROM group_scopes s WHERE s.staff_group_id=g.id AND s.student_group_id IN ({marks})))",
        *groups,
    )
    owner = db.row(c, "SELECT github_login FROM users WHERE is_owner=1 AND github_login IS NOT NULL")
    logins = {r["github_login"] for r in rows} | ({owner["github_login"]} if owner else set())
    return sorted(logins, key=str.lower)


def reconcile(c: db.Conn, assignment_id: int, now: float | None = None) -> None:
    now = db.now() if now is None else now
    a = db.row(c, "SELECT * FROM assignments WHERE id=?", assignment_id)
    if not a or a["status"] != "published":
        return
    if a["team_slug"] is None:
        enqueue(c, "team", assignment_id)
    started = a["starts_at"] is None or a["starts_at"] <= now
    past_due = a["due_at"] <= now
    if started:
        for s in _students(c, assignment_id):
            r = db.row(c, "SELECT * FROM repos WHERE assignment_id=? AND user_id=?", assignment_id, s["id"])
            if r is None:
                state = "queued" if s["github_login"] else "no-github"
                rid = c.execute(
                    "INSERT INTO repos (assignment_id, user_id, name, state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    assignment_id, s["id"], repo_name(a["slug"], s["username"]), state, now, now,
                ).lastrowid
                if s["github_login"]:
                    enqueue(c, "repo", assignment_id, rid)
                notify.assignment_opened(c, a, s["id"], repo_name(a["slug"], s["username"]), bool(s["github_login"]))
            elif r["state"] == "no-github" and s["github_login"]:
                c.execute("UPDATE repos SET state='queued', error=NULL, updated_at=? WHERE id=?", now, r["id"])
                enqueue(c, "repo", assignment_id, r["id"])
            elif r["state"] == "invited" and now - r["updated_at"] > CHECK_INVITES_EVERY:
                c.execute("UPDATE repos SET updated_at=? WHERE id=?", now, r["id"])
                enqueue(c, "check", assignment_id, r["id"])
    if past_due and a["lock_at_due"] and a["locked_at"] is None:
        c.execute("UPDATE assignments SET locked_at=? WHERE id=?", now, assignment_id)
        db.audit(c, None, "assignment.lock", a["slug"], "deadline")
        for r in db.rows(c, "SELECT id FROM repos WHERE assignment_id=? AND state IN ('invited', 'active')", assignment_id):
            enqueue(c, "lock", assignment_id, r["id"])


def queue_exam_push(c: db.Conn, session_id: int) -> None:
    """Marks a submitted exam session to be pushed to its repository (and the exam's team to be created)."""
    s = db.row(c, "SELECT s.id, s.exam_id, s.repo_name, u.username, e.slug, e.team_slug FROM exam_sessions s "
                  "JOIN users u ON u.id=s.user_id JOIN exams e ON e.id=s.exam_id WHERE s.id=?", session_id)
    if not s:
        return
    name = s["repo_name"] or repo_name(s["slug"], s["username"])
    c.execute("UPDATE exam_sessions SET repo_name=?, repo_state='queued', repo_error=NULL WHERE id=?", name, session_id)
    if s["team_slug"] is None:
        enqueue(c, "exam-team", exam_id=s["exam_id"])
    enqueue(c, "exam-push", exam_id=s["exam_id"], session_id=session_id)


def reconcile_exams(c: db.Conn, now: float | None = None) -> None:
    now = db.now() if now is None else now
    # Time is over but the browser never submitted (closed, crashed, offline): the last save is the submission.
    for s in db.rows(c, "SELECT id, ends_at FROM exam_sessions WHERE submitted_at IS NULL AND ends_at < ?", now - EXAM_GRACE):
        c.execute("UPDATE exam_sessions SET submitted_at=? WHERE id=?", s["ends_at"], s["id"])
        c.execute("INSERT INTO exam_events (session_id, at, kind, detail) VALUES (?, ?, 'auto-submit', 'closed by the server')",
                  s["id"], now)
    for s in db.rows(c, "SELECT s.id FROM exam_sessions s JOIN exams e ON e.id=s.exam_id "
                        "WHERE e.status='published' AND s.submitted_at IS NOT NULL AND s.repo_state IS NULL"):
        queue_exam_push(c, s["id"])


def reconcile_all(now: float | None = None) -> None:
    with db.tx() as c:
        for a in db.rows(c, "SELECT id FROM assignments WHERE status='published'"):
            reconcile(c, a["id"], now)
        reconcile_exams(c, now)


# ---------------- execution ----------------

class Permanent(Exception):
    """A failure that retrying will not fix (shown on the repository row)."""


def _permission(a: dict) -> str:
    return "pull" if a["locked_at"] is not None else "push"


def run(task: dict) -> None:
    """Executes one task against GitHub (blocking)."""
    gh = github.client()
    if task["kind"] == "delete-repo":
        gh.delete_repo(task["target"])
        return
    if task["kind"] == "delete-team":
        gh.delete_team(task["target"])
        return
    if task["kind"] in ("exam-team", "exam-push"):
        _run_exam(gh, task)
        return
    with db.read() as c:
        a = db.row(c, "SELECT * FROM assignments WHERE id=?", task["assignment_id"]) if task["assignment_id"] else None
        r = None
        if task["repo_id"]:
            r = db.row(
                c, "SELECT r.*, u.github_login, u.username FROM repos r JOIN users u ON u.id=r.user_id WHERE r.id=?",
                task["repo_id"],
            )
        staff = team_staff(c, a["id"]) if a and task["kind"] == "team" else []
        existing = db.rows(c, "SELECT name FROM repos WHERE assignment_id=? AND url IS NOT NULL", a["id"]) if a else []
    if a is None or (task["repo_id"] and r is None):
        return  # deleted meanwhile

    kind = task["kind"]
    if kind == "team":
        slug = gh.ensure_team(team_name(a["slug"]), f"ENKI · {a['title']}")
        with db.tx() as c:
            c.execute("UPDATE assignments SET team_slug=? WHERE id=?", slug, a["id"])
        for login in staff:
            gh.set_team_member(slug, login)
        for repo in existing:
            gh.add_team_repo(slug, repo["name"])
        return

    assert r is not None
    if not r["github_login"]:
        _set_repo(r["id"], "no-github", None)
        return
    if kind == "repo":
        if not a["team_slug"]:
            raise RuntimeError("waiting for the assignment team")
        info = gh.create_repo(r["name"], f"{a['title']} · {r['username']}", a["template_repo"])
        gh.add_team_repo(a["team_slug"], r["name"])
        try:
            invite = gh.set_collaborator(r["name"], r["github_login"], _permission(a))
        except github.GitHubError as e:
            if e.status in (404, 422):
                raise Permanent(f"GitHub user @{r['github_login']} cannot be added ({e})") from None
            raise
        state = "locked" if a["locked_at"] is not None else ("invited" if invite.invited else "active")
        _set_repo(r["id"], state, None, info.get("html_url"))
    elif kind in ("lock", "unlock"):
        invite = gh.set_collaborator(r["name"], r["github_login"], "pull" if kind == "lock" else "push")
        _set_repo(r["id"], "locked" if kind == "lock" else ("invited" if invite.invited else "active"), None)
    elif kind == "check":
        if gh.is_collaborator(r["name"], r["github_login"]):
            _set_repo(r["id"], "active", None)
    else:
        raise Permanent(f"unknown task kind {kind!r}")


def _run_exam(gh, task: dict) -> None:
    with db.read() as c:
        e = db.row(c, "SELECT * FROM exams WHERE id=?", task["exam_id"])
        s = db.row(c, "SELECT s.*, u.username FROM exam_sessions s JOIN users u ON u.id=s.user_id WHERE s.id=?",
                   task["session_id"]) if task["session_id"] else None
        staff = team_staff(c, exam_id=e["id"]) if e and task["kind"] == "exam-team" else []
        pushed = db.rows(c, "SELECT repo_name FROM exam_sessions WHERE exam_id=? AND repo_state='pushed'", e["id"]) if e else []
    if e is None or (task["session_id"] and s is None):
        return  # deleted meanwhile
    if task["kind"] == "exam-team":
        slug = gh.ensure_team(team_name(e["slug"]), f"ENKI · exam · {e['title']}")
        with db.tx() as c:
            c.execute("UPDATE exams SET team_slug=? WHERE id=?", slug, e["id"])
        for login in staff:
            gh.set_team_member(slug, login)
        for r in pushed:
            gh.add_team_repo(slug, r["repo_name"])
        return
    if not e["team_slug"]:
        raise RuntimeError("waiting for the exam team")
    files = json.loads(s["files"])
    if not any(p.lower() == "readme.md" for p in files):
        files["README.md"] = f"# {e['title']}\n\nExam submission of {s['username']}, written on ENKI.\n"
    info = gh.create_repo(s["repo_name"], f"Exam · {e['title']} · {s['username']}")
    gh.add_team_repo(e["team_slug"], s["repo_name"])
    sha = gh.push_files(s["repo_name"], files, f"Exam submission of {s['username']}")
    with db.tx() as c:
        c.execute("UPDATE exam_sessions SET repo_state='pushed', repo_error=NULL, repo_url=COALESCE(?, repo_url), "
                  "commit_sha=?, pushed_at=? WHERE id=?", info.get("html_url"), sha, db.now(), s["id"])


def _set_repo(repo_id: int, state: str, error: str | None, url: str | None = None) -> None:
    with db.tx() as c:
        c.execute(
            "UPDATE repos SET state=?, error=?, url=COALESCE(?, url), updated_at=? WHERE id=?",
            state, error, url, db.now(), repo_id,
        )


def _claim() -> dict | None:
    with db.tx() as c:
        t = db.row(c, "SELECT * FROM gh_tasks WHERE status='queued' AND run_after<=? ORDER BY run_after, id LIMIT 1", db.now())
        if t:
            c.execute("UPDATE gh_tasks SET status='running', attempts=attempts+1 WHERE id=?", t["id"])
            t["attempts"] += 1
        return t


def _finish(t: dict, error: Exception | None) -> None:
    with db.tx() as c:
        if error is None:
            c.execute("UPDATE gh_tasks SET status='done', error=NULL, finished_at=? WHERE id=?", db.now(), t["id"])
            return
        msg = str(error)[:500]
        permanent = isinstance(error, Permanent) or (
            isinstance(error, github.GitHubError) and error.status in (400, 404, 422)
        )
        if permanent or t["attempts"] >= MAX_ATTEMPTS:
            c.execute("UPDATE gh_tasks SET status='failed', error=?, finished_at=? WHERE id=?", msg, db.now(), t["id"])
            if t["repo_id"]:
                c.execute("UPDATE repos SET state='error', error=?, updated_at=? WHERE id=?", msg, db.now(), t["repo_id"])
            if t["session_id"]:
                c.execute("UPDATE exam_sessions SET repo_state='error', repo_error=? WHERE id=?", msg, t["session_id"])
        else:
            backoff = min(30 * 2 ** (t["attempts"] - 1), 1800)
            c.execute("UPDATE gh_tasks SET status='queued', error=?, run_after=? WHERE id=?", msg, db.now() + backoff, t["id"])


def run_pending(limit: int = 1000) -> int:
    """Runs due tasks until none is left (used by tests and by the worker). Returns how many ran."""
    n = 0
    while n < limit and (t := _claim()):
        try:
            run(t)
            _finish(t, None)
        except Exception as e:  # noqa: BLE001 - recorded on the task and retried
            log.warning("task %s %s failed (attempt %s): %s", t["id"], t["kind"], t["attempts"], e)
            _finish(t, e)
        n += 1
    return n


def recover() -> None:
    """Tasks left 'running' by a crash are queued again."""
    with db.tx() as c:
        c.execute("UPDATE gh_tasks SET status='queued' WHERE status='running'")
        # Keep the queue table small.
        c.execute("DELETE FROM gh_tasks WHERE status='done' AND finished_at < ?", db.now() - 7 * 86400)


async def worker() -> None:
    recover()
    while True:
        try:
            ran = await asyncio.to_thread(run_pending, 50) if github.configured() or github._client else 0
        except Exception:
            log.exception("GitHub worker crashed")
            ran = 0
        if not ran:
            await asyncio.sleep(POLL)


async def reconciler() -> None:
    while True:
        try:
            await asyncio.to_thread(reconcile_all)
        except Exception:
            log.exception("reconcile failed")
        await asyncio.sleep(RECONCILE_EVERY)
