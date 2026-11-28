"""SQLite storage (WAL): one short-lived connection per unit of work."""
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY,
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,   -- firstname.lastname, ASCII
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    github_login    TEXT UNIQUE COLLATE NOCASE,
    github_id       INTEGER UNIQUE,                         -- set at the first GitHub sign-in
    kind            TEXT NOT NULL CHECK (kind IN ('staff', 'student')),
    is_owner        INTEGER NOT NULL DEFAULT 0,
    active          INTEGER NOT NULL DEFAULT 1,
    password_hash   TEXT,
    -- Bumped on password change or deactivation: invalidates the sessions opened before.
    session_version INTEGER NOT NULL DEFAULT 0,
    created_at      REAL NOT NULL,
    created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    last_login      REAL
);
-- At most one owner.
CREATE UNIQUE INDEX IF NOT EXISTS users_one_owner ON users(is_owner) WHERE is_owner = 1;

-- Groups give access. 'students' groups (a promotion) receive assignments;
-- 'staff' groups carry permissions, optionally limited to some student groups.
CREATE TABLE IF NOT EXISTS groups (
    id          INTEGER PRIMARY KEY,
    slug        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('students', 'staff')),
    description TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    added_at REAL NOT NULL,
    PRIMARY KEY (group_id, user_id)
);
CREATE INDEX IF NOT EXISTS group_members_user ON group_members(user_id);

CREATE TABLE IF NOT EXISTS group_permissions (
    group_id   INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    permission TEXT NOT NULL,
    PRIMARY KEY (group_id, permission)
);

-- Student groups a staff group works on. No row = every student group.
CREATE TABLE IF NOT EXISTS group_scopes (
    staff_group_id   INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    student_group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    PRIMARY KEY (staff_group_id, student_group_id)
);

-- One-time links: account activation and password reset. Only the hash of the token is stored.
CREATE TABLE IF NOT EXISTS tokens (
    hash       TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose    TEXT NOT NULL CHECK (purpose IN ('invite', 'reset')),
    expires_at REAL NOT NULL,
    used_at    REAL,
    created_at REAL NOT NULL
);

-- An assignment is given to one or more student groups; each student gets their own repository.
CREATE TABLE IF NOT EXISTS assignments (
    id            INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE COLLATE NOCASE,   -- part of the repository names
    title         TEXT NOT NULL,
    summary       TEXT NOT NULL DEFAULT '',
    description   TEXT NOT NULL DEFAULT '',              -- Markdown
    starts_at     REAL,                                  -- visible to students from then (NULL = on publish)
    due_at        REAL NOT NULL,
    lock_at_due   INTEGER NOT NULL DEFAULT 1,            -- push access becomes read-only at the deadline
    template_repo TEXT NOT NULL DEFAULT '',              -- owner/name of a template repository, or empty
    status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    team_slug     TEXT,                                  -- the assignment's secret GitHub team
    locked_at     REAL,                                  -- when the deadline lock was applied
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS assignment_groups (
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    group_id      INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    PRIMARY KEY (assignment_id, group_id)
);

-- One student repository per assignment.
-- state: queued -> invited (invitation pending) -> active (accepted); locked after the deadline; error on failure.
CREATE TABLE IF NOT EXISTS repos (
    id            INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    url           TEXT,
    state         TEXT NOT NULL DEFAULT 'queued'
                  CHECK (state IN ('queued', 'invited', 'active', 'locked', 'error', 'no-github')),
    error         TEXT,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL,
    UNIQUE (assignment_id, user_id),
    UNIQUE (name)
);

-- Durable queue of GitHub operations, retried with backoff (see tasks.py).
CREATE TABLE IF NOT EXISTS gh_tasks (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,           -- team | repo | lock | unlock | check | delete-repo | delete-team
    assignment_id INTEGER REFERENCES assignments(id) ON DELETE CASCADE,
    repo_id       INTEGER REFERENCES repos(id) ON DELETE CASCADE,
    target        TEXT,                    -- repository or team name, for deletions (the rows are gone by then)
    status        TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts      INTEGER NOT NULL DEFAULT 0,
    run_after     REAL NOT NULL,
    error         TEXT,
    created_at    REAL NOT NULL,
    finished_at   REAL
);
CREATE INDEX IF NOT EXISTS gh_tasks_due ON gh_tasks(status, run_after);

-- Defense of an assignment: a rubric, one slot per student, results visible to the student once published.
CREATE TABLE IF NOT EXISTS defenses (
    assignment_id INTEGER PRIMARY KEY REFERENCES assignments(id) ON DELETE CASCADE,
    location      TEXT NOT NULL DEFAULT '',
    rubric        TEXT NOT NULL DEFAULT '[]',   -- JSON [{"key", "label", "max"}]
    published_at  REAL,
    updated_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS defense_slots (
    id            INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL REFERENCES defenses(assignment_id) ON DELETE CASCADE,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    starts_at     REAL NOT NULL,
    minutes       INTEGER NOT NULL DEFAULT 20,
    evaluator_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    status        TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'graded', 'absent')),
    grades        TEXT NOT NULL DEFAULT '{}',   -- JSON {key: points}
    feedback      TEXT NOT NULL DEFAULT '',     -- shown to the student once published
    private_note  TEXT NOT NULL DEFAULT '',     -- staff only
    graded_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    graded_at     REAL,
    UNIQUE (assignment_id, user_id)
);

-- Test results pushed by Agora (signed webhook), attached to a student repository.
CREATE TABLE IF NOT EXISTS test_results (
    id          INTEGER PRIMARY KEY,
    repo_id     INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    source_id   TEXT NOT NULL UNIQUE,           -- "<agora host>:<build id>", makes deliveries idempotent
    job         TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL,                  -- success | failed | timeout | error
    score       TEXT,
    failed      TEXT NOT NULL DEFAULT '[]',     -- JSON [[section, label], ...]
    style       TEXT,                           -- JSON {"major", "minor", "info"} or NULL
    commit_sha  TEXT,
    log         TEXT,                           -- only when the job allows students to read it
    finished_at REAL NOT NULL,
    received_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS test_results_repo ON test_results(repo_id, finished_at);

-- Live exams: timed, written in the browser, every focus loss recorded.
CREATE TABLE IF NOT EXISTS exams (
    id           INTEGER PRIMARY KEY,
    slug         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    title        TEXT NOT NULL,
    instructions TEXT NOT NULL DEFAULT '',           -- Markdown
    files        TEXT NOT NULL DEFAULT '{}',         -- JSON {path: starter content}
    opens_at     REAL NOT NULL,                      -- students can start from then
    closes_at    REAL NOT NULL,                      -- nobody can start or save after this
    minutes      INTEGER NOT NULL,                   -- time allowed once started
    status       TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_groups (
    exam_id  INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    PRIMARY KEY (exam_id, group_id)
);

CREATE TABLE IF NOT EXISTS exam_sessions (
    id           INTEGER PRIMARY KEY,
    exam_id      INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    started_at   REAL NOT NULL,
    ends_at      REAL NOT NULL,
    submitted_at REAL,
    files        TEXT NOT NULL DEFAULT '{}',
    saved_at     REAL,
    flags        INTEGER NOT NULL DEFAULT 0,
    last_seen    REAL,
    UNIQUE (exam_id, user_id)
);

CREATE TABLE IF NOT EXISTS exam_events (
    id         INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    at         REAL NOT NULL,
    kind       TEXT NOT NULL,     -- start | blur | hidden | fullscreen-exit | paste | offline | submit | auto-submit
    detail     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS exam_events_session ON exam_events(session_id, at);

CREATE TABLE IF NOT EXISTS audit (
    id        INTEGER PRIMARY KEY,
    at        REAL NOT NULL,
    actor_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action    TEXT NOT NULL,
    target    TEXT NOT NULL DEFAULT '',
    detail    TEXT NOT NULL DEFAULT ''
);
"""


def now() -> float:
    return time.time()


class Conn(sqlite3.Connection):
    """execute(sql, *params) instead of execute(sql, (params,))."""

    def execute(self, sql, *args):
        return super().execute(sql, args)


def _connect() -> Conn:
    conn = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None, factory=Conn)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def tx():
    """Read-write unit of work."""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


@contextmanager
def read():
    """Read-only unit of work: never waits for the writer (WAL)."""
    conn = _connect()
    try:
        conn.execute("BEGIN")
        yield conn
    finally:
        conn.close()


def init() -> None:
    config.ensure_dirs()
    conn = _connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migrate(conn)
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    """Columns added after the first release (CREATE TABLE IF NOT EXISTS leaves old tables as they are)."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(gh_tasks)")}
    if "target" not in cols:
        conn.execute("ALTER TABLE gh_tasks ADD COLUMN target TEXT")


def rows(conn: Conn, sql: str, *args) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, *args).fetchall()]


def row(conn: Conn, sql: str, *args) -> dict | None:
    r = conn.execute(sql, *args).fetchone()
    return dict(r) if r else None


def audit(conn: Conn, actor_id: int | None, action: str, target: str = "", detail: str = "") -> None:
    conn.execute(
        "INSERT INTO audit (at, actor_id, action, target, detail) VALUES (?, ?, ?, ?, ?)",
        now(), actor_id, action, target, detail,
    )
