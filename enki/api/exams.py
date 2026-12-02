"""Live exams.

A browser cannot stop someone from leaving a window, it can only notice it. The exam page therefore asks for
full screen and reports every focus loss, hidden tab, full-screen exit, paste and lost connection; the server
timestamps each one and counts the flags, which proctors watch live. Work is written in the page and saved every
few seconds; the server refuses saves after the student's own end time (start + duration, capped by the exam's
closing time), so the timer cannot be cheated from the browser. Staff download every submission as one ZIP, and
every submission is also pushed to its own GitHub repository (see tasks.py) for Agora to test.
When the exam allows it, students compile and run their files from the room (see sandbox.py): each run saves the
files first and is written in the session's timeline.
"""
import io
import json
import re
import zipfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import auth, db, notify, sandbox, tasks
from ..auth import Viewer

router = APIRouter(prefix="/api/exams", tags=["exams"])
student_router = APIRouter(prefix="/api/me/exams", tags=["student"])
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PATH_RE = re.compile(r"^[\w.-]+(?:/[\w.-]+)*$")
FLAG_KINDS = {"blur", "hidden", "fullscreen-exit", "paste", "offline"}
GRACE = tasks.EXAM_GRACE
MAX_FILES_BYTES = 512 * 1024


class ExamIn(BaseModel):
    slug: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1, max_length=120)
    instructions: str = Field(default="", max_length=100_000)
    files: dict[str, str] = Field(default_factory=dict)
    opens_at: float
    closes_at: float
    minutes: int = Field(ge=5, le=600)
    groups: list[int] = Field(min_length=1)
    status: str = Field(default="draft", pattern="^(draft|published)$")
    compiler: bool = False


class SaveIn(BaseModel):
    files: dict[str, str]


class RunIn(SaveIn):
    valgrind: bool = False


class EventIn(BaseModel):
    kind: str = Field(max_length=30)
    detail: str = Field(default="", max_length=300)


def _check_files(files: dict[str, str]) -> None:
    if len(files) > 30:
        raise HTTPException(400, "At most 30 files.")
    for p in files:
        if not PATH_RE.match(p) or ".." in p.split("/"):
            raise HTTPException(400, f"Invalid file name: {p!r}.")
    if sum(len(v.encode()) for v in files.values()) > MAX_FILES_BYTES:
        raise HTTPException(400, "Files are too large (512 KB in total).")


def _validate(body: ExamIn) -> None:
    if not SLUG_RE.match(body.slug):
        raise HTTPException(400, "Slug: lowercase letters, digits and dashes.")
    if body.closes_at <= body.opens_at:
        raise HTTPException(400, "The exam must close after it opens.")
    _check_files(body.files)


# ---------------- staff ----------------

@router.get("")
def list_exams(v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        exams = db.rows(c, "SELECT id, slug, title, opens_at, closes_at, minutes, status, team_slug, "
                           "(SELECT COUNT(*) FROM exam_sessions s WHERE s.exam_id=exams.id AND s.repo_name IS NOT NULL) AS repos "
                           "FROM exams ORDER BY opens_at DESC")
        for e in exams:
            e["groups"] = [r["group_id"] for r in db.rows(c, "SELECT group_id FROM exam_groups WHERE exam_id=?", e["id"])]
            e["sessions"] = c.execute("SELECT COUNT(*) FROM exam_sessions WHERE exam_id=?", e["id"]).fetchone()[0]
    return [e for e in exams if v.access.scope is None or any(g in v.access.scope for g in e["groups"])]


def _save_exam(c: db.Conn, v: Viewer, body: ExamIn, eid: int | None) -> int:
    for g in set(body.groups):
        row = db.row(c, "SELECT kind FROM groups WHERE id=?", g)
        if not row or row["kind"] != "students" or not v.access.sees_student_group(g):
            raise HTTPException(400, f"Group {g} is not one of your student groups.")
    if tasks.slug_taken(c, body.slug, "exams", eid):
        raise HTTPException(400, f"An exam named {body.slug} already exists.")
    if tasks.slug_taken(c, body.slug, "assignments"):
        raise HTTPException(400, f"An assignment is already named {body.slug} (they share the repository names).")
    values = (body.slug, body.title.strip(), body.instructions, json.dumps(body.files), body.opens_at, body.closes_at,
              body.minutes, body.status, int(body.compiler))
    if eid is None:
        eid = c.execute(
            "INSERT INTO exams (slug, title, instructions, files, opens_at, closes_at, minutes, status, compiler, created_by, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", *values, v.id, db.now(),
        ).lastrowid
    else:
        c.execute("UPDATE exams SET slug=?, title=?, instructions=?, files=?, opens_at=?, closes_at=?, minutes=?, status=?, "
                  "compiler=? WHERE id=?", *values, eid)
        c.execute("DELETE FROM exam_groups WHERE exam_id=?", eid)
    for g in set(body.groups):
        c.execute("INSERT INTO exam_groups (exam_id, group_id) VALUES (?, ?)", eid, g)
    if body.status == "published" and body.closes_at > db.now():
        e = db.row(c, "SELECT * FROM exams WHERE id=?", eid)
        marks = ",".join("?" * len(set(body.groups)))
        for u in db.rows(c, f"SELECT DISTINCT m.user_id FROM group_members m JOIN users u ON u.id=m.user_id "
                            f"WHERE u.kind='student' AND m.group_id IN ({marks})", *set(body.groups)):
            notify.exam_published(c, e, u["user_id"])
    return eid


@router.post("")
def create_exam(body: ExamIn, v: Viewer = Depends(auth.require("exams.manage"))):
    _validate(body)
    with db.tx() as c:
        eid = _save_exam(c, v, body, None)
        db.audit(c, v.id, "exam.create", body.slug)
    return {"id": eid}


def _exam(c: db.Conn, eid: int) -> dict:
    e = db.row(c, "SELECT * FROM exams WHERE id=?", eid)
    if not e:
        raise HTTPException(404, "Exam not found.")
    e["files"] = json.loads(e["files"])
    e["compiler"] = bool(e["compiler"])
    e["groups"] = [r["group_id"] for r in db.rows(c, "SELECT group_id FROM exam_groups WHERE exam_id=?", eid)]
    return e


@router.get("/{eid}")
def get_exam(eid: int, v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        return _exam(c, eid)


@router.put("/{eid}")
def update_exam(eid: int, body: ExamIn, v: Viewer = Depends(auth.require("exams.manage"))):
    _validate(body)
    with db.tx() as c:
        e = _exam(c, eid)
        started = c.execute("SELECT 1 FROM exam_sessions WHERE exam_id=?", eid).fetchone()
        if started and body.files != e["files"]:
            raise HTTPException(400, "Students have started: the starter files can no longer change.")
        if (started or e["team_slug"]) and body.slug != e["slug"]:
            raise HTTPException(400, "The slug names the submission repositories: it can no longer change.")
        _save_exam(c, v, body, eid)
        db.audit(c, v.id, "exam.update", body.slug)
    return {"ok": True}


@router.get("/{eid}/sessions")
def sessions(eid: int, v: Viewer = Depends(auth.require("exams.proctor"))):
    """Live board: who started, time left, flags, last heartbeat."""
    with db.read() as c:
        _exam(c, eid)
        rows = db.rows(
            c,
            "SELECT s.id, s.started_at, s.ends_at, s.submitted_at, s.saved_at, s.flags, s.last_seen, "
            "s.repo_name, s.repo_state, s.repo_url, s.repo_error, s.pushed_at, "
            "(SELECT score FROM test_results t WHERE t.session_id=s.id ORDER BY finished_at DESC LIMIT 1) AS score, "
            "(SELECT status FROM test_results t WHERE t.session_id=s.id ORDER BY finished_at DESC LIMIT 1) AS test_status, "
            "u.id AS user_id, u.username, u.first_name, u.last_name, u.github_login "
            "FROM exam_sessions s JOIN users u ON u.id=s.user_id WHERE s.exam_id=? ORDER BY s.flags DESC, u.last_name",
            eid,
        )
        for r in rows:
            r["events"] = db.rows(c, "SELECT at, kind, detail FROM exam_events WHERE session_id=? ORDER BY at DESC LIMIT 50", r["id"])
    return {"now": db.now(), "sessions": rows}


@router.post("/{eid}/sessions/{sid}/push")
def push_again(eid: int, sid: int, v: Viewer = Depends(auth.require("exams.proctor"))):
    """Pushes a submission to its repository again (after an error, or to refresh it)."""
    with db.tx() as c:
        s = db.row(c, "SELECT id, submitted_at FROM exam_sessions WHERE id=? AND exam_id=?", sid, eid)
        if not s:
            raise HTTPException(404, "Session not found.")
        if not s["submitted_at"]:
            raise HTTPException(400, "Not submitted yet.")
        tasks.queue_exam_push(c, sid)
    return {"ok": True}


@router.delete("/{eid}")
def delete_exam(eid: int, keep_github: bool = False, v: Viewer = Depends(auth.require("exams.manage"))):
    """Deletes the exam, its sessions and results; by default also its submission repositories and team on GitHub."""
    with db.tx() as c:
        e = _exam(c, eid)
        names = [r["repo_name"] for r in db.rows(c, "SELECT repo_name FROM exam_sessions WHERE exam_id=? AND repo_name IS NOT NULL", eid)]
        c.execute("DELETE FROM exams WHERE id=?", eid)
        if not keep_github:
            for n in names:
                tasks.enqueue_deletion(c, "delete-repo", n)
            if e["team_slug"]:
                tasks.enqueue_deletion(c, "delete-team", e["team_slug"])
        db.audit(c, v.id, "exam.delete", e["slug"],
                 "GitHub repositories kept" if keep_github else f"{len(names)} GitHub repositories and the team deleted")
    return {"ok": True, "github_deleted": 0 if keep_github else len(names)}


@router.get("/{eid}/export")
def export(eid: int, v: Viewer = Depends(auth.require("exams.proctor"))):
    """Every submission as <username>/<files>, plus a flags.csv."""
    with db.read() as c:
        e = _exam(c, eid)
        rows = db.rows(
            c, "SELECT s.*, u.username FROM exam_sessions s JOIN users u ON u.id=s.user_id WHERE s.exam_id=?", eid,
        )
        events = {r["id"]: db.rows(c, "SELECT at, kind, detail FROM exam_events WHERE session_id=? ORDER BY at", r["id"]) for r in rows}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        lines = ["username,started_at,submitted_at,flags"]
        for r in rows:
            for path, content in json.loads(r["files"]).items():
                z.writestr(f"{r['username']}/{path}", content)
            z.writestr(f"{r['username']}/.enki-events.json", json.dumps(events[r["id"]], indent=1))
            lines.append(f"{r['username']},{r['started_at']:.0f},{r['submitted_at'] or ''},{r['flags']}")
        z.writestr("flags.csv", "\n".join(lines) + "\n")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{e["slug"]}-submissions.zip"'})


# ---------------- students ----------------

def _mine(c: db.Conn, v: Viewer, eid: int) -> dict:
    marks = ",".join("?" * len(v.access.group_ids)) or "NULL"
    e = db.row(
        c, f"SELECT e.* FROM exams e JOIN exam_groups g ON g.exam_id=e.id WHERE e.id=? AND e.status='published' "
           f"AND g.group_id IN ({marks})", eid, *v.access.group_ids,
    )
    if not e:
        raise HTTPException(404, "Exam not found.")
    return e


def _session(c: db.Conn, eid: int, uid: int) -> dict | None:
    s = db.row(c, "SELECT * FROM exam_sessions WHERE exam_id=? AND user_id=?", eid, uid)
    if s:
        s["files"] = json.loads(s["files"])
    return s


@student_router.get("")
def my_exams(v: Viewer = Depends(auth.require_student)):
    marks = ",".join("?" * len(v.access.group_ids)) or "NULL"
    with db.read() as c:
        rows = db.rows(
            c, f"SELECT DISTINCT e.id, e.slug, e.title, e.opens_at, e.closes_at, e.minutes FROM exams e "
               f"JOIN exam_groups g ON g.exam_id=e.id WHERE e.status='published' AND g.group_id IN ({marks}) ORDER BY e.opens_at",
            *v.access.group_ids,
        )
        for r in rows:
            s = db.row(c, "SELECT started_at, ends_at, submitted_at FROM exam_sessions WHERE exam_id=? AND user_id=?", r["id"], v.id)
            r["session"] = s
    return rows


@student_router.get("/{eid}")
def my_exam(eid: int, v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        e = _mine(c, v, eid)
        s = _session(c, eid, v.id)
    out = {k: e[k] for k in ("id", "slug", "title", "opens_at", "closes_at", "minutes")}
    out["compiler"] = bool(e["compiler"])
    out["starter"] = sorted(json.loads(e["files"]))  # the room lets students delete their own files, not these
    out["now"] = db.now()
    out["session"] = s
    # Instructions and files only once started: nobody reads the subject before the clock runs.
    if s:
        out["instructions"] = e["instructions"]
    return out


@student_router.post("/{eid}/start")
def start(eid: int, v: Viewer = Depends(auth.require_student)):
    now = db.now()
    with db.tx() as c:
        e = _mine(c, v, eid)
        s = _session(c, eid, v.id)
        if s:
            return {"ok": True}
        if now < e["opens_at"]:
            raise HTTPException(400, "The exam is not open yet.")
        if now >= e["closes_at"]:
            raise HTTPException(400, "The exam is closed.")
        sid = c.execute(
            "INSERT INTO exam_sessions (exam_id, user_id, started_at, ends_at, files, last_seen) VALUES (?, ?, ?, ?, ?, ?)",
            eid, v.id, now, min(now + e["minutes"] * 60, e["closes_at"]), e["files"], now,
        ).lastrowid
        c.execute("INSERT INTO exam_events (session_id, at, kind) VALUES (?, ?, 'start')", sid, now)
    return {"ok": True}


def _open_session(c: db.Conn, v: Viewer, eid: int) -> dict:
    _mine(c, v, eid)
    s = _session(c, eid, v.id)
    if not s:
        raise HTTPException(400, "Start the exam first.")
    if s["submitted_at"]:
        raise HTTPException(409, "Already submitted.")
    if db.now() > s["ends_at"] + GRACE:
        raise HTTPException(409, "Time is up.")
    return s


@student_router.put("/{eid}/files")
def save(eid: int, body: SaveIn, v: Viewer = Depends(auth.require_student)):
    _check_files(body.files)
    with db.tx() as c:
        s = _open_session(c, v, eid)
        c.execute("UPDATE exam_sessions SET files=?, saved_at=?, last_seen=? WHERE id=?", json.dumps(body.files), db.now(), db.now(), s["id"])
    return {"saved_at": db.now()}


@student_router.post("/{eid}/run")
def run(eid: int, body: RunIn, v: Viewer = Depends(auth.require_student)):
    """Saves the files, then compiles every .c file and runs the program in a sandbox (exams that allow it)."""
    _check_files(body.files)
    with db.tx() as c:
        s = _open_session(c, v, eid)
        if not _mine(c, v, eid)["compiler"]:
            raise HTTPException(403, "This exam has no compiler.")
        now = db.now()
        c.execute("UPDATE exam_sessions SET files=?, saved_at=?, last_seen=? WHERE id=?", json.dumps(body.files), now, now, s["id"])
    try:
        res = sandbox.run(s["id"], body.files, body.valgrind)
    except sandbox.Busy as err:
        raise HTTPException(429, str(err))
    except sandbox.Unavailable as err:
        raise HTTPException(503, f"The compiler is not available: {err}")
    if res["error"]:
        detail = res["error"]
    elif not res["compiled"]:
        detail = "compilation failed"
    elif res["timed_out"]:
        detail = "valgrind, " * body.valgrind + "stopped (too long)"
    else:
        detail = "valgrind, " * body.valgrind + f"exit {res['exit_code']}"
    with db.tx() as c:
        c.execute("INSERT INTO exam_events (session_id, at, kind, detail) VALUES (?, ?, 'run', ?)", s["id"], db.now(), detail)
    res["saved_at"] = now
    return res


@student_router.post("/{eid}/events")
def event(eid: int, body: EventIn, v: Viewer = Depends(auth.require_student)):
    with db.tx() as c:
        _mine(c, v, eid)
        s = _session(c, eid, v.id)
        if not s or s["submitted_at"]:
            return {"ok": True}
        c.execute("INSERT INTO exam_events (session_id, at, kind, detail) VALUES (?, ?, ?, ?)", s["id"], db.now(), body.kind[:30], body.detail)
        flag = 1 if body.kind in FLAG_KINDS else 0
        c.execute("UPDATE exam_sessions SET flags=flags+?, last_seen=? WHERE id=?", flag, db.now(), s["id"])
    return {"ok": True}


@student_router.post("/{eid}/submit")
def submit(eid: int, body: SaveIn, v: Viewer = Depends(auth.require_student)):
    _check_files(body.files)
    with db.tx() as c:
        s = _open_session(c, v, eid)
        late = db.now() > s["ends_at"]
        c.execute("UPDATE exam_sessions SET files=?, saved_at=?, submitted_at=? WHERE id=?", json.dumps(body.files), db.now(), db.now(), s["id"])
        c.execute("INSERT INTO exam_events (session_id, at, kind) VALUES (?, ?, ?)", s["id"], db.now(), "auto-submit" if late else "submit")
        tasks.queue_exam_push(c, s["id"])
    return {"ok": True}
