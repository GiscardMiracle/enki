"""Defenses: a rubric per assignment, one slot per student, grades and feedback published on demand.

Only the graded student ever sees their own result, and only after staff publish the defense.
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
        unscheduled = c.execute(
            "SELECT COUNT(DISTINCT u.id) FROM users u JOIN group_members m ON m.user_id=u.id "
            "JOIN assignment_groups ag ON ag.group_id=m.group_id WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1 "
            "AND u.id NOT IN (SELECT user_id FROM defense_slots WHERE assignment_id=?)", aid, aid,
        ).fetchone()[0]
    for s in slots:
        s["grades"] = json.loads(s["grades"])
        if d:
            s["total"], s["max"] = _total(d["rubric"], s["grades"])
    return {"defense": d, "slots": slots, "staff": staff, "unscheduled": unscheduled}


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
        students = db.rows(
            c,
            "SELECT DISTINCT u.id, u.last_name, u.first_name FROM users u JOIN group_members m ON m.user_id=u.id "
            "JOIN assignment_groups ag ON ag.group_id=m.group_id WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1 "
            "AND u.id NOT IN (SELECT user_id FROM defense_slots WHERE assignment_id=?) ORDER BY u.last_name, u.first_name",
            aid, aid,
        )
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


@router.patch("/slots/{sid}")
def update_slot(aid: int, sid: int, body: SlotPatch, v: Viewer = Depends(auth.require("defenses.manage"))):
    with db.tx() as c:
        a = _get(c, aid, v)
        s = db.row(c, "SELECT id, user_id, starts_at, minutes FROM defense_slots WHERE id=? AND assignment_id=?", sid, aid)
        if not s:
            raise HTTPException(404, "Slot not found.")
        changes: dict = {}
        if body.starts_at is not None:
            changes["starts_at"] = body.starts_at
        if body.minutes is not None:
            changes["minutes"] = body.minutes
        if body.clear_evaluator:
            changes["evaluator_id"] = None
        elif body.evaluator_id is not None:
            changes["evaluator_id"] = body.evaluator_id
        if changes:
            c.execute(f"UPDATE defense_slots SET {', '.join(f'{k}=?' for k in changes)} WHERE id=?", *changes.values(), sid)
        if changes.get("starts_at", s["starts_at"]) != s["starts_at"] or changes.get("minutes", s["minutes"]) != s["minutes"]:
            notify.defense_slot(c, a, s["user_id"], changes.get("starts_at", s["starts_at"]),
                                changes.get("minutes", s["minutes"]), _defense(c, aid)["location"])
    return {"ok": True}


@router.delete("/slots/{sid}")
def delete_slot(aid: int, sid: int, v: Viewer = Depends(auth.require("defenses.manage"))):
    with db.tx() as c:
        _get(c, aid, v)
        c.execute("DELETE FROM defense_slots WHERE id=? AND assignment_id=?", sid, aid)
    return {"ok": True}


@router.put("/slots/{sid}/grade")
def grade(aid: int, sid: int, body: GradeIn, v: Viewer = Depends(auth.require("defenses.grade"))):
    with db.tx() as c:
        _get(c, aid, v)
        d = _defense(c, aid)
        s = db.row(c, "SELECT * FROM defense_slots WHERE id=? AND assignment_id=?", sid, aid)
        if not d or not s:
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
        published = r["published_at"] is not None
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
