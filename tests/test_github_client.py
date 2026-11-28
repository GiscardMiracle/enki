"""The real GitHub client against a mocked HTTP API, and the GitHub sign-in flow."""
import json

import httpx
import jwt
import pytest
from conftest import login
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from enki import github


@pytest.fixture()
def app_key(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    path = tmp_path / "app.pem"
    path.write_bytes(pem)
    return path, key.public_key()


def _client(app_key, handler):
    path, _ = app_key
    gh = github.GitHub("academia-ingenii", "12345", str(path))
    gh.http = httpx.Client(base_url=github.API, transport=httpx.MockTransport(handler))
    return gh


def test_installation_token_is_signed_and_cached(app_key):
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, req.headers.get("authorization", "")))
        if req.url.path == "/orgs/academia-ingenii/installation":
            claims = jwt.decode(req.headers["authorization"].split()[1], app_key[1], algorithms=["RS256"])
            assert claims["iss"] == "12345"
            return httpx.Response(200, json={"id": 77})
        if req.url.path == "/app/installations/77/access_tokens":
            return httpx.Response(201, json={"token": "ghs_x", "expires_at": "2099-01-01T00:00:00Z"})
        if req.url.path == "/repos/academia-ingenii/r1":
            return httpx.Response(200, json={"name": "r1"})
        return httpx.Response(404, json={"message": "Not Found"})

    gh = _client(app_key, handler)
    assert gh.repo("r1") == {"name": "r1"}
    assert gh.repo("r1") == {"name": "r1"}
    assert [p for _, p, _ in seen].count("/app/installations/77/access_tokens") == 1
    assert seen[-1][2] == "token ghs_x"


def test_not_installed_is_explicit(app_key):
    gh = _client(app_key, lambda req: httpx.Response(404, json={"message": "Not Found"}))
    with pytest.raises(github.GitHubError, match="not installed"):
        gh.repo("x")


def _authed(routes):
    def handler(req: httpx.Request):
        if req.url.path.endswith("/installation"):
            return httpx.Response(200, json={"id": 1})
        if req.url.path.endswith("/access_tokens"):
            return httpx.Response(201, json={"token": "t"})
        key = (req.method, req.url.path)
        if key in routes:
            status, body = routes[key](req)
            return httpx.Response(status, json=body) if body is not None else httpx.Response(status)
        return httpx.Response(404, json={"message": "Not Found"})
    return handler


def test_set_collaborator_updates_a_pending_invitation(app_key):
    patched = {}
    routes = {
        ("PUT", "/repos/academia-ingenii/r/collaborators/stud"): lambda r: (204, None),
        ("GET", "/repos/academia-ingenii/r/invitations"): lambda r: (200, [{"id": 9, "invitee": {"login": "Stud"}}]),
        ("PATCH", "/repos/academia-ingenii/r/invitations/9"): lambda r: (patched.update(json.loads(r.content)) or 200, {}),
    }
    gh = _client(app_key, _authed(routes))
    assert gh.set_collaborator("r", "stud", "pull").invited is True
    assert patched == {"permissions": "read"}


def test_new_invitation(app_key):
    routes = {("PUT", "/repos/academia-ingenii/r/collaborators/stud"): lambda r: (201, {"id": 1})}
    assert _client(app_key, _authed(routes)).set_collaborator("r", "stud", "push").invited is True


def test_server_errors_are_retried(app_key, monkeypatch):
    monkeypatch.setattr(github.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def flaky(req):
        calls["n"] += 1
        return (502, {"message": "bad"}) if calls["n"] < 3 else (200, {"name": "r"})

    gh = _client(app_key, _authed({("GET", "/repos/academia-ingenii/r"): flaky}))
    assert gh.repo("r") == {"name": "r"}
    assert calls["n"] == 3


# ---------- sign in with GitHub ----------

@pytest.fixture()
def oauth(monkeypatch):
    monkeypatch.setattr(github.config, "GITHUB_CLIENT_ID", "cid")
    monkeypatch.setattr(github.config, "GITHUB_CLIENT_SECRET", "secret")
    identity = {"id": 4242, "login": "JDupont"}
    monkeypatch.setattr(github, "oauth_user", lambda code: dict(identity))
    return identity


def _github_login(client):
    r = client.get("/api/auth/github/start", follow_redirects=False)
    assert r.status_code == 302 and "client_id=cid" in r.headers["location"]
    state = httpx.URL(r.headers["location"]).params["state"]
    return client.get(f"/api/auth/github/callback?code=abc&state={state}", follow_redirects=False)


def test_github_sign_in_matches_the_linked_username(client, oauth):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student",
                                    "email": "j@example.com", "github_login": "jdupont", "groups": [promo]})
    client.post("/api/auth/logout")
    r = _github_login(client)
    assert r.headers["location"] == "/"
    me = client.get("/api/auth/me").json()
    assert me["user"]["username"] == "jean.dupont" and me["role"] == "student"
    # Renamed on GitHub: the numeric id still matches.
    client.post("/api/auth/logout")
    oauth["login"] = "jean-new"
    assert _github_login(client).headers["location"] == "/"
    assert client.get("/api/auth/me").json()["user"]["github_login"] == "jean-new"


def test_github_sign_in_unknown_user(client, oauth):
    r = _github_login(client)
    assert r.headers["location"].startswith("/?error=")
    assert client.get("/api/auth/me").status_code == 401


def test_github_sign_in_rejects_forged_state(client, oauth):
    client.get("/api/auth/github/start", follow_redirects=False)
    r = client.get("/api/auth/github/callback?code=abc&state=forged", follow_redirects=False)
    assert "expired" in httpx.URL(r.headers["location"]).params["error"]
