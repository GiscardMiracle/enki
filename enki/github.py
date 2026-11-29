"""GitHub App client.

ENKI acts on the organization as a GitHub App installation: a JWT signed with the app's private key is
exchanged for an installation token (valid 1 hour, cached), used for every organization call.
The same app also signs users in (OAuth "user authorization"), which proves their GitHub identity.

Everything here is synchronous (httpx.Client): callers run it in a thread.
"""
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx
import jwt

from . import config

log = logging.getLogger("enki.github")
API = "https://api.github.com"
ATTEMPTS = 4


class GitHubError(Exception):
    """Message is safe to show to staff."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def configured() -> bool:
    return bool(config.GITHUB_ORG and config.GITHUB_APP_ID and config.GITHUB_APP_KEY_FILE)


def oauth_configured() -> bool:
    return bool(config.GITHUB_CLIENT_ID and config.GITHUB_CLIENT_SECRET)


@dataclass
class Invite:
    """Result of giving a user access to a repository."""
    invited: bool          # True: an invitation is pending; False: already a collaborator


class GitHub:
    """Organization operations used by ENKI. Tests replace it with a fake that has the same methods."""

    def __init__(self, org: str, app_id: str, key_file: str):
        self.org = org
        self.app_id = app_id
        self.key_file = key_file
        self._token: tuple[str, float] | None = None
        self._installation: int | None = None
        self._lock = threading.Lock()
        self.http = httpx.Client(base_url=API, timeout=30, headers={
            "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "enki-platform",
        })

    # ---------- authentication ----------

    def _jwt(self) -> str:
        try:
            key = Path(self.key_file).read_text()
        except OSError as e:
            raise GitHubError(f"cannot read the GitHub App private key ({e.strerror})") from None
        now = int(time.time())
        return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": self.app_id}, key, algorithm="RS256")

    def _installation_token(self) -> str:
        with self._lock:
            if self._token and self._token[1] - time.time() > 300:
                return self._token[0]
            headers = {"Authorization": f"Bearer {self._jwt()}"}
            if self._installation is None:
                r = self.http.get(f"/orgs/{self.org}/installation", headers=headers)
                if r.status_code == 404:
                    raise GitHubError(f"the GitHub App is not installed on {self.org}", 404)
                self._check(r)
                self._installation = r.json()["id"]
            r = self.http.post(f"/app/installations/{self._installation}/access_tokens", headers=headers)
            self._check(r)
            data = r.json()
            expires = time.time() + 3300  # tokens last 1 h; refresh well before
            self._token = (data["token"], expires)
            return data["token"]

    # ---------- transport ----------

    @staticmethod
    def _check(r: httpx.Response) -> None:
        if r.status_code < 400:
            return
        try:
            body = r.json()
            msg = body.get("message", "")
            errors = body.get("errors")
            if errors:
                msg += ": " + "; ".join(str(e.get("message") or e.get("code") or e) for e in errors if e)
        except ValueError:
            msg = r.text[:200]
        raise GitHubError(f"GitHub {r.status_code}: {msg}", r.status_code)

    def request(self, method: str, path: str, **kw) -> httpx.Response:
        """Installation-authenticated call with retries on network errors, 5xx and rate limits."""
        delay = 2.0
        for attempt in range(1, ATTEMPTS + 1):
            try:
                r = self.http.request(method, path, headers={"Authorization": f"token {self._installation_token()}"}, **kw)
            except httpx.TransportError as e:
                if attempt == ATTEMPTS:
                    raise GitHubError(f"network error talking to GitHub: {e}") from None
                time.sleep(delay)
                delay *= 2
                continue
            limited = r.status_code in (403, 429) and (
                r.headers.get("retry-after") or r.headers.get("x-ratelimit-remaining") == "0"
            )
            if (r.status_code >= 500 or limited) and attempt < ATTEMPTS:
                wait = float(r.headers.get("retry-after") or delay)
                time.sleep(min(wait, 60))
                delay *= 2
                continue
            if r.status_code == 401:
                self._token = None
            return r
        raise AssertionError("unreachable")

    def _ok(self, method: str, path: str, **kw) -> httpx.Response:
        r = self.request(method, path, **kw)
        self._check(r)
        return r

    # ---------- checks ----------

    def status(self) -> dict:
        """Used by the Integrations page: is everything reachable?"""
        self._installation_token()
        r = self._ok("GET", f"/orgs/{self.org}")
        org = r.json()
        return {"org": org["login"], "name": org.get("name") or org["login"], "avatar": org.get("avatar_url"),
                "plan": (org.get("plan") or {}).get("name"),
                # Both need the optional "Organization administration: read" permission; None = cannot tell.
                "base_permission": org.get("default_repository_permission"),
                "members_can_create_repositories": org.get("members_can_create_repositories"),
                "installation_id": self._installation}

    def user_exists(self, login: str) -> bool:
        r = self.request("GET", f"/users/{quote(login)}")
        if r.status_code == 404:
            return False
        self._check(r)
        return True

    # ---------- teams ----------

    def ensure_team(self, slug_name: str, description: str) -> str:
        """Creates the secret team if missing. Returns its slug."""
        r = self.request("GET", f"/orgs/{self.org}/teams/{quote(slug_name.lower())}")
        if r.status_code == 200:
            return r.json()["slug"]
        if r.status_code != 404:
            self._check(r)
        r = self.request("POST", f"/orgs/{self.org}/teams",
                         json={"name": slug_name, "description": description, "privacy": "secret"})
        if r.status_code == 422 and "already" in r.text.lower():
            return slug_name.lower()
        self._check(r)
        return r.json()["slug"]

    def set_team_member(self, team: str, login: str) -> None:
        """Adds (or invites into the org, then adds) a staff member to the team."""
        self._ok("PUT", f"/orgs/{self.org}/teams/{team}/memberships/{quote(login)}", json={"role": "member"})

    def remove_team_member(self, team: str, login: str) -> None:
        r = self.request("DELETE", f"/orgs/{self.org}/teams/{team}/memberships/{quote(login)}")
        if r.status_code != 404:
            self._check(r)

    def delete_team(self, team: str) -> None:
        r = self.request("DELETE", f"/orgs/{self.org}/teams/{quote(team.lower())}")
        if r.status_code != 404:
            self._check(r)

    def add_team_repo(self, team: str, repo: str, permission: str = "maintain") -> None:
        self._ok("PUT", f"/orgs/{self.org}/teams/{team}/repos/{self.org}/{repo}", json={"permission": permission})

    # ---------- repositories ----------

    def repo(self, name: str) -> dict | None:
        r = self.request("GET", f"/repos/{self.org}/{name}")
        if r.status_code == 404:
            return None
        self._check(r)
        return r.json()

    def create_repo(self, name: str, description: str, template: str = "") -> dict:
        """Private repository in the org, empty (with a README) or generated from `owner/template`."""
        existing = self.repo(name)
        if existing:
            return existing
        if template:
            r = self.request("POST", f"/repos/{template}/generate",
                             json={"owner": self.org, "name": name, "description": description, "private": True})
        else:
            r = self.request("POST", f"/orgs/{self.org}/repos", json={
                "name": name, "description": description, "private": True, "auto_init": True,
                "has_wiki": False, "has_projects": False,
            })
        if r.status_code == 422 and "already exists" in r.text:
            existing = self.repo(name)
            if existing:
                return existing
        self._check(r)
        return r.json()

    def delete_repo(self, name: str) -> None:
        """Needs the Administration (write) repository permission; already gone counts as done."""
        r = self.request("DELETE", f"/repos/{self.org}/{name}")
        if r.status_code != 404:
            self._check(r)

    def push_files(self, repo: str, files: dict[str, str], message: str) -> str:
        """Replaces the content of the default branch with `files` in one commit. Returns the commit sha."""
        info = self.repo(repo)
        if info is None:
            raise GitHubError(f"GitHub 404: repository {repo} not found", 404)
        branch = info.get("default_branch") or "main"
        base = f"/repos/{self.org}/{repo}/git"
        r = self.request("GET", f"{base}/ref/heads/{quote(branch)}")
        if r.status_code in (404, 409):  # just created: the first commit is not visible yet
            raise GitHubError(f"GitHub {r.status_code}: branch {branch} not ready yet", 503)
        self._check(r)
        parent = r.json()["object"]["sha"]
        tree = self._ok("POST", f"{base}/trees", json={"tree": [
            {"path": path, "mode": "100644", "type": "blob", "content": content} for path, content in sorted(files.items())
        ]}).json()["sha"]
        commit = self._ok("POST", f"{base}/commits", json={"message": message, "tree": tree, "parents": [parent]}).json()["sha"]
        self._ok("PATCH", f"{base}/refs/heads/{quote(branch)}", json={"sha": commit, "force": True})
        return commit

    def set_collaborator(self, repo: str, login: str, permission: str) -> Invite:
        """Gives `permission` (push / pull) to the user; updates a pending invitation if there is one."""
        r = self._ok("PUT", f"/repos/{self.org}/{repo}/collaborators/{quote(login)}", json={"permission": permission})
        if r.status_code == 201:
            return Invite(invited=True)
        # 204: already a collaborator, permission updated. A pending invitation keeps its old permission:
        for inv in self.invitations(repo):
            if inv["invitee"].lower() == login.lower():
                self._ok("PATCH", f"/repos/{self.org}/{repo}/invitations/{inv['id']}",
                         json={"permissions": "read" if permission == "pull" else "write"})
                return Invite(invited=True)
        return Invite(invited=False)

    def invitations(self, repo: str) -> list[dict]:
        r = self._ok("GET", f"/repos/{self.org}/{repo}/invitations", params={"per_page": 100})
        return [{"id": i["id"], "invitee": (i.get("invitee") or {}).get("login", "")} for i in r.json()]

    def is_collaborator(self, repo: str, login: str) -> bool:
        r = self.request("GET", f"/repos/{self.org}/{repo}/collaborators/{quote(login)}")
        if r.status_code == 404:
            return False
        self._check(r)
        return r.status_code == 204

    def remove_collaborator(self, repo: str, login: str) -> None:
        r = self.request("DELETE", f"/repos/{self.org}/{repo}/collaborators/{quote(login)}")
        if r.status_code != 404:
            self._check(r)
        for inv in self.invitations(repo):
            if inv["invitee"].lower() == login.lower():
                self._ok("DELETE", f"/repos/{self.org}/{repo}/invitations/{inv['id']}")


# ---------- user sign-in (OAuth through the GitHub App) ----------

def oauth_url(state: str) -> str:
    q = httpx.QueryParams({"client_id": config.GITHUB_CLIENT_ID, "state": state,
                           "redirect_uri": f"{config.BASE_URL}/api/auth/github/callback", "allow_signup": "false"})
    return f"https://github.com/login/oauth/authorize?{q}"


def oauth_user(code: str) -> dict:
    """Exchanges the OAuth code and returns {id, login} of the GitHub user."""
    with httpx.Client(timeout=20, headers={"Accept": "application/json", "User-Agent": "enki-platform"}) as h:
        r = h.post("https://github.com/login/oauth/access_token", data={
            "client_id": config.GITHUB_CLIENT_ID, "client_secret": config.GITHUB_CLIENT_SECRET, "code": code,
            "redirect_uri": f"{config.BASE_URL}/api/auth/github/callback",
        })
        token = r.json().get("access_token") if r.status_code == 200 else None
        if not token:
            raise GitHubError("GitHub refused the sign-in (expired or reused code).")
        u = h.get(f"{API}/user", headers={"Authorization": f"Bearer {token}"})
        GitHub._check(u)
        data = u.json()
        return {"id": data["id"], "login": data["login"]}


# ---------- the shared instance ----------

_client: GitHub | None = None


def client() -> GitHub:
    global _client
    if _client is not None:
        return _client
    if not configured():
        raise GitHubError("GitHub is not configured on this server (ENKI_GITHUB_* settings).")
    if _client is None:
        _client = GitHub(config.GITHUB_ORG, config.GITHUB_APP_ID, config.GITHUB_APP_KEY_FILE)
    return _client


def set_client(c) -> None:
    """Tests inject a fake."""
    global _client
    _client = c
