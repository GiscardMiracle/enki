"""Email notifications: queued with the event, sent once by the outbox, retried on failure."""
import time

import pytest
from conftest import login
from fake_github import FakeGitHub

from enki import config, db, github, mailer, notify, tasks


@pytest.fixture()
def outbox(client, monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(config, "TZ", "Europe/Paris")
    monkeypatch.setattr(mailer, "_send_now", lambda to, subject, text, html: sent.append({"to": to, "subject": subject, "text": text}))
    fake = FakeGitHub()
    github.set_client(fake)
    yield sent
    github.set_client(None)


def _promo(client):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student", "email": "jean@example.com",
                                    "github_login": "jd", "groups": [promo]})
    client.post("/api/users", json={"first_name": "Sans", "last_name": "Github", "kind": "student", "email": "sans@example.com",
                                    "groups": [promo]})
    return promo


def _mails(sent, to=None):
    return [m for m in sent if m["subject"] != "Your ENKI account is ready" and (to is None or m["to"] == to)]


def test_assignment_opening_mails_each_student_once(client, outbox):
    promo = _promo(client)
    due = time.time() + 48 * 3600
    aid = client.post("/api/assignments", json={"slug": "my-printf", "title": "my_printf", "due_at": due, "groups": [promo]}).json()["id"]
    notify.flush()
    assert _mails(outbox) == []  # a draft says nothing
    client.post(f"/api/assignments/{aid}/publish")
    tasks.reconcile_all()
    tasks.run_pending()
    notify.flush()
    notify.flush()
    jean, sans = _mails(outbox, "jean@example.com"), _mails(outbox, "sans@example.com")
    assert len(jean) == 1 and len(sans) == 1
    assert jean[0]["subject"] == "New assignment: my_printf"
    assert "AI-ENKI-my-printf-jean.dupont" in jean[0]["text"] and notify.when(due) in jean[0]["text"]
    assert "No GitHub username" in sans[0]["text"]
    assert f"{config.BASE_URL}/assignments/my-printf" in jean[0]["text"]


def test_defense_schedule_move_and_results(client, outbox):
    promo = _promo(client)
    aid = client.post("/api/assignments", json={"slug": "my-ls", "title": "my_ls", "due_at": time.time() + 3600, "groups": [promo]}).json()["id"]
    client.put(f"/api/assignments/{aid}/defense", json={"location": "Room 2", "rubric": [{"key": "code", "label": "Code", "max": 10}]})
    start = time.time() + 86400
    client.post(f"/api/assignments/{aid}/defense/schedule", json={"start": start, "minutes": 20, "gap": 0, "order": "name"})
    notify.flush()
    slots = _mails(outbox)
    assert len(slots) == 2 and all("Room 2" in m["text"] and m["subject"] == "Defense scheduled: my_ls" for m in slots)

    slot = next(s for s in client.get(f"/api/assignments/{aid}/defense").json()["slots"] if s["username"] == "jean.dupont")
    client.patch(f"/api/assignments/{aid}/defense/slots/{slot['id']}", json={"starts_at": start + 3600})
    client.patch(f"/api/assignments/{aid}/defense/slots/{slot['id']}", json={"evaluator_id": None})  # no time change: no mail
    notify.flush()
    moved = _mails(outbox, "jean@example.com")
    assert len(moved) == 2 and notify.when(start + 3600) in moved[1]["text"]

    client.put(f"/api/assignments/{aid}/defense/slots/{slot['id']}/grade", json={"grades": {"code": 8}, "status": "graded"})
    outbox.clear()
    client.post(f"/api/assignments/{aid}/defense/publish")
    notify.flush()
    assert [m["to"] for m in _mails(outbox)] == ["jean@example.com"]  # ungraded students hear nothing


def test_exam_publication_mails_once_and_again_if_dates_change(client, outbox):
    promo = _promo(client)
    now = time.time()
    body = {"slug": "exam-c", "title": "C exam", "opens_at": now + 3600, "closes_at": now + 7200, "minutes": 60,
            "groups": [promo], "status": "draft"}
    eid = client.post("/api/exams", json=body).json()["id"]
    notify.flush()
    assert _mails(outbox) == []
    client.put(f"/api/exams/{eid}", json={**body, "status": "published"})
    client.put(f"/api/exams/{eid}", json={**body, "status": "published", "title": "C exam!"})  # same dates: no new mail
    notify.flush()
    assert len(_mails(outbox)) == 2
    client.put(f"/api/exams/{eid}", json={**body, "status": "published", "opens_at": now + 1800})
    notify.flush()
    assert len(_mails(outbox)) == 4


def test_failed_mail_is_retried(client, outbox, monkeypatch):
    calls = []

    def flaky(to, subject, text, html):
        calls.append(to)
        if len(calls) == 1:
            raise OSError("connection refused")
        outbox.append({"to": to, "subject": subject, "text": text})

    monkeypatch.setattr(mailer, "_send_now", flaky)
    with db.tx() as c:
        uid = db.row(c, "SELECT id FROM users WHERE username='owner'")["id"]
        notify.queue(c, uid, "test:1", "Hello", ["Test."])
    notify.flush()
    assert outbox == []
    with db.tx() as c:
        c.execute("UPDATE mail_outbox SET run_after=0")
    notify.flush()
    assert [m["subject"] for m in outbox] == ["Hello"]


def test_nothing_is_queued_without_smtp(client, monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    with db.tx() as c:
        notify.queue(c, 1, "k", "s", ["p"])
        assert c.execute("SELECT COUNT(*) FROM mail_outbox").fetchone()[0] == 0
