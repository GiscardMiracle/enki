"""Email notifications to students, through a durable outbox.

Requests (and the task loop) only add rows to `mail_outbox`, inside their own transaction; a background loop sends
them over SMTP and retries failures with backoff. Each notification has a unique key, so the same event never mails
twice. Without SMTP configured nothing is queued at all.

Events: an assignment opens for the student, a defense slot is scheduled, moved or cancelled, defense results are published,
a live exam is published (or its dates change).
"""
import asyncio
import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config, db, mailer

log = logging.getLogger("enki.notify")
POLL = 5
MAX_ATTEMPTS = 5


def _zone() -> ZoneInfo:
    try:
        return ZoneInfo(config.TZ or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def when(ts: float) -> str:
    """'Monday 1 December 2026, 09:00 CET' in ENKI_TZ."""
    d = datetime.fromtimestamp(ts, _zone())
    return f"{d:%A} {d.day} {d:%B %Y, %H:%M} {d.tzname()}"


def queue(c: db.Conn, user_id: int, key: str, subject: str, paragraphs: list[str],
          action: tuple[str, str] | None = None) -> None:
    """Adds a mail for an active user unless the same key was already queued."""
    if not mailer.enabled():
        return
    u = db.row(c, "SELECT email, first_name FROM users WHERE id=? AND active=1", user_id)
    if not u:
        return
    body = json.dumps({"paragraphs": [f"Hello {u['first_name']},", *paragraphs], "action": list(action) if action else None})
    c.execute(
        "INSERT INTO mail_outbox (key, user_id, to_addr, subject, body, run_after, created_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(key) DO NOTHING",
        key, user_id, u["email"], subject, body, db.now(), db.now(),
    )


def link(path: str) -> str:
    return f"{config.BASE_URL}{path}"


# ---------------- events ----------------

def assignment_opened(c: db.Conn, a: dict, user_id: int, repo: str, has_github: bool) -> None:
    repo_line = (
        f"Your repository {repo} is being created on GitHub: accept the invitation GitHub sends you to start pushing."
        if has_github else
        "No GitHub username is linked to your account yet, so your repository cannot be created: send it to the ENKI team."
    )
    queue(c, user_id, f"assignment-open:{a['id']}:{user_id}", f"New assignment: {a['title']}",
          [f"A new assignment is open for you: {a['title']}.", f"Deadline: {when(a['due_at'])}.", repo_line],
          ("Open the assignment", link(f"/assignments/{a['slug']}")))


def defense_slot(c: db.Conn, a: dict, user_id: int, starts_at: float, minutes: int, location: str) -> None:
    lines = [f"Your defense for {a['title']} is scheduled on {when(starts_at)} ({minutes} minutes)."]
    if location:
        lines.append(f"Location: {location}.")
    queue(c, user_id, f"defense-slot:{a['id']}:{user_id}:{starts_at:.0f}", f"Defense scheduled: {a['title']}", lines,
          ("See it on ENKI", link(f"/assignments/{a['slug']}")))


def defense_cancelled(c: db.Conn, a: dict, user_id: int, starts_at: float) -> None:
    queue(c, user_id, f"defense-cancel:{a['id']}:{user_id}:{starts_at:.0f}", f"Defense cancelled: {a['title']}",
          [f"Your defense for {a['title']} on {when(starts_at)} is cancelled.",
           "If you get a new slot, you will receive another email."],
          ("See it on ENKI", link(f"/assignments/{a['slug']}")))


def defense_results(c: db.Conn, a: dict, user_id: int, published_at: float) -> None:
    queue(c, user_id, f"defense-results:{a['id']}:{user_id}:{published_at:.0f}", f"Defense results: {a['title']}",
          [f"The results of your defense for {a['title']} are available: your grade and the evaluator's feedback."],
          ("See my results", link(f"/assignments/{a['slug']}")))


def exam_published(c: db.Conn, e: dict, user_id: int) -> None:
    queue(c, user_id, f"exam:{e['id']}:{user_id}:{e['opens_at']:.0f}:{e['closes_at']:.0f}:{e['minutes']}",
          f"Live exam: {e['title']}",
          [f"A live exam is scheduled for you: {e['title']}.",
           f"You can start it between {when(e['opens_at'])} and {when(e['closes_at'])}; "
           f"you then have {e['minutes']} minutes (never past the closing time).",
           "It runs in full screen: leaving the window, switching tabs and pasting are recorded and shown to the proctors."],
          ("Open ENKI", link(f"/exams/{e['id']}")))


# ---------------- sending ----------------

def flush(limit: int = 50) -> int:
    """Sends due mails (blocking). Returns how many were tried."""
    if not mailer.enabled():
        return 0
    with db.read() as c:
        due = db.rows(c, "SELECT * FROM mail_outbox WHERE status='queued' AND run_after<=? ORDER BY id LIMIT ?", db.now(), limit)
    for m in due:
        body = json.loads(m["body"])
        try:
            mailer.deliver(m["to_addr"], m["subject"], body["paragraphs"], tuple(body["action"]) if body["action"] else None)
        except Exception as e:  # noqa: BLE001 - recorded and retried
            attempts = m["attempts"] + 1
            log.warning("mail %s to %s failed (attempt %s): %s", m["id"], m["to_addr"], attempts, e)
            with db.tx() as c:
                c.execute("UPDATE mail_outbox SET attempts=?, error=?, status=?, run_after=? WHERE id=?",
                          attempts, str(e)[:300], "failed" if attempts >= MAX_ATTEMPTS else "queued",
                          db.now() + 60 * 2 ** attempts, m["id"])
            continue
        with db.tx() as c:
            c.execute("UPDATE mail_outbox SET status='sent', error=NULL, sent_at=? WHERE id=?", db.now(), m["id"])
    return len(due)


def prune() -> None:
    """Keeps the table small: sent mails are forgotten after 30 days."""
    with db.tx() as c:
        c.execute("DELETE FROM mail_outbox WHERE status='sent' AND sent_at < ?", db.now() - 30 * 86400)


async def sender() -> None:
    await asyncio.to_thread(prune)
    while True:
        try:
            sent = await asyncio.to_thread(flush)
        except Exception:
            log.exception("mail sender crashed")
            sent = 0
        if not sent:
            await asyncio.sleep(POLL)
