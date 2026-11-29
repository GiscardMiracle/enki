"""Exam submissions pushed to GitHub, tested by Agora, results back to the student."""
import time

import pytest
from conftest import activate, login
from fake_github import FakeGitHub
from test_agora_results import SECRET, _post

from enki import config, db, github, tasks

REPO = "AI-ENKI-exam-c-jean.dupont"


@pytest.fixture()
def gh(client):
    fake = FakeGitHub()
    github.set_client(fake)
    yield fake
    github.set_client(None)


def _exam(client, minutes=60):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    ev = client.post("/api/groups", json={"slug": "proctors", "name": "Proctors", "kind": "staff",
                                          "permissions": ["exams.proctor"]}).json()["id"]
    client.post("/api/users", json={"first_name": "Eva", "last_name": "Luator", "kind": "staff", "email": "eva@example.com",
                                    "github_login": "eva-gh", "groups": [ev]})
    u = client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student",
                                        "email": "j@example.com", "groups": [promo]}).json()
    now = time.time()
    r = client.post("/api/exams", json={"slug": "exam-c", "title": "C exam", "files": {"main.c": "int main(void) {}\n"},
                                        "opens_at": now - 60, "closes_at": now + 7200, "minutes": minutes,
                                        "groups": [promo], "status": "published"})
    assert r.status_code == 200, r.text
    client.post("/api/auth/logout")
    activate(client, u["link"])
    return r.json()["id"]


def _as_owner(client):
    client.post("/api/auth/logout")
    login(client)


def test_submission_is_pushed_to_its_own_repository(client, gh):
    eid = _exam(client)
    client.post(f"/api/me/exams/{eid}/start")
    assert client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": "final", "lib/str.c": "x"}}).status_code == 200
    tasks.run_pending()
    assert gh.teams["ai-enki-exam-c"]["members"] == {"eva-gh"}
    assert REPO in gh.teams["ai-enki-exam-c"]["repos"]
    repo = gh.repos[REPO]
    assert repo["files"]["main.c"] == "final" and repo["files"]["lib/str.c"] == "x" and "README.md" in repo["files"]
    assert repo["invites"] == {} and repo["collab"] == {}  # the student gets no access to the exam repository
    _as_owner(client)
    s = client.get(f"/api/exams/{eid}/sessions").json()["sessions"][0]
    assert s["repo_state"] == "pushed" and s["repo_name"] == REPO and s["repo_url"].endswith(REPO)


def test_server_closes_a_session_whose_time_is_over(client, gh):
    eid = _exam(client)
    client.post(f"/api/me/exams/{eid}/start")
    client.put(f"/api/me/exams/{eid}/files", json={"files": {"main.c": "last save"}})
    with db.tx() as c:
        c.execute("UPDATE exam_sessions SET ends_at=?", time.time() - tasks.EXAM_GRACE - 5)
    tasks.reconcile_all()
    tasks.run_pending()
    assert gh.repos[REPO]["files"]["main.c"] == "last save"
    assert client.get(f"/api/me/exams/{eid}").json()["session"]["submitted_at"]


def test_push_error_is_visible_and_can_be_retried(client, gh):
    eid = _exam(client)
    client.post(f"/api/me/exams/{eid}/start")
    gh.fail_next = [github.GitHubError("GitHub 422: nope", 422)]  # the team creation fails for good
    client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": "v1"}})
    tasks.run_pending()
    with db.tx() as c:  # the push waits for the team: skip its backoff, let it fail for good
        c.execute("UPDATE gh_tasks SET run_after=0, attempts=? WHERE status='queued'", tasks.MAX_ATTEMPTS)
    tasks.run_pending()
    _as_owner(client)
    s = client.get(f"/api/exams/{eid}/sessions").json()["sessions"][0]
    assert s["repo_state"] == "error" and s["repo_error"]
    assert client.post(f"/api/exams/{eid}/sessions/{s['id']}/push").status_code == 200
    tasks.run_pending()
    assert gh.repos[REPO]["files"]["main.c"] == "v1"


def test_agora_result_on_exam_repository_reaches_the_student(client, gh, monkeypatch):
    monkeypatch.setattr(config, "AGORA_SECRET", SECRET)
    eid = _exam(client)
    client.post(f"/api/me/exams/{eid}/start")
    client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": "final"}})
    tasks.run_pending()
    payload = {"build_id": 9, "job": "exam-c", "repo": f"academia-ingenii/{REPO}", "status": "success", "score": "10/10",
               "finished_at": 1, "log": "all good"}
    assert _post(client, payload).status_code == 201
    mine = client.get(f"/api/me/exams/{eid}/results").json()
    assert [r["score"] for r in mine] == ["10/10"]
    assert client.get(f"/api/me/results/{mine[0]['id']}/log").json()["log"] == "all good"
    _as_owner(client)
    assert client.get(f"/api/exams/{eid}/sessions").json()["sessions"][0]["score"] == "10/10"


def test_delete_exam_removes_github_by_default(client, gh):
    eid = _exam(client)
    client.post(f"/api/me/exams/{eid}/start")
    client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": "final"}})
    tasks.run_pending()
    _as_owner(client)
    assert client.delete(f"/api/exams/{eid}").json()["github_deleted"] == 1
    tasks.run_pending()
    assert gh.repos == {} and gh.teams == {}
    assert client.get(f"/api/exams/{eid}").status_code == 404


def test_exam_and_assignment_slugs_cannot_collide(client, gh):
    _exam(client)
    _as_owner(client)
    promo = client.get("/api/groups").json()["groups"][0]["id"]
    r = client.post("/api/assignments", json={"slug": "exam-c", "title": "x", "due_at": time.time() + 3600, "groups": [promo]})
    assert r.status_code == 400 and "exam" in r.json()["detail"]
