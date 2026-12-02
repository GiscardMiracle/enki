"""Defenses: a rubric per assignment, one slot per student, grades and feedback published on demand.

Only the graded student ever sees their own result, and only after staff publish the defense.
Staff keep full control of the slots: add one by hand, move, resize, change the evaluator, cancel a grading,
delete, or do any of it on a selection (shift, evaluator, swap two, cancel gradings, delete). Students are
emailed when their slot is created, moved or cancelled, unless staff choose not to.
"""
import json
import random
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import auth, db, notify
from ..auth import Viewer
from .assignments import _get

router = APIRouter(prefix="/api/assignments/{aid}/defense", tags=["defenses"])
student_router = APIRouter(prefix="/api/me/defenses", tags=["student"])
KEY_RE = re.compile(r"^[a-z0-9_]{1,30}$")


class Criterion(BaseModel):
    key: str
    label: str = Field(min_length=1, max_length=120)
    max: float = Field(gt=0, le=1000)


class DefenseIn(BaseModel):
    location: str = Field(default="", max_length=200)
    rubric: list[Criterion] = Field(default_factory=list, max_length=40)


class ScheduleIn(BaseModel):
    start: float                                   # first slot (epoch seconds)
    minutes: int = Field(default=20, ge=5, le=240)
    gap: int = Field(default=0, ge=0, le=120)      # minutes between two slots
    evaluator_id: int | None = None
    order: str = Field(default="name", pattern="^(name|random)$")


class SlotPatch(BaseModel):
    starts_at: float | None = None
    minutes: int | None = Field(default=None, ge=5, le=240)
    evaluator_id: int | None = None
    clear_evaluator: bool = False
    notify: bool = True                            # email the student when the time changes


class SlotIn(BaseModel):
    user_id: int
    starts_at: float
    minutes: int = Field(default=20, ge=5, le=240)
    evaluator_id: int | None = None
    notify: bool = True


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)
    action: str = Field(pattern="^(shift|evaluator|swap|reset|delete)$")
    minutes: int = Field(default=0, ge=-24 * 60 * 30, le=24 * 60 * 30)   # shift
    evaluator_id: int | None = None                                       # evaluator (None: nobody)
    notify: bool = True


class GradeIn(BaseModel):
    status: str = Field(pattern="^(graded|absent|scheduled)$")
    grades: dict[str, float] = Field(default_factory=dict)
    feedback: str = Field(default="", max_length=20_000)
    private_note: str = Field(default="", max_length=20_000)


def _defense(c: db.Conn, aid: int) -> dict | None:
    d = db.row(c, "SELECT * FROM defenses WHERE assignment_id=?", aid)
    if d:
        d["rubric"] = json.loads(d["rubric"])
    return d


def _total(rubric: list[dict], grades: dict) -> tuple[float, float]:
    return (round(sum(float(grades.get(r["key"], 0)) for r in rubric), 2), round(sum(r["max"] for r in rubric), 2))


def _slot(c: db.Conn, aid: int, sid: int) -> dict:
    s = db.row(c, "SELECT * FROM defense_slots WHERE id=? AND assignment_id=?", sid, aid)
    if not s:
        raise HTTPException(404, "Slot not found.")
    return s


def _check_evaluator(c: db.Conn, evaluator_id: int | None) -> None:
    if evaluator_id is not None and not db.row(c, "SELECT 1 FROM users WHERE id=? AND kind='staff' AND active=1", evaluator_id):
        raise HTTPException(400, "The evaluator must be an active staff member.")


def _students(c: db.Conn, aid: int) -> list[dict]:
    """Active students of the assignment's groups who have no slot yet."""
    return db.rows(
        c,
        "SELECT DISTINCT u.id, u.username, u.last_name, u.first_name FROM users u JOIN group_members m ON m.user_id=u.id "
        "JOIN assignment_groups ag ON ag.group_id=m.group_id WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1 "
        "AND u.id NOT IN (SELECT user_id FROM defense_slots WHERE assignment_id=?) ORDER BY u.last_name, u.first_name",
        aid, aid,
    )


def _moved(c: db.Conn, a: dict, s: dict, starts_at: float, minutes: int, notify_student: bool) -> None:
    if notify_student and (starts_at != s["starts_at"] or minutes != s["minutes"]):
        notify.defense_slot(c, a, s["user_id"], starts_at, minutes, _defense(c, a["id"])["location"])


def _cancelled(c: db.Conn, a: dict, s: dict, notify_student: bool) -> None:
    # nobody needs a mail about a past slot or a defense that already happened
    if notify_student and s["status"] == "scheduled" and s["starts_at"] > db.now():
        notify.defense_cancelled(c, a, s["user_id"], s["starts_at"])


def _reset(c: db.Conn, sid: int) -> None:
    """Back to 'to grade': points, feedback and grader cleared. The private note stays (staff memory)."""
    c.execute("UPDATE defense_slots SET status='scheduled', grades='{}', feedback='', graded_by=NULL, graded_at=NULL WHERE id=?", sid)


@router.get("")
def get_defense(aid: int, v: Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        _get(c, aid, v)
        d = _defense(c, aid)
        slots = db.rows(
            c,
            "SELECT s.*, u.username, u.first_name, u.last_name, u.github_login, "
            "e.first_name AS evaluator_first, e.last_name AS evaluator_last "
            "FROM defense_slots s JOIN users u ON u.id=s.user_id LEFT JOIN users e ON e.id=s.evaluator_id "
            "WHERE s.assignment_id=? ORDER BY s.starts_at, u.last_name",
            aid,
        )
        staff = db.rows(c, "SELECT id, first_name, last_name FROM users WHERE kind='staff' AND active=1 ORDER BY last_name")
        students = _students(c, aid)
    for s in slots:
        s["grades"] = json.loads(s["grades"])
        if d:
            s["total"], s["max"] = _total(d["rubric"], s["grades"])
    return {"defense": d, "slots": slots, "staff": staff, "unscheduled": len(students),
            "students": [{k: u[k] for k in ("id", "username", "first_name", "last_name")} for u in students]}


@router.put("")
def save_defense(aid: int, body: DefenseIn, v: Viewer = Depends(auth.require("defenses.manage"))):
    keys = [r.key for r in body.rubric]
    if len(set(keys)) != len(keys) or not all(KEY_RE.match(k) for k in keys):
        raise HTTPException(400, "Each criterion needs a unique key: lowercase letters, digits, underscores.")
    with db.tx() as c:
        a = _get(c, aid, v)
        c.execute(
            "INSERT INTO defenses (assignment_id, location, rubric, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(assignment_id) DO UPDATE SET location=excluded.location, rubric=excluded.rubric, updated_at=excluded.updated_at",
            aid, body.location.strip(), json.dumps([r.model_dump() for r in body.rubric]), db.now(),
        )
        db.audit(c, v.id, "defense.save", a["slug"])
    return {"ok": True}


@router.post("/schedule")
def schedule(aid: int, body: ScheduleIn, v: Viewer = Depends(auth.require("defenses.manage"))):
    """One slot per student who has none yet, one after the other from `start` (after existing slots)."""
    with db.tx() as c:
        a = _get(c, aid, v)
        if not _defense(c, aid):
            raise HTTPException(400, "Save the defense settings first.")
        _check_evaluator(c, body.evaluator_id)
        students = _students(c, aid)
        if body.order == "random":
            random.shuffle(students)
        location = _defense(c, aid)["location"]
        last = c.execute("SELECT MAX(starts_at + minutes*60) FROM defense_slots WHERE assignment_id=?", aid).fetchone()[0]
        t = max(body.start, last or 0)
        for s in students:
            c.execute(
                "INSERT INTO defense_slots (assignment_id, user_id, starts_at, minutes, evaluator_id) VALUES (?, ?, ?, ?, ?)",
                aid, s["id"], t, body.minutes, body.evaluator_id,
            )
            notify.defense_slot(c, a, s["id"], t, body.minutes, location)
            t += (body.minutes + body.gap) * 60
        db.audit(c, v.id, "defense.schedule", a["slug"], f"{len(students)} slots")
    return {"created": len(students)}


@router.delete("")
def delete_defense(aid: int, v: Viewer = Depends(auth.require("defenses.manage"))):
    """Removes the rubric, every slot and every grade. Nobody is emailed: staff tell the students themselves."""
    with db.tx() as c:
        a = _get(c, aid, v)
        n = c.execute("SELECT COUNT(*) FROM defense_slots WHERE assignment_id=?", aid).fetchone()[0]
        c.execute("DELETE FROM defense_slots WHERE assignment_id=?", aid)
        c.execute("DELETE FROM defenses WHERE assignment_id=?", aid)
        db.audit(c, v.id, "defense.delete", a["slug"], f"{n} slots")
    return {"ok": True}


@router.post("/slots")
def add_slot(aid: int, body: SlotIn, v: Viewer = Depends(auth.require("defenses.manage"))):
    """One slot by hand, for a student of the assignment who has none."""
    with db.tx() as c:
        a = _get(c, aid, v)
        d = _defense(c, aid)
        if not d:
            raise HTTPException(400, "Save the defense settings first.")
        if body.user_id not in {u["id"] for u in _students(c, aid)}:
            raise HTTPException(400, "This student already has a slot, or is not given this assignment.")
        _check_evaluator(c, body.evaluator_id)
        sid = c.execute(
            "INSERT INTO defense_slots (assignment_id, user_id, starts_at, minutes, evaluator_id) VALUES (?, ?, ?, ?, ?)",
            aid, body.user_id, body.starts_at, body.minutes, body.evaluator_id,
        ).lastrowid
        if body.notify:
            notify.defense_slot(c, a, body.user_id, body.starts_at, body.minutes, d["location"])
        db.audit(c, v.id, "defense.slot.add", a["slug"], str(body.user_id))
    return {"id": sid}


@router.patch("/slots/{sid}")
def update_slot(aid: int, sid: int, body: SlotPatch, v: Viewer = Depends(auth.require("defenses.manage"))):
    with db.tx() as c:
        a = _get(c, aid, v)
        s = _slot(c, aid, sid)
        changes: dict = {}
        if body.starts_at is not None:
            changes["starts_at"] = body.starts_at
        if body.minutes is not None:
            changes["minutes"] = body.minutes
        if body.clear_evaluator:
            changes["evaluator_id"] = None
        elif body.evaluator_id is not None:
            _check_evaluator(c, body.evaluator_id)
            changes["evaluator_id"] = body.evaluator_id
        if changes:
            c.execute(f"UPDATE defense_slots SET {', '.join(f'{k}=?' for k in changes)} WHERE id=?", *changes.values(), sid)
            db.audit(c, v.id, "defense.slot.update", a["slug"], str(s["user_id"]))
        _moved(c, a, s, changes.get("starts_at", s["starts_at"]), changes.get("minutes", s["minutes"]), body.notify)
    return {"ok": True}


@router.delete("/slots/{sid}")
def delete_slot(aid: int, sid: int, notify: bool = True, v: Viewer = Depends(auth.require("defenses.manage"))):
    """The student goes back to 'without a slot' (grade included); emailed if the slot was still to come."""
    with db.tx() as c:
        a = _get(c, aid, v)
        s = _slot(c, aid, sid)
        c.execute("DELETE FROM defense_slots WHERE id=?", sid)
        _cancelled(c, a, s, notify)
        db.audit(c, v.id, "defense.slot.delete", a["slug"], str(s["user_id"]))
    return {"ok": True}


@router.post("/slots/{sid}/reset")
def reset_grade(aid: int, sid: int, v: Viewer = Depends(auth.require("defenses.grade"))):
    """Cancels a grading (or an absence): the slot is 'to grade' again."""
    with db.tx() as c:
        a = _get(c, aid, v)
        s = _slot(c, aid, sid)
        _reset(c, sid)
        db.audit(c, v.id, "defense.grade.reset", a["slug"], str(s["user_id"]))
    return {"ok": True}


@router.post("/slots/bulk")
def bulk(aid: int, body: BulkIn, v: Viewer = Depends(auth.require("defenses.manage"))):
    """One action on several slots: shift by N minutes, set the evaluator, swap two, cancel gradings, delete."""
    with db.tx() as c:
        a = _get(c, aid, v)
        ids = list(dict.fromkeys(body.ids))
        slots = [_slot(c, aid, sid) for sid in ids]
        if body.action == "shift":
            for s in slots:
                c.execute("UPDATE defense_slots SET starts_at=? WHERE id=?", s["starts_at"] + body.minutes * 60, s["id"])
                _moved(c, a, s, s["starts_at"] + body.minutes * 60, s["minutes"], body.notify)
        elif body.action == "evaluator":
            _check_evaluator(c, body.evaluator_id)
            c.execute(f"UPDATE defense_slots SET evaluator_id=? WHERE id IN ({','.join('?' * len(ids))})", body.evaluator_id, *ids)
        elif body.action == "swap":
            if len(slots) != 2:
                raise HTTPException(400, "Select exactly two slots to swap.")
            x, y = slots
            c.execute("UPDATE defense_slots SET starts_at=?, minutes=?, evaluator_id=? WHERE id=?",
                      y["starts_at"], y["minutes"], y["evaluator_id"], x["id"])
            c.execute("UPDATE defense_slots SET starts_at=?, minutes=?, evaluator_id=? WHERE id=?",
                      x["starts_at"], x["minutes"], x["evaluator_id"], y["id"])
            _moved(c, a, x, y["starts_at"], y["minutes"], body.notify)
            _moved(c, a, y, x["starts_at"], x["minutes"], body.notify)
        elif body.action == "reset":
            if not v.can("defenses.grade"):
                raise HTTPException(403, "Cancelling gradings needs the defenses.grade permission.")
            for s in slots:
                _reset(c, s["id"])
        else:
            for s in slots:
                c.execute("DELETE FROM defense_slots WHERE id=?", s["id"])
                _cancelled(c, a, s, body.notify)
        db.audit(c, v.id, f"defense.bulk.{body.action}", a["slug"], f"{len(ids)} slots")
    return {"ok": True, "count": len(ids)}


@router.put("/slots/{sid}/grade")
def grade(aid: int, sid: int, body: GradeIn, v: Viewer = Depends(auth.require("defenses.grade"))):
    with db.tx() as c:
        _get(c, aid, v)
        d = _defense(c, aid)
        s = _slot(c, aid, sid)
        if not d:
            raise HTTPException(404, "Slot not found.")
        limits = {r["key"]: r["max"] for r in d["rubric"]}
        for k, val in body.grades.items():
            if k not in limits:
                raise HTTPException(400, f"Unknown criterion {k!r}.")
            if not 0 <= val <= limits[k]:
                raise HTTPException(400, f"{k}: between 0 and {limits[k]:g}.")
        c.execute(
            "UPDATE defense_slots SET status=?, grades=?, feedback=?, private_note=?, graded_by=?, graded_at=? WHERE id=?",
            body.status, json.dumps(body.grades), body.feedback, body.private_note, v.id, db.now(), sid,
        )
    return {"ok": True}


@router.post("/publish")
def publish(aid: int, v: Viewer = Depends(auth.require("results.publish"))):
    with db.tx() as c:
        a = _get(c, aid, v)
        if not _defense(c, aid):
            raise HTTPException(400, "No defense to publish.")
        now = db.now()
        c.execute("UPDATE defenses SET published_at=? WHERE assignment_id=?", now, aid)
        for s in db.rows(c, "SELECT user_id FROM defense_slots WHERE assignment_id=? AND status IN ('graded', 'absent')", aid):
            notify.defense_results(c, a, s["user_id"], now)
        db.audit(c, v.id, "defense.publish", a["slug"])
    return {"ok": True}


@router.post("/unpublish")
def unpublish(aid: int, v: Viewer = Depends(auth.require("results.publish"))):
    with db.tx() as c:
        a = _get(c, aid, v)
        c.execute("UPDATE defenses SET published_at=NULL WHERE assignment_id=?", aid)
        db.audit(c, v.id, "defense.unpublish", a["slug"])
    return {"ok": True}


@student_router.get("")
def my_defenses(v: Viewer = Depends(auth.require_student)):
    """The student's own slots; grades and feedback only once published. Never the private note."""
    with db.read() as c:
        rows = db.rows(
            c,
            "SELECT s.starts_at, s.minutes, s.status, s.grades, s.feedback, d.location, d.rubric, d.published_at, "
            "a.slug, a.title FROM defense_slots s JOIN defenses d ON d.assignment_id=s.assignment_id "
            "JOIN assignments a ON a.id=s.assignment_id WHERE s.user_id=? AND a.status!='draft' ORDER BY s.starts_at",
            v.id,
        )
    out = []
    for r in rows:
        rubric = json.loads(r.pop("rubric"))
        grades = json.loads(r.pop("grades"))
        published = r["published_at"] is not None and r["status"] in ("graded", "absent")
        item = {**r, "result": None}
        if published:
            total, maximum = _total(rubric, grades)
            item["result"] = {
                "status": r["status"], "total": total, "max": maximum, "feedback": r["feedback"],
                "criteria": [{"label": c_["label"], "max": c_["max"], "points": grades.get(c_["key"])} for c_ in rubric],
            }
        else:
            item["status"] = "scheduled"
        item.pop("feedback")
        out.append(item)
    return out
