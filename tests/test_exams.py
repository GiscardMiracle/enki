import io
import time
import zipfile

from conftest import activate, login

from enki import db


def _setup(client, opens=None, minutes=60):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    u = client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student",
                                        "email": "j@example.com", "groups": [promo]}).json()
    now = time.time()
    r = client.post("/api/exams", json={"slug": "exam-c", "title": "C exam", "instructions": "Write strlen.",
                                        "files": {"main.c": "int main(void) {}\n"}, "opens_at": opens or now - 60,
                                        "closes_at": now + 7200, "minutes": minutes, "groups": [promo], "status": "published"})
    assert r.status_code == 200, r.text
    client.post("/api/auth/logout")
    activate(client, u["link"])
    return r.json()["id"]


def test_full_exam_flow(client):
    eid = _setup(client)
    before = client.get(f"/api/me/exams/{eid}").json()
    assert "instructions" not in before  # subject hidden until the clock starts
    assert client.post(f"/api/me/exams/{eid}/start").status_code == 200
    e = client.get(f"/api/me/exams/{eid}").json()
    assert e["instructions"] == "Write strlen." and e["session"]["files"] == {"main.c": "int main(void) {}\n"}
    assert e["session"]["ends_at"] - e["session"]["started_at"] == 3600
    client.put(f"/api/me/exams/{eid}/files", json={"files": {"main.c": "int my_strlen(char *s);"}})
    client.post(f"/api/me/exams/{eid}/events", json={"kind": "blur"})
    client.post(f"/api/me/exams/{eid}/events", json={"kind": "heartbeat"})
    assert client.post(f"/api/me/exams/{eid}/submit", json={"files": {"main.c": "final"}}).status_code == 200
    assert client.put(f"/api/me/exams/{eid}/files", json={"files": {"main.c": "after"}}).status_code == 409

    client.post("/api/auth/logout")
    login(client)
    board = client.get(f"/api/exams/{eid}/sessions").json()["sessions"][0]
    assert board["flags"] == 1 and board["submitted_at"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/exams/{eid}/export").content))
    assert z.read("jean.dupont/main.c") == b"final"
    assert "jean.dupont," in z.read("flags.csv").decode()


def test_cannot_start_before_opening(client):
    eid = _setup(client, opens=time.time() + 3600)
    assert client.post(f"/api/me/exams/{eid}/start").status_code == 400


def test_saves_refused_after_time_is_up(client):
    eid = _setup(client, minutes=5)
    client.post(f"/api/me/exams/{eid}/start")
    with db.tx() as c:
        c.execute("UPDATE exam_sessions SET ends_at=?", time.time() - 120)
    assert client.put(f"/api/me/exams/{eid}/files", json={"files": {"a.c": "x"}}).status_code == 409


def test_bad_file_names(client):
    eid = _setup(client)
    client.post(f"/api/me/exams/{eid}/start")
    assert client.put(f"/api/me/exams/{eid}/files", json={"files": {"../etc/passwd": "x"}}).status_code == 400
