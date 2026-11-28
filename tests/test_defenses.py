import time

from conftest import activate, login


def _setup(client):
    login(client)
    promo = client.post("/api/groups", json={"slug": "students-2031", "name": "P", "kind": "students"}).json()["id"]
    links = {}
    for first, last in (("Jean", "Dupont"), ("Marie", "Curie")):
        r = client.post("/api/users", json={"first_name": first, "last_name": last, "kind": "student",
                                            "email": f"{first}@example.com", "groups": [promo]}).json()
        links[r["username"]] = (r["id"], r["link"])
    aid = client.post("/api/assignments", json={"slug": "my-ls", "title": "my_ls", "due_at": time.time() + 3600,
                                                "groups": [promo]}).json()["id"]
    from enki import db
    with db.tx() as c:
        c.execute("UPDATE assignments SET status='published' WHERE id=?", aid)
    rubric = [{"key": "code", "label": "Code quality", "max": 10}, {"key": "oral", "label": "Explanations", "max": 5}]
    assert client.put(f"/api/assignments/{aid}/defense", json={"location": "Room 2", "rubric": rubric}).status_code == 200
    return aid, links


def test_schedule_grade_publish(client):
    aid, links = _setup(client)
    start = time.time() + 86400
    r = client.post(f"/api/assignments/{aid}/defense/schedule", json={"start": start, "minutes": 20, "gap": 5})
    assert r.json()["created"] == 2
    d = client.get(f"/api/assignments/{aid}/defense").json()
    slots = d["slots"]
    assert [s["username"] for s in slots] == ["marie.curie", "jean.dupont"]  # by last name
    assert slots[1]["starts_at"] - slots[0]["starts_at"] == 25 * 60
    assert client.post(f"/api/assignments/{aid}/defense/schedule", json={"start": start}).json()["created"] == 0

    jean = next(s for s in slots if s["username"] == "jean.dupont")
    bad = client.put(f"/api/assignments/{aid}/defense/slots/{jean['id']}/grade",
                     json={"status": "graded", "grades": {"code": 11}})
    assert bad.status_code == 400
    ok = client.put(f"/api/assignments/{aid}/defense/slots/{jean['id']}/grade",
                    json={"status": "graded", "grades": {"code": 8, "oral": 4.5}, "feedback": "Solid work.",
                          "private_note": "hesitant on -R"})
    assert ok.status_code == 200

    client.post("/api/auth/logout")
    activate(client, links["jean.dupont"][1])
    mine = client.get("/api/me/defenses").json()
    assert mine[0]["result"] is None and mine[0]["location"] == "Room 2"  # not published yet

    client.post("/api/auth/logout")
    login(client)
    client.post(f"/api/assignments/{aid}/defense/publish")
    client.post("/api/auth/logout")
    login(client, "jean.dupont", "student-password-1")
    res = client.get("/api/me/defenses").json()[0]["result"]
    assert res["total"] == 12.5 and res["max"] == 15 and res["feedback"] == "Solid work."
    assert "private_note" not in str(res) and "hesitant" not in str(client.get("/api/me/defenses").json())


def test_student_sees_only_own_result(client):
    aid, links = _setup(client)
    client.post(f"/api/assignments/{aid}/defense/schedule", json={"start": time.time()})
    slots = client.get(f"/api/assignments/{aid}/defense").json()["slots"]
    marie = next(s for s in slots if s["username"] == "marie.curie")
    client.put(f"/api/assignments/{aid}/defense/slots/{marie['id']}/grade", json={"status": "graded", "grades": {"code": 2}, "feedback": "Marie only"})
    client.post(f"/api/assignments/{aid}/defense/publish")
    client.post("/api/auth/logout")
    activate(client, links["jean.dupont"][1])
    assert "Marie only" not in str(client.get("/api/me/defenses").json())
    assert client.get(f"/api/assignments/{aid}/defense").status_code == 403
