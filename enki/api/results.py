"""Test results published by Agora.

Agora POSTs one JSON document per finished build it was told to publish, signed with the shared secret:
    X-Enki-Timestamp: <unix seconds>
    X-Enki-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<raw body>">
Deliveries older than 5 minutes are refused (replays); the same build sent twice is stored once.
The repository is found by name (AI-ENKI-<assignment or exam>-<firstname.lastname>), from a name or any GitHub URL.
"""
import hashlib
import hmac
import json
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from .. import auth, config, db
from ..auth import Viewer
from .assignments import _get

router = APIRouter(tags=["results"])
MAX_AGE = 300
MAX_LOG = 200_000
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class AgoraResult(BaseModel):
    source: str = Field(default="agora", max_length=100)
    build_id: int
    job: str = Field(default="", max_length=200)
    repo: str = Field(min_length=1, max_length=300)
    status: str = Field(pattern="^(success|failed|timeout|error|cancelled)$")
    score: str | None = Field(default=None, max_length=40)
    failed_tests: list[list[str]] = Field(default_factory=list, max_length=300)
    style: dict[str, int] | None = None
    commit: str | None = Field(default=None, max_length=64)
    finished_at: float
    log: str | None = None


def repo_name(ref: str) -> str:
    """'git@github.com:org/X.git', 'https://github.com/org/X', 'org/X' or 'X' -> 'X'."""
    ref = ref.strip().rstrip("/")
    ref = ref[:-4] if ref.endswith(".git") else ref
    return re.split(r"[/:]", ref)[-1]


def verify(secret: str, timestamp: str, body: bytes, signature: str, now: float | None = None) -> bool:
    if not secret or not timestamp.isdigit() or not signature.startswith("sha256="):
        return False
    if abs((now or time.time()) - int(timestamp)) > MAX_AGE:
        return False
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature[7:])


@router.post("/api/integrations/agora/results", status_code=201)
async def receive(request: Request):
    body = await request.body()
    if len(body) > 1_000_000:
        raise HTTPException(413, "Payload too large.")
    if not verify(config.AGORA_SECRET, request.headers.get("x-enki-timestamp", ""), body,
                  request.headers.get("x-enki-signature", "")):
        raise HTTPException(401, "Bad or missing signature.")
    try:
        data = AgoraResult.model_validate_json(body)
    except ValidationError as e:
        raise HTTPException(422, str(e.errors()[:3]))
    name = repo_name(data.repo)
    log = ANSI_RE.sub("", data.log)[-MAX_LOG:] if data.log else None
    with db.tx() as c:
        r = db.row(c, "SELECT id FROM repos WHERE name=?", name)
        s = None if r else db.row(c, "SELECT id FROM exam_sessions WHERE repo_name=?", name)
        if not r and not s:
            raise HTTPException(404, f"No ENKI repository named {name}.")
        c.execute(
            "INSERT INTO test_results (repo_id, session_id, source_id, job, status, score, failed, style, commit_sha, log, "
            "finished_at, received_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(source_id) DO NOTHING",
            r and r["id"], s and s["id"], f"{data.source}:{data.build_id}", data.job, data.status, data.score,
            json.dumps([x[:2] for x in data.failed_tests]), json.dumps(data.style) if data.style else None,
            data.commit, log, data.finished_at, db.now(),
        )
    return {"ok": True, "repo": name}


def _rows(c: db.Conn, where: str, *args) -> list[dict]:
    out = db.rows(c, f"SELECT id, job, status, score, failed, style, commit_sha, log IS NOT NULL AS has_log, finished_at "
                     f"FROM test_results WHERE {where} ORDER BY finished_at DESC LIMIT 30", *args)
    for r in out:
        r["failed"] = json.loads(r["failed"])
        r["style"] = json.loads(r["style"]) if r["style"] else None
        r["has_log"] = bool(r["has_log"])
    return out


@router.get("/api/me/results")
def my_latest(v: Viewer = Depends(auth.require_student)):
    """The latest run of every published assignment and exam the student has results for, newest first."""
    latest = "t.id=(SELECT id FROM test_results WHERE {col}=t.{col} ORDER BY finished_at DESC, id DESC LIMIT 1)"
    cols = "t.id, t.job, t.status, t.score, t.style, t.finished_at, (SELECT COUNT(*) FROM test_results WHERE {col}=t.{col}) AS runs"
    with db.read() as c:
        rows = db.rows(
            c,
            f"SELECT 'assignment' AS kind, a.slug AS ref, a.title, {cols.format(col='repo_id')} FROM test_results t "
            f"JOIN repos r ON r.id=t.repo_id JOIN assignments a ON a.id=r.assignment_id "
            f"WHERE r.user_id=? AND a.status='published' AND {latest.format(col='repo_id')} "
            f"UNION ALL "
            f"SELECT 'exam', CAST(e.id AS TEXT), e.title, {cols.format(col='session_id')} FROM test_results t "
            f"JOIN exam_sessions s ON s.id=t.session_id JOIN exams e ON e.id=s.exam_id "
            f"WHERE s.user_id=? AND e.status='published' AND {latest.format(col='session_id')} "
            f"ORDER BY finished_at DESC",
            v.id, v.id,
        )
    for r in rows:
        r["style"] = json.loads(r["style"]) if r["style"] else None
    return rows


@router.get("/api/me/assignments/{slug}/results")
def my_results(slug: str, v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        r = db.row(c, "SELECT r.id FROM repos r JOIN assignments a ON a.id=r.assignment_id WHERE a.slug=? AND r.user_id=?", slug, v.id)
        return _rows(c, "repo_id=?", r["id"]) if r else []


@router.get("/api/me/exams/{eid}/results")
def my_exam_results(eid: int, v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        s = db.row(c, "SELECT id FROM exam_sessions WHERE exam_id=? AND user_id=?", eid, v.id)
        return _rows(c, "session_id=?", s["id"]) if s else []


@router.get("/api/me/results/{rid}/log")
def my_log(rid: int, v: Viewer = Depends(auth.require_student)):
    with db.read() as c:
        t = db.row(c, "SELECT t.log FROM test_results t LEFT JOIN repos r ON r.id=t.repo_id "
                      "LEFT JOIN exam_sessions s ON s.id=t.session_id WHERE t.id=? AND ? IN (r.user_id, s.user_id)", rid, v.id)
    if not t or t["log"] is None:
        raise HTTPException(404, "No log for this run.")
    return {"log": t["log"]}


@router.get("/api/assignments/{aid}/results")
def latest_results(aid: int, v: Viewer = Depends(auth.require_staff)):
    """Latest published result per repository (staff overview)."""
    with db.read() as c:
        _get(c, aid, v)
        rows = db.rows(
            c,
            "SELECT t.repo_id, t.status, t.score, t.finished_at FROM test_results t JOIN repos r ON r.id=t.repo_id "
            "WHERE r.assignment_id=? AND t.finished_at = (SELECT MAX(finished_at) FROM test_results WHERE repo_id=t.repo_id)",
            aid,
        )
    return {str(r["repo_id"]): r for r in rows}
