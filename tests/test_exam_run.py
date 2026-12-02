import shutil
import subprocess

import pytest
from test_exams import _setup

from enki import config, db, sandbox

HELLO = '#include <unistd.h>\n\nint main(void)\n{\n    write(1, "hello\\n", 6);\n    return 0;\n}\n'


def _allow_compiler(eid: int) -> None:
    with db.tx() as c:
        c.execute("UPDATE exams SET compiler=1 WHERE id=?", eid)


def test_run_needs_the_exam_compiler(client):
    eid = _setup(client)
    client.post(f"/api/me/exams/{eid}/start")
    e = client.get(f"/api/me/exams/{eid}").json()
    assert e["compiler"] is False and e["starter"] == ["main.c"]
    r = client.post(f"/api/me/exams/{eid}/run", json={"files": {"main.c": HELLO}})
    assert r.status_code == 403


def test_run_saves_and_records_the_run(client, monkeypatch):
    eid = _setup(client)
    _allow_compiler(eid)
    client.post(f"/api/me/exams/{eid}/start")
    seen = {}

    def fake_run(session_id, files, valgrind=False):
        seen.update(files=files, valgrind=valgrind)
        return {"command": "gcc -Wall -Wextra main.c", "compiled": True, "compile_output": "", "ran": True,
                "output": "hello", "exit_code": 0, "timed_out": False, "truncated": False, "error": ""}

    monkeypatch.setattr(sandbox, "run", fake_run)
    r = client.post(f"/api/me/exams/{eid}/run", json={"files": {"main.c": HELLO}, "valgrind": True})
    assert r.status_code == 200, r.text
    assert r.json()["output"] == "hello" and seen == {"files": {"main.c": HELLO}, "valgrind": True}
    # the run saved the files and is in the timeline
    assert client.get(f"/api/me/exams/{eid}").json()["session"]["files"] == {"main.c": HELLO}
    with db.read() as c:
        ev = db.row(c, "SELECT kind, detail FROM exam_events WHERE kind='run'")
    assert ev == {"kind": "run", "detail": "valgrind, exit 0"}
    # no run once submitted
    client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": HELLO}})
    assert client.post(f"/api/me/exams/{eid}/run", json={"files": {"main.c": HELLO}}).status_code == 409


def test_run_without_docker_image_is_unavailable(client, monkeypatch):
    eid = _setup(client)
    _allow_compiler(eid)
    client.post(f"/api/me/exams/{eid}/start")
    monkeypatch.setattr(config, "RUN_IMAGE", "")
    r = client.post(f"/api/me/exams/{eid}/run", json={"files": {"main.c": HELLO}})
    assert r.status_code == 503 and "ENKI_RUN_IMAGE" in r.json()["detail"]


def test_staff_can_switch_the_compiler_on(client):
    eid = _setup(client)
    client.post("/api/auth/logout")
    from conftest import login
    login(client)
    e = client.get(f"/api/exams/{eid}").json()
    assert e["compiler"] is False
    body = {k: e[k] for k in ("slug", "title", "instructions", "files", "opens_at", "closes_at", "minutes", "groups", "status")}
    assert client.put(f"/api/exams/{eid}", json={**body, "compiler": True}).status_code == 200
    assert client.get(f"/api/exams/{eid}").json()["compiler"] is True


def test_parse_splits_compiler_and_program():
    m = "@@ENKI-x"
    out = f"{m} cmd a.c main.c\nwarning: unused\n\n{m} compile 0\nhello\n\n{m} run 139\n"
    r = sandbox._parse(out, m)
    assert r["command"] == "gcc -Wall -Wextra a.c main.c"
    assert r["compiled"] and r["compile_output"] == "warning: unused\n" and r["output"] == "hello\n"
    assert r["ran"] and r["exit_code"] == 139 and not r["timed_out"]
    r = sandbox._parse(f"{m} cmd a.c\na.c:1: error\n\n{m} compile 1\n", m)
    assert not r["compiled"] and not r["ran"] and r["compile_output"] == "a.c:1: error\n"


# ---------------- the real sandbox (needs Docker and the runner image) ----------------

IMAGE = "agora-runner:latest"


def _docker_ready() -> bool:
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0


docker = pytest.mark.skipif(not _docker_ready(), reason=f"needs Docker and {IMAGE}")


@pytest.fixture()
def image(monkeypatch):
    monkeypatch.setattr(config, "RUN_IMAGE", IMAGE)


@docker
def test_sandbox_compiles_and_runs(image):
    r = sandbox.run(1, {"main.c": HELLO})
    assert r["compiled"] and r["ran"] and r["exit_code"] == 0 and r["output"] == "hello\n", r


@docker
def test_sandbox_reports_errors_crashes_loops_and_leaks(image):
    r = sandbox.run(1, {"main.c": "int main(void) { return 0 }\n"})
    assert not r["compiled"] and "expected" in r["compile_output"] and not r["ran"]
    r = sandbox.run(1, {"lib.c": "int f(void) { return 1; }\n"})
    assert not r["compiled"] and "main" in r["compile_output"]
    r = sandbox.run(1, {"main.c": "int main(void) { int *p = 0; return *p; }\n"})
    assert r["exit_code"] == 139
    r = sandbox.run(1, {"main.c": "int main(void) { while (1); }\n"})
    assert r["timed_out"]
    r = sandbox.run(1, {"main.c": "#include <unistd.h>\nint main(void) { while (1) write(1, \"x\", 1); }\n"})
    assert r["truncated"] and len(r["output"]) <= sandbox.MAX_OUTPUT
    r = sandbox.run(1, {"main.c": "#include <stdlib.h>\nint main(void) { malloc(42); return 0; }\n"}, valgrind=True)
    assert "definitely lost" in r["output"]


@docker
def test_sandbox_has_no_network_and_no_host_files(image):
    src = ('#include <stdio.h>\n#include <stdlib.h>\nint main(void) {\n'
           '    printf("%d\\n", system("getent hosts github.com >/dev/null 2>&1") == 0);\n'
           '    printf("%d\\n", fopen("/etc/enki-test", "w") != NULL);\n'
           '    return 0;\n}\n')
    r = sandbox.run(1, {"main.c": src})
    assert r["output"] == "0\n0\n", r
