#!/usr/bin/env python3
"""Create and update ENKI assignments and exams, and their Agora jobs, from a folder (standard library only).

    python3 tools/enki_cli.py login [enki|agora]    open a session (asks for the password), kept for later commands
    python3 tools/enki_cli.py push                  create or update every assignments/*/enki.toml
    python3 tools/enki_cli.py push DIR [DIR...]     create or update what DIR/enki.toml describes
    python3 tools/enki_cli.py push --dry-run        show what would be done, change nothing
    python3 tools/enki_cli.py push --sync           also sync the Agora jobs' repositories from GitHub (slow)
    python3 tools/enki_cli.py groups                list the ENKI groups (slugs to use in enki.toml)
    python3 tools/enki_cli.py logout [enki|agora]

The servers are ENKI_URL and AGORA_URL, else the ones of the last login. Sessions are kept in
~/.cache/enki-cli/<host>.cookie.

DIR/enki.toml:

    kind = "assignment"            # or "exam"
    slug = "cbases-2"
    title = "CBASES-2"
    summary = "Strings"            # assignments only
    subject = "subject.md"         # the instructions, a Markdown file of DIR
    groups = ["students-private"]  # student groups, by slug or name

    # exams only
    minutes = 60
    compiler = true
    starter = ["histogram.c"]      # starter files, from DIR

    [agora]                        # optional: the Agora job that tests the repositories
    name = "CBASES-2"              # default: the title; the job is found by this name
    folder = "Tek1"                # default: the root (an existing job keeps its folder)
    files = ["tests.sh", "main.c"] # uploaded from DIR
    timeout = 120
    style_check = true
    full_output = true             # students may read the full output on ENKI
    # command = "bash /tests/tests.sh", image, memory_mb: Agora's defaults unless given

ENKI, content only: a new assignment or exam is created as a draft with placeholder dates (a deadline in 14 days,
an exam in 7 days), and an existing one keeps its dates, groups and status. Set those in ENKI.

Agora: the job is created or updated and its files uploaded. With --sync, its repositories are also synced from
GitHub with the pattern <prefix>-<slug>-* in the ENKI organization (this can take minutes); they exist once the
assignment is published. Schedules are set in Agora.
"""
import argparse
import getpass
import http.cookiejar
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path.home() / ".cache" / "enki-cli"
ASSIGNMENTS = Path(__file__).resolve().parent.parent / "assignments"
DAY = 86400
SERVICES = {"enki": ("ENKI_URL", "http://localhost:8090"), "agora": ("AGORA_URL", "http://localhost:8000")}


def server_url(service: str) -> str:
    env, default = SERVICES[service]
    last = CACHE / ("url" if service == "enki" else f"{service}-url")
    url = os.environ.get(env) or (last.read_text().strip() if last.exists() else "") or default
    return url.rstrip("/")


class ApiError(Exception):
    pass


class Client:
    def __init__(self, service: str, url: str | None = None):
        self.service = service
        self.url = url or server_url(service)
        host = urllib.parse.urlsplit(self.url).netloc.replace(":", "_")
        self.cookie_file = CACHE / f"{host}.cookie"
        self.jar = http.cookiejar.MozillaCookieJar(str(self.cookie_file))
        if self.cookie_file.exists():
            self.jar.load(ignore_discard=True, ignore_expires=True)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method: str, path: str, body: dict | None = None, timeout: int = 60):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener.open(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read()).get("detail", "")
                if isinstance(detail, list):  # validation errors
                    detail = "; ".join(f"{'.'.join(map(str, d['loc'][1:]))}: {d['msg']}" for d in detail)
            except ValueError:
                detail = ""
            if e.code == 401:
                raise ApiError(f"Not signed in to {self.url}: run `python3 tools/enki_cli.py login {self.service}` "
                               "first.") from None
            raise HTTPFailure(e.code, f"{method} {path}: {e.code} {detail}".rstrip()) from None
        except urllib.error.URLError as e:
            raise ApiError(f"Cannot reach {self.url}: {e.reason}") from None

    def save(self) -> None:
        self.cookie_file.parent.mkdir(parents=True, exist_ok=True)
        self.jar.save(ignore_discard=True, ignore_expires=True)
        self.cookie_file.chmod(0o600)


class HTTPFailure(ApiError):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


# ---------------- sessions ----------------

def login(args) -> None:
    service = args.service
    env, _ = SERVICES[service]
    url = os.environ.get(env) or input(f"{service.upper()} address [{server_url(service)}]: ").strip() or server_url(service)
    cli = Client(service, url.rstrip("/"))
    prefix = service.upper()
    who = os.environ.get(f"{prefix}_LOGIN") or input(f"Username{' or email' if service == 'enki' else ''}: ").strip()
    password = os.environ.get(f"{prefix}_PASSWORD") or getpass.getpass("Password: ")
    if service == "enki":
        me = cli.call("POST", "/api/auth/login", {"login": who, "password": password})["user"]
    else:
        me = cli.call("POST", "/api/login", {"username": who, "password": password})
    cli.save()
    (CACHE / ("url" if service == "enki" else f"{service}-url")).write_text(cli.url + "\n")
    print(f"Signed in to {cli.url} as {me.get('username', who)}.")


def logout(args) -> None:
    cli = Client(args.service)
    try:
        cli.call("POST", "/api/auth/logout" if args.service == "enki" else "/api/logout")
    finally:
        cli.cookie_file.unlink(missing_ok=True)
    print(f"Signed out of {cli.url}.")


def groups(_args) -> None:
    for g in Client("enki").call("GET", "/api/groups")["groups"]:
        print(f"{g['kind']:9} {g['slug']:24} {g['name']}  ({g['members']} members)")


# ---------------- manifest ----------------

def _manifest(folder: Path) -> dict:
    path = folder / "enki.toml"
    if not path.exists():
        raise ApiError(f"{path}: missing")
    m = tomllib.loads(path.read_text())
    for key in ("kind", "slug", "title", "subject", "groups"):
        if key not in m:
            raise ApiError(f"{path}: `{key}` is missing")
    if m["kind"] not in ("assignment", "exam"):
        raise ApiError(f"{path}: kind is `assignment` or `exam`")
    m["text"] = (folder / m["subject"]).read_text()
    if m["kind"] == "exam":
        m["files"] = {name: (folder / name).read_text() for name in m.get("starter", [])}
    if "agora" in m:
        m["agora"]["uploads"] = {name: (folder / name).read_text() for name in m["agora"].get("files", [])}
    return m


def _group_ids(cli: Client, names: list[str]) -> list[int]:
    known = {}
    for g in cli.call("GET", "/api/groups")["groups"]:
        if g["kind"] == "students":
            known[g["name"]] = known[g["slug"]] = g["id"]
    missing = [n for n in names if n not in known]
    if missing:
        raise ApiError(f"Unknown student group(s): {', '.join(missing)}. Run `groups` to list them.")
    return [known[n] for n in names]


# ---------------- ENKI ----------------

def _push_assignment(cli: Client, m: dict, dry: bool) -> str:
    found = next((a for a in cli.call("GET", "/api/assignments")["assignments"] if a["slug"] == m["slug"]), None)
    content = {"title": m["title"], "summary": m.get("summary", ""), "description": m["text"]}
    if found:
        if not dry:
            cli.call("PATCH", f"/api/assignments/{found['id']}", content)
        return f"updated ({found['status']}, dates and groups unchanged)"
    body = {**content, "slug": m["slug"], "due_at": time.time() + 14 * DAY, "groups": _group_ids(cli, m["groups"])}
    if not dry:
        cli.call("POST", "/api/assignments", body)
    return "created as a draft, deadline in 14 days (placeholder)"


def _push_exam(cli: Client, m: dict, dry: bool) -> str:
    found = next((e for e in cli.call("GET", "/api/exams") if e["slug"] == m["slug"]), None)
    content = {"title": m["title"], "instructions": m["text"], "files": m["files"],
               "minutes": int(m.get("minutes", 60)), "compiler": bool(m.get("compiler", False))}
    if found:
        e = cli.call("GET", f"/api/exams/{found['id']}")
        keep = {k: e[k] for k in ("slug", "opens_at", "closes_at", "groups", "status")}
        if not dry:
            cli.call("PUT", f"/api/exams/{found['id']}", {**keep, **content})
        return f"updated ({e['status']}, dates and groups unchanged)"
    opens = time.time() + 7 * DAY
    body = {**content, "slug": m["slug"], "opens_at": opens, "closes_at": opens + content["minutes"] * 60 + 3600,
            "groups": _group_ids(cli, m["groups"]), "status": "draft"}
    if not dry:
        cli.call("POST", "/api/exams", body)
    return "created as a draft, opening in 7 days (placeholder)"


# ---------------- Agora ----------------

JOB_FIELDS = ("folder", "name", "description", "image", "command", "timeout", "memory_mb", "style_check",
              "style_command", "privileged", "enki_log")


def _push_job(cli: Client, m: dict, github: dict, dry: bool, sync: bool) -> list[str]:
    a = m["agora"]
    name = a.get("name", m["title"])
    same = [j for j in cli.call("GET", "/api/jobs") if j["name"] == name]
    if len(same) > 1:
        raise ApiError(f"Agora: {len(same)} jobs are named {name!r}; rename the extra ones")
    wanted = {"name": name, "description": a.get("description", m.get("summary", "")),
              "enki_log": bool(a.get("full_output", False))}
    for key in ("folder", "image", "command", "timeout", "memory_mb", "style_check"):
        if key in a:
            wanted[key] = a[key]
    pattern = f"{github['prefix']}-{m['slug']}-*"
    lines = []
    if dry:
        lines.append(f"job {name!r} in {a.get('folder', '/') if not same else same[0]['folder'] if 'folder' not in a else a['folder']}: "
                     f"{'updated' if same else 'created'}, files {', '.join(a['uploads']) or 'none'}"
                     + (f", repositories {github['org']}/{pattern}" if sync else ""))
        return lines
    if same:
        jid = same[0]["id"]
        job = cli.call("GET", f"/api/jobs/{jid}")
        cli.call("PUT", f"/api/jobs/{jid}", {**{k: job[k] for k in JOB_FIELDS if k in job}, **wanted})
        lines.append(f"job {name!r}: updated")
    else:
        jid = cli.call("POST", "/api/jobs", wanted)["id"]
        job = cli.call("GET", f"/api/jobs/{jid}")
        cli.call("PUT", f"/api/jobs/{jid}", {**{k: job[k] for k in JOB_FIELDS if k in job}, **wanted})
        lines.append(f"job {name!r}: created")
    for fname, content in a["uploads"].items():
        cli.call("PUT", f"/api/jobs/{jid}/files/{urllib.parse.quote(fname)}", {"content": content})
    lines.append(f"files uploaded: {', '.join(a['uploads']) or 'none'}")
    if not sync:
        return lines
    if not github["org"]:
        lines.append("repositories: ENKI has no GitHub organization configured, set them in Agora")
        return lines
    try:
        r = cli.call("POST", f"/api/jobs/{jid}/repos/sync", {"org": github["org"], "pattern": pattern}, timeout=600)
        lines.append(f"repositories {pattern}: {r['total']} ({r['added']} new, {r['removed']} removed)")
    except HTTPFailure as e:
        if e.code == 409:
            lines.append(f"repositories {pattern}: none on GitHub yet (push again once it is published)")
        else:
            lines.append(f"repositories {pattern}: not synced ({e})")
    return lines


# ---------------- push ----------------

def push(args) -> None:
    folders = args.dirs or sorted(p.parent for p in ASSIGNMENTS.glob("*/enki.toml"))
    if not folders:
        raise ApiError(f"No enki.toml in {ASSIGNMENTS}/*/")
    manifests = [_manifest(Path(f)) for f in folders]
    enki = Client("enki")
    github = enki.call("GET", "/api/assignments")["github"]
    agora = Client("agora") if any("agora" in m for m in manifests) else None
    tag = "[dry run] " if args.dry_run else ""
    print(f"{tag}ENKI {enki.url}" + (f" · Agora {agora.url}" if agora else ""))
    for m in manifests:
        fn = _push_assignment if m["kind"] == "assignment" else _push_exam
        print(f"{m['kind']} {m['slug']}: {fn(enki, m, args.dry_run)}")
        if agora and "agora" in m:
            for line in _push_job(agora, m, github, args.dry_run, args.sync):
                print(f"    {line}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("login", login), ("logout", logout)):
        sp = sub.add_parser(name)
        sp.add_argument("service", nargs="?", choices=tuple(SERVICES), default="enki")
        sp.set_defaults(fn=fn)
    sub.add_parser("groups").set_defaults(fn=groups)
    sp = sub.add_parser("push")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--sync", action="store_true", help="also sync the Agora jobs' repositories from GitHub")
    sp.add_argument("dirs", nargs="*", help="folders with an enki.toml (default: every one in assignments/)")
    sp.set_defaults(fn=push)
    args = p.parse_args()
    try:
        args.fn(args)
    except (ApiError, OSError, tomllib.TOMLDecodeError, KeyError, TimeoutError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
