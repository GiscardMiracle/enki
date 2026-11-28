"""Who can do what.

Account kind (staff or student) is set when the account is created, but gives nothing on its own:
an account only gets access once it belongs to at least one group of the matching kind.
- students groups (a promotion, e.g. students-2031) receive assignments, exams and defenses.
- staff groups (e.g. evaluators, admins) carry permissions, optionally limited to some student groups.
The owner has every permission and nobody else can edit, demote or delete the owner.
"""
from dataclasses import dataclass, field

from . import db

# permission -> label shown in the UI
PERMISSIONS: dict[str, str] = {
    "users.manage": "Create, edit and deactivate accounts",
    "groups.manage": "Create groups and manage their members",
    "assignments.manage": "Create and edit assignments",
    "defenses.manage": "Schedule defenses",
    "defenses.grade": "Grade defenses and write feedback",
    "results.publish": "Publish results to students",
    "exams.manage": "Create live exams",
    "exams.proctor": "Watch live exams and review flags",
    "integrations.manage": "Configure GitHub and Agora",
}


@dataclass
class Access:
    user_id: int
    kind: str                       # staff | student
    is_owner: bool
    role: str                       # owner | staff | student | pending
    permissions: set[str] = field(default_factory=set)
    group_ids: list[int] = field(default_factory=list)
    # Student groups a staff member works on; None = all of them.
    scope: set[int] | None = None

    def can(self, permission: str) -> bool:
        return self.is_owner or permission in self.permissions

    def sees_student_group(self, group_id: int) -> bool:
        return self.scope is None or group_id in self.scope


def resolve(conn: db.Conn, user: dict) -> Access:
    groups = db.rows(
        conn,
        "SELECT g.id, g.kind FROM groups g JOIN group_members m ON m.group_id = g.id WHERE m.user_id = ?",
        user["id"],
    )
    mine = [g["id"] for g in groups if g["kind"] == ("staff" if user["kind"] == "staff" else "students")]
    acc = Access(user_id=user["id"], kind=user["kind"], is_owner=bool(user["is_owner"]), role="pending", group_ids=mine)
    if acc.is_owner:
        acc.role = "owner"
        acc.permissions = set(PERMISSIONS)
        return acc
    if not mine:
        return acc
    if user["kind"] == "student":
        acc.role = "student"
        return acc
    acc.role = "staff"
    marks = ",".join("?" * len(mine))
    acc.permissions = {
        r["permission"]
        for r in db.rows(conn, f"SELECT permission FROM group_permissions WHERE group_id IN ({marks})", *mine)
    }
    # A staff group with no scope sees every student group, so it widens the whole account.
    scoped: set[int] = set()
    for gid in mine:
        s = {r["student_group_id"] for r in db.rows(conn, "SELECT student_group_id FROM group_scopes WHERE staff_group_id=?", gid)}
        if not s:
            scoped = None  # type: ignore[assignment]
            break
        scoped |= s
    acc.scope = scoped
    return acc
