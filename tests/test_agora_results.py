import hashlib
import hmac
import json
import time

import pytest
from conftest import activate, login

from enki import config, db
from enki.api import results

SECRET = "s3cret"


@pytest.fixture()
def setup(client, monkeypatch):
    monkeypatch.setattr(config, "AGORA_SECRET", SECRET)
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    u = client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student",
                                        "email": "j@example.com", "github_login": "jd", "groups": [promo]}).json()
    aid = client.post("/api/assignments", json={"slug": "my-printf", "title": "my_printf", "due_at": time.time() + 3600,
                                                "groups": [promo]}).json()["id"]
    with db.tx() as c:
        c.execute("UPDATE assignments SET status='published' WHERE id=?", aid)
        c.execute("INSERT INTO repos (assignment_id, user_id, name, state, created_at, updated_at) VALUES (?, ?, ?, 'active', 0, 0)",
                  aid, u["id"], "AI-ENKI-my-printf-jean.dupont")
    return u


def _post(client, payload, secret=SECRET, ts=None):
    body = json.dumps(payload).encode()
    ts = str(int(ts or time.time()))
    sig = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    return client.post("/api/integrations/agora/results", content=body,
                       headers={"X-Enki-Timestamp": ts, "X-Enki-Signature": sig, "Content-Type": "application/json"})


PAYLOAD = {"build_id": 7, "job": "my_printf", "repo": "git@github.com:academia-ingenii/AI-ENKI-my-printf-jean.dupont.git",
           "status": "failed", "score": "83/119", "failed_tests": [["flags", "%-5d"], ["n", "%n"]],
           "style": {"major": 1, "minor": 2, "info": 0}, "commit": "abc123", "finished_at": 1, "log": "\x1b[31mKO\x1b[0m line"}


def test_signed_result_reaches_only_its_student(client, setup):
    assert _post(client, PAYLOAD).status_code == 201
    assert _post(client, PAYLOAD).status_code == 201  # same build again: stored once
    client.post("/api/auth/logout")
    activate(client, setup["link"])
    rows = client.get("/api/me/assignments/my-printf/results").json()
    assert len(rows) == 1 and rows[0]["score"] == "83/119" and rows[0]["failed"][0] == ["flags", "%-5d"]
    assert client.get(f"/api/me/results/{rows[0]['id']}/log").json()["log"] == "KO line"  # ANSI stripped


def test_bad_signature_or_replay(client, setup):
    assert _post(client, PAYLOAD, secret="wrong").status_code == 401
    assert _post(client, PAYLOAD, ts=time.time() - 3600).status_code == 401


def test_unknown_repo(client, setup):
    assert _post(client, {**PAYLOAD, "repo": "AI-ENKI-other-x"}).status_code == 404


@pytest.mark.parametrize("ref", ["AI-ENKI-a-b.c", "academia-ingenii/AI-ENKI-a-b.c", "https://github.com/o/AI-ENKI-a-b.c/",
                                 "git@github.com:o/AI-ENKI-a-b.c.git"])
def test_repo_name(ref):
    assert results.repo_name(ref) == "AI-ENKI-a-b.c"


def test_latest_run_per_assignment(client, setup):
    _post(client, PAYLOAD)
    _post(client, {**PAYLOAD, "build_id": 8, "score": "119/119", "status": "success", "finished_at": 5})
    client.post("/api/auth/logout")
    activate(client, setup["link"])
    rows = client.get("/api/me/results").json()
    assert len(rows) == 1
    assert rows[0]["kind"] == "assignment" and rows[0]["ref"] == "my-printf" and rows[0]["title"] == "my_printf"
    assert rows[0]["score"] == "119/119" and rows[0]["runs"] == 2 and rows[0]["style"] == {"major": 1, "minor": 2, "info": 0}
