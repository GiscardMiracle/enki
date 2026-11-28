import time

from conftest import activate, login

from enki import db


def test_overview_previews_and_scope(client):
    login(client)
    p1 = client.post("/api/groups", json={"slug": "students-2031", "name": "P1", "kind": "students"}).json()["id"]
    p2 = client.post("/api/groups", json={"slug": "students-2032", "name": "P2", "kind": "students"}).json()["id"]
    ev = client.post("/api/groups", json={"slug": "evaluators", "name": "E", "kind": "staff", "scope": [p1]}).json()["id"]
    for slug, g in (("mine", p1), ("theirs", p2)):
        aid = client.post("/api/assignments", json={"slug": slug, "title": slug, "due_at": time.time() + 3600, "groups": [g]}).json()["id"]
        with db.tx() as c:
            c.execute("UPDATE assignments SET status='published' WHERE id=?", aid)
    o = client.get("/api/overview").json()
    assert {d["slug"] for d in o["deadlines"]} == {"mine", "theirs"}
    assert o["activity"] and o["activity"][0]["verb"]

    eva = client.post("/api/users", json={"first_name": "Eva", "last_name": "L", "kind": "staff", "email": "e@example.com", "groups": [ev]}).json()
    client.post("/api/auth/logout")
    activate(client, eva["link"])
    o = client.get("/api/overview").json()
    assert [d["slug"] for d in o["deadlines"]] == ["mine"]   # only the promotions in scope
    assert o["activity"] == []                              # no admin permission: no account activity
