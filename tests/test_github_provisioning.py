import time

import pytest
from conftest import activate, login
from fake_github import FakeGitHub

from enki import db, github, tasks
from enki.github import GitHubError

HOUR = 3600


@pytest.fixture()
def gh(client):
    fake = FakeGitHub()
    github.set_client(fake)
    yield fake
    github.set_client(None)


def _setup(client, students=("Jean Dupont:jdupont", "Éloïse Lefèvre:eloise-l", "Sans Github:")):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "Promo 2031", "kind": "students"}).json()["id"]
    ev = client.post("/api/groups", json={"slug": "evaluators", "name": "Evaluators", "kind": "staff",
                                          "permissions": ["defenses.grade"], "scope": [promo]}).json()["id"]
    client.post("/api/users", json={"first_name": "Eva", "last_name": "Luator", "kind": "staff", "email": "eva@example.com",
                                    "github_login": "eva-gh", "groups": [ev]})
    links = {}
    for s in students:
        name, gh_login = s.split(":")
        first, last = name.split(" ")
        r = client.post("/api/users", json={"first_name": first, "last_name": last, "kind": "student",
                                            "email": f"{first}@example.com", "github_login": gh_login, "groups": [promo]})
        links[r.json()["username"]] = r.json()["link"]
    return promo, links


def _assignment(client, promo, **kw):
    body = {"slug": "my-printf", "title": "my_printf", "due_at": time.time() + 48 * HOUR, "groups": [promo], **kw}
    r = client.post("/api/assignments", json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_publish_creates_team_and_one_repo_per_student(client, gh):
    promo, _ = _setup(client)
    aid = _assignment(client, promo)
    assert client.post(f"/api/assignments/{aid}/publish").status_code == 200
    tasks.run_pending()

    assert gh.teams["ai-enki-my-printf"]["members"] == {"eva-gh"}
    assert set(gh.repos) == {"AI-ENKI-my-printf-jean.dupont", "AI-ENKI-my-printf-eloise.lefevre"}
    assert set(gh.teams["ai-enki-my-printf"]["repos"]) == set(gh.repos)
    # Each student is invited to their own repository only, with write access.
    assert gh.repos["AI-ENKI-my-printf-jean.dupont"]["invites"] == {"jdupont": "push"}
    assert gh.repos["AI-ENKI-my-printf-eloise.lefevre"]["invites"] == {"eloise-l": "push"}

    states = {r["username"]: r["state"] for r in client.get(f"/api/assignments/{aid}").json()["repos"]}
    assert states == {"jean.dupont": "invited", "eloise.lefevre": "invited", "sans.github": "no-github"}


def test_draft_creates_nothing(client, gh):
    promo, _ = _setup(client)
    _assignment(client, promo)
    tasks.reconcile_all()
    tasks.run_pending()
    assert gh.repos == {} and gh.teams == {}


def test_future_start_waits(client, gh):
    promo, _ = _setup(client)
    start = time.time() + 2 * HOUR
    aid = _assignment(client, promo, starts_at=start)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    assert gh.repos == {} and "ai-enki-my-printf" in gh.teams
    tasks.reconcile_all(now=start + 1)
    tasks.run_pending()
    assert len(gh.repos) == 2


def test_deadline_locks_to_read_only(client, gh):
    promo, _ = _setup(client)
    due = time.time() + HOUR
    aid = _assignment(client, promo, due_at=due)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    gh.accept("AI-ENKI-my-printf-jean.dupont", "jdupont")
    tasks.reconcile_all(now=due + 1)
    tasks.run_pending()
    assert gh.permission("AI-ENKI-my-printf-jean.dupont", "jdupont") == "pull"
    assert gh.permission("AI-ENKI-my-printf-eloise.lefevre", "eloise-l") == "pull"  # pending invitation downgraded too
    a = client.get(f"/api/assignments/{aid}").json()
    assert a["locked_at"] is not None
    assert {r["state"] for r in a["repos"] if r["username"] != "sans.github"} == {"locked"}


def test_moving_deadline_unlocks(client, gh):
    promo, _ = _setup(client)
    due = time.time() - 10
    aid = _assignment(client, promo, due_at=time.time() + HOUR)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    with db.tx() as c:
        c.execute("UPDATE assignments SET due_at=? WHERE id=?", due, aid)
    tasks.reconcile_all()
    tasks.run_pending()
    assert gh.permission("AI-ENKI-my-printf-jean.dupont", "jdupont") == "pull"
    assert client.patch(f"/api/assignments/{aid}", json={"due_at": time.time() + 24 * HOUR}).status_code == 200
    tasks.run_pending()
    assert gh.permission("AI-ENKI-my-printf-jean.dupont", "jdupont") == "push"


def test_student_without_github_gets_repo_once_linked(client, gh):
    promo, _ = _setup(client)
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    uid = next(u["id"] for u in client.get("/api/users").json() if u["username"] == "sans.github")
    client.patch(f"/api/users/{uid}", json={"github_login": "sans-gh"})
    tasks.reconcile_all()
    tasks.run_pending()
    assert gh.repos["AI-ENKI-my-printf-sans.github"]["invites"] == {"sans-gh": "push"}


def test_late_joiner_gets_a_repo(client, gh):
    promo, _ = _setup(client, students=("Jean Dupont:jdupont",))
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    client.post("/api/users", json={"first_name": "Marie", "last_name": "Curie", "kind": "student",
                                    "email": "marie@example.com", "github_login": "mcurie", "groups": [promo]})
    tasks.reconcile_all()
    tasks.run_pending()
    assert "AI-ENKI-my-printf-marie.curie" in gh.repos


def test_transient_error_is_retried(client, gh):
    promo, _ = _setup(client, students=("Jean Dupont:jdupont",))
    aid = _assignment(client, promo)
    gh.fail_next = [GitHubError("GitHub 502: bad gateway", 502)]
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    assert gh.teams == {}  # the team call failed, the repo task waits for it
    with db.tx() as c:  # skip the backoff
        c.execute("UPDATE gh_tasks SET run_after=0 WHERE status='queued'")
    tasks.run_pending()
    with db.tx() as c:
        c.execute("UPDATE gh_tasks SET run_after=0 WHERE status='queued'")
    tasks.run_pending()
    assert "AI-ENKI-my-printf-jean.dupont" in gh.repos


def test_unknown_github_user_is_a_visible_error(client, gh):
    promo, _ = _setup(client, students=("Jean Dupont:jdupont",))
    gh.unknown_users.add("jdupont")
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    repo = client.get(f"/api/assignments/{aid}").json()["repos"][0]
    assert repo["state"] == "error" and "@jdupont" in repo["error"]
    gh.unknown_users.clear()
    client.post(f"/api/assignments/{aid}/repos/{repo['id']}/retry")
    tasks.run_pending()
    assert client.get(f"/api/assignments/{aid}").json()["repos"][0]["state"] == "invited"


def test_student_sees_only_own_started_assignments(client, gh):
    promo, links = _setup(client)
    aid = _assignment(client, promo, summary="Recode printf")
    future = _assignment(client, promo, slug="future", title="Future", starts_at=time.time() + HOUR, due_at=time.time() + 2 * HOUR)
    _assignment(client, promo, slug="draft", title="Draft")
    client.post(f"/api/assignments/{aid}/publish")
    client.post(f"/api/assignments/{future}/publish")
    tasks.run_pending()
    client.post("/api/auth/logout")
    activate(client, links["jean.dupont"])
    mine = client.get("/api/me/assignments").json()["assignments"]
    assert [a["slug"] for a in mine] == ["my-printf"]
    assert mine[0]["repo"]["name"] == "AI-ENKI-my-printf-jean.dupont"
    assert mine[0]["repo"]["invitation_url"].endswith("/AI-ENKI-my-printf-jean.dupont/invitations")
    assert client.get("/api/assignments").status_code == 403  # staff API closed to students


def test_slug_cannot_change_after_publish(client, gh):
    promo, _ = _setup(client)
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    assert client.patch(f"/api/assignments/{aid}", json={"slug": "other"}).status_code == 400


def test_delete_can_keep_github(client, gh):
    promo, _ = _setup(client)
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    assert client.delete(f"/api/assignments/{aid}?keep_github=true").json()["github_deleted"] == 0
    tasks.run_pending()
    assert client.get(f"/api/assignments/{aid}").status_code == 404
    assert len(gh.repos) == 2 and "ai-enki-my-printf" in gh.teams


def test_delete_removes_repos_and_team_by_default(client, gh):
    promo, _ = _setup(client)
    aid = _assignment(client, promo)
    client.post(f"/api/assignments/{aid}/publish")
    tasks.run_pending()
    assert len(gh.repos) == 2
    assert client.delete(f"/api/assignments/{aid}").json()["github_deleted"] == 3  # rows, created or not
    tasks.run_pending()
    assert gh.repos == {} and gh.teams == {}
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM repos").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM gh_tasks WHERE status != 'done'").fetchone()[0] == 0
    # The same slug can be used again.
    aid2 = _assignment(client, promo)
    client.post(f"/api/assignments/{aid2}/publish")
    tasks.run_pending()
    assert len(gh.repos) == 2


def test_evaluator_out_of_scope_does_not_see_assignment(client, gh):
    promo, _ = _setup(client)
    other = client.post("/api/groups", json={"slug": "students-2032", "name": "2032", "kind": "students"}).json()["id"]
    aid = _assignment(client, other, slug="other-promo")
    eva = next(u for u in client.get("/api/users").json() if u["username"] == "eva.luator")
    link = client.post(f"/api/users/{eva['id']}/invite").json()["link"]
    client.post("/api/auth/logout")
    activate(client, link)
    assert client.get(f"/api/assignments/{aid}").status_code == 404
    assert client.get("/api/assignments").json()["assignments"] == []
