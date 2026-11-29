"""Staff dashboard: counts and short previews, limited to the student groups the viewer works on."""
from fastapi import APIRouter, Depends

from .. import auth, db
from ..auth import Viewer

router = APIRouter(tags=["overview"])

ACTIONS = {
    "user.create": "created the account", "user.update": "updated the account", "user.delete": "deleted the account",
    "user.invite": "sent a new link to", "group.create": "created the group", "group.update": "updated the group",
    "group.delete": "deleted the group", "group.add": "added members to", "group.remove": "removed members from",
    "assignment.create": "drafted", "assignment.update": "updated", "assignment.publish": "published",
    "assignment.lock": "locked", "assignment.unlock": "unlocked", "assignment.archive": "archived",
    "assignment.delete": "deleted", "defense.save": "set up the defense of", "defense.schedule": "scheduled the defense of",
    "defense.publish": "published the defense results of", "defense.unpublish": "hid the defense results of",
    "exam.create": "created the exam", "exam.update": "updated the exam", "exam.delete": "deleted the exam", "password.set": "set their password",
}


def _assignment_ids(c: db.Conn, v: Viewer) -> list[int]:
    rows = db.rows(c, "SELECT a.id, ag.group_id FROM assignments a LEFT JOIN assignment_groups ag ON ag.assignment_id=a.id")
    seen: dict[int, bool] = {}
    for r in rows:
        ok = v.access.scope is None or (r["group_id"] is not None and r["group_id"] in v.access.scope)
        seen[r["id"]] = seen.get(r["id"], False) or ok
    return [i for i, ok in seen.items() if ok]


@router.get("/api/overview")
def overview(v: Viewer = Depends(auth.require_staff)):
    now = db.now()
    with db.read() as c:
        count = lambda sql, *a: c.execute(sql, *a).fetchone()[0]  # noqa: E731
        ids = _assignment_ids(c, v)
        marks = ",".join("?" * len(ids)) or "NULL"

        deadlines = db.rows(
            c,
            f"SELECT id, slug, title, due_at, starts_at, locked_at FROM assignments WHERE id IN ({marks}) "
            "AND status='published' AND due_at > ? ORDER BY due_at LIMIT 5", *ids, now,
        )
        for a in deadlines:
            states = {r["state"]: r["n"] for r in db.rows(c, "SELECT state, COUNT(*) n FROM repos WHERE assignment_id=? GROUP BY state", a["id"])}
            a["joined"] = states.get("active", 0) + states.get("locked", 0)
            a["repos"] = sum(states.values())
            a["students"] = count(
                "SELECT COUNT(DISTINCT u.id) FROM users u JOIN group_members m ON m.user_id=u.id "
                "JOIN assignment_groups ag ON ag.group_id=m.group_id WHERE ag.assignment_id=? AND u.kind='student' AND u.active=1",
                a["id"],
            )

        tests = db.rows(
            c,
            "SELECT t.id, t.status, t.score, t.finished_at, a.id AS assignment_id, a.title, u.first_name, u.last_name, u.github_login "
            f"FROM test_results t JOIN repos r ON r.id=t.repo_id JOIN assignments a ON a.id=r.assignment_id JOIN users u ON u.id=r.user_id "
            f"WHERE a.id IN ({marks}) ORDER BY t.finished_at DESC LIMIT 6", *ids,
        )

        defenses = db.rows(
            c,
            "SELECT a.id AS assignment_id, a.title, MIN(s.starts_at) AS next_at, COUNT(*) AS slots, "
            "SUM(s.status='scheduled') AS to_grade, d.published_at FROM defense_slots s "
            f"JOIN defenses d ON d.assignment_id=s.assignment_id JOIN assignments a ON a.id=s.assignment_id "
            f"WHERE a.id IN ({marks}) GROUP BY a.id HAVING to_grade > 0 OR MAX(s.starts_at) > ? ORDER BY next_at LIMIT 4",
            *ids, now - 86400,
        )

        exams = db.rows(
            c,
            "SELECT e.id, e.title, e.opens_at, e.closes_at, e.minutes, "
            "(SELECT COUNT(*) FROM exam_sessions s WHERE s.exam_id=e.id) AS started, "
            "(SELECT COUNT(*) FROM exam_sessions s WHERE s.exam_id=e.id AND s.flags > 0) AS flagged "
            "FROM exams e WHERE e.status='published' AND e.closes_at > ? ORDER BY e.opens_at LIMIT 4", now - 3600,
        )

        attention = {
            "repo_errors": count(f"SELECT COUNT(*) FROM repos WHERE state='error' AND assignment_id IN ({marks})", *ids),
            "no_github": count(f"SELECT COUNT(*) FROM repos WHERE state='no-github' AND assignment_id IN ({marks})", *ids),
            "github_queue": count("SELECT COUNT(*) FROM gh_tasks WHERE status IN ('queued', 'running')"),
            "pending": count(
                "SELECT COUNT(*) FROM users u WHERE is_owner=0 AND active=1 "
                "AND NOT EXISTS (SELECT 1 FROM group_members m WHERE m.user_id=u.id)"
            ),
            "invited": count("SELECT COUNT(*) FROM users WHERE password_hash IS NULL AND active=1 AND is_owner=0"),
            "drafts": count(f"SELECT COUNT(*) FROM assignments WHERE status='draft' AND id IN ({marks})", *ids),
        }

        activity = []
        if v.can("users.manage") or v.can("groups.manage"):
            activity = db.rows(
                c,
                "SELECT a.at, a.action, a.target, u.first_name, u.last_name FROM audit a LEFT JOIN users u ON u.id=a.actor_id "
                "WHERE a.action IN (" + ",".join("?" * len(ACTIONS)) + ") ORDER BY a.id DESC LIMIT 8", *ACTIONS,
            )
            for r in activity:
                action = r.pop("action")
                r["verb"] = ACTIONS[action]
                if action == "password.set":  # "<name> set their password": the target is the actor
                    r["target"] = ""

        return {
            "students": count("SELECT COUNT(*) FROM users WHERE kind='student' AND active=1"),
            "staff": count("SELECT COUNT(*) FROM users WHERE kind='staff' AND active=1"),
            "student_groups": count("SELECT COUNT(*) FROM groups WHERE kind='students'"),
            "staff_groups": count("SELECT COUNT(*) FROM groups WHERE kind='staff'"),
            "published": count(f"SELECT COUNT(*) FROM assignments WHERE status='published' AND id IN ({marks})", *ids),
            "pending": attention["pending"],
            "invited": attention["invited"],
            "deadlines": deadlines,
            "tests": tests,
            "defenses": defenses,
            "exams": exams,
            "attention": attention,
            "activity": activity,
        }
