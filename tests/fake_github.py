"""In-memory stand-in for enki.github.GitHub, with the same methods and failure modes."""
from enki.github import GitHubError, Invite


class FakeGitHub:
    def __init__(self, org: str = "academia-ingenii"):
        self.org = org
        self.teams: dict[str, dict] = {}            # slug -> {"members": set, "repos": {repo: perm}}
        self.repos: dict[str, dict] = {}            # name -> {"template": str, "collab": {login: perm}, "invites": {login: perm}}
        self.unknown_users: set[str] = set()
        self.fail_next: list[GitHubError] = []
        self.calls: list[str] = []

    def _maybe_fail(self, what: str):
        self.calls.append(what)
        if self.fail_next:
            raise self.fail_next.pop(0)

    def status(self):
        return {"org": self.org, "name": "Org", "avatar": None, "plan": "free", "base_permission": "none", "installation_id": 1}

    def ensure_team(self, name, description):
        self._maybe_fail(f"team {name}")
        slug = name.lower()
        self.teams.setdefault(slug, {"members": set(), "repos": {}})
        return slug

    def set_team_member(self, team, login):
        self._maybe_fail(f"member {team} {login}")
        self.teams[team]["members"].add(login)

    def remove_team_member(self, team, login):
        self.teams[team]["members"].discard(login)

    def delete_team(self, team):
        self._maybe_fail(f"delete-team {team}")
        self.teams.pop(team.lower(), None)

    def delete_repo(self, name):
        self._maybe_fail(f"delete-repo {name}")
        self.repos.pop(name, None)

    def add_team_repo(self, team, repo, permission="maintain"):
        self._maybe_fail(f"team-repo {team} {repo}")
        assert repo in self.repos, f"repo {repo} must exist before being added to a team"
        self.teams[team]["repos"][repo] = permission

    def repo(self, name):
        return self.repos.get(name)

    def create_repo(self, name, description, template=""):
        self._maybe_fail(f"repo {name}")
        if template and template == "missing/template":
            raise GitHubError("GitHub 404: Not Found", 404)
        self.repos.setdefault(name, {"template": template, "collab": {}, "invites": {},
                                     "html_url": f"https://github.com/{self.org}/{name}"})
        return self.repos[name]

    def push_files(self, repo, files, message):
        self._maybe_fail(f"push {repo}")
        r = self.repos[repo]
        r["files"] = dict(files)
        r.setdefault("commits", []).append(message)
        return f"sha{len(r['commits'])}"

    def set_collaborator(self, repo, login, permission):
        self._maybe_fail(f"collab {repo} {login} {permission}")
        if login in self.unknown_users:
            raise GitHubError("GitHub 404: Not Found", 404)
        r = self.repos[repo]
        if login in r["collab"]:
            r["collab"][login] = permission
            return Invite(invited=False)
        r["invites"][login] = permission
        return Invite(invited=True)

    def accept(self, repo, login):
        r = self.repos[repo]
        r["collab"][login] = r["invites"].pop(login)

    def is_collaborator(self, repo, login):
        return login in self.repos[repo]["collab"]

    def permission(self, repo, login):
        r = self.repos[repo]
        return r["collab"].get(login) or r["invites"].get(login)
