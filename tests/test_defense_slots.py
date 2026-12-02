"""Full control of defense slots: add by hand, move, cancel a grading, delete, bulk actions, delete the defense."""
import time

from conftest import activate
from test_defenses import _setup
from test_notifications import _mails, outbox  # noqa: F401 (fixture)

from enki import notify


def _slots(client, aid):
    return {s["username"]: s for s in client.get(f"/api/assignments/{aid}/defense").json()["slots"]}


def _schedule(client, aid, start):
    client.post(f"/api/assignments/{aid}/defense/schedule", json={"start": start, "minutes": 20, "gap": 0})
    return _slots(client, aid)


def _staff(client, first="Eva", last="Luator"):
    return client.post("/api/users", json={"first_name": first, "last_name": last, "kind": "staff",
                                           "email": f"{first}@example.com"}).json()["id"]


def test_add_slot_by_hand(client):
    aid, links = _setup(client)
    d = client.get(f"/api/assignments/{aid}/defense").json()
    assert d["unscheduled"] == 2 and {u["username"] for u in d["students"]} == {"jean.dupont", "marie.curie"}
    jean = links["jean.dupont"][0]
    start = time.time() + 86400
    assert client.post(f"/api/assignments/{aid}/defense/slots",
                       json={"user_id": jean, "starts_at": start, "minutes": 30}).status_code == 200
    again = client.post(f"/api/assignments/{aid}/defense/slots", json={"user_id": jean, "starts_at": start})
    assert again.status_code == 400  # one slot per student
    staff = _staff(client)
    bad = client.post(f"/api/assignments/{aid}/defense/slots", json={"user_id": staff, "starts_at": start})
    assert bad.status_code == 400  # not a student of the assignment
    d = client.get(f"/api/assignments/{aid}/defense").json()
    assert d["unscheduled"] == 1 and d["slots"][0]["minutes"] == 30


def test_edit_slot_and_evaluator(client):
    aid, links = _setup(client)
    start = time.time() + 86400
    jean = _schedule(client, aid, start)["jean.dupont"]
    student = links["marie.curie"][0]
    url = f"/api/assignments/{aid}/defense/slots/{jean['id']}"
    assert client.patch(url, json={"evaluator_id": student}).status_code == 400  # evaluators are staff
    eva = _staff(client)
    assert client.patch(url, json={"starts_at": start + 7200, "minutes": 45, "evaluator_id": eva}).status_code == 200
    s = _slots(client, aid)["jean.dupont"]
    assert (s["starts_at"], s["minutes"], s["evaluator_id"]) == (start + 7200, 45, eva)
    client.patch(url, json={"clear_evaluator": True})
    assert _slots(client, aid)["jean.dupont"]["evaluator_id"] is None


def test_cancel_a_grading(client):
    aid, links = _setup(client)
    jean = _schedule(client, aid, time.time() + 86400)["jean.dupont"]
    client.put(f"/api/assignments/{aid}/defense/slots/{jean['id']}/grade",
               json={"status": "graded", "grades": {"code": 8}, "feedback": "Good", "private_note": "keep me"})
    client.post(f"/api/assignments/{aid}/defense/publish")
    assert client.post(f"/api/assignments/{aid}/defense/slots/{jean['id']}/reset").status_code == 200
    s = _slots(client, aid)["jean.dupont"]
    assert s["status"] == "scheduled" and s["grades"] == {} and s["feedback"] == "" and s["graded_by"] is None
    assert s["private_note"] == "keep me"
    # published, but the cancelled grading is no longer a result for the student
    client.post("/api/auth/logout")
    activate(client, links["jean.dupont"][1])
    mine = client.get("/api/me/defenses").json()[0]
    assert mine["result"] is None and mine["status"] == "scheduled"


def test_delete_slot_puts_the_student_back(client):
    aid, _ = _setup(client)
    jean = _schedule(client, aid, time.time() + 86400)["jean.dupont"]
    assert client.delete(f"/api/assignments/{aid}/defense/slots/{jean['id']}").status_code == 200
    d = client.get(f"/api/assignments/{aid}/defense").json()
    assert [s["username"] for s in d["slots"]] == ["marie.curie"] and d["unscheduled"] == 1
    assert client.delete(f"/api/assignments/{aid}/defense/slots/{jean['id']}").status_code == 404


def test_bulk_actions(client):
    aid, _ = _setup(client)
    start = time.time() + 86400
    slots = _schedule(client, aid, start)
    marie, jean = slots["marie.curie"], slots["jean.dupont"]
    ids = [marie["id"], jean["id"]]
    url = f"/api/assignments/{aid}/defense/slots/bulk"

    assert client.post(url, json={"ids": ids, "action": "shift", "minutes": 15}).status_code == 200
    s = _slots(client, aid)
    assert s["marie.curie"]["starts_at"] == start + 900 and s["jean.dupont"]["starts_at"] == start + 900 + 1200

    eva = _staff(client)
    client.post(url, json={"ids": ids, "action": "evaluator", "evaluator_id": eva})
    assert all(x["evaluator_id"] == eva for x in _slots(client, aid).values())

    assert client.post(url, json={"ids": ids[:1], "action": "swap"}).status_code == 400
    client.post(url, json={"ids": ids, "action": "swap"})
    s = _slots(client, aid)
    assert s["jean.dupont"]["starts_at"] == start + 900 and s["marie.curie"]["starts_at"] == start + 900 + 1200

    for x in s.values():
        client.put(f"/api/assignments/{aid}/defense/slots/{x['id']}/grade", json={"status": "absent"})
    client.post(url, json={"ids": ids, "action": "reset"})
    assert all(x["status"] == "scheduled" for x in _slots(client, aid).values())

    client.post(url, json={"ids": ids, "action": "delete"})
    assert _slots(client, aid) == {}
    assert client.post(url, json={"ids": ids, "action": "delete"}).status_code == 404


def test_delete_the_whole_defense(client):
    aid, _ = _setup(client)
    _schedule(client, aid, time.time() + 86400)
    assert client.delete(f"/api/assignments/{aid}/defense").status_code == 200
    d = client.get(f"/api/assignments/{aid}/defense").json()
    assert d["defense"] is None and d["slots"] == [] and d["unscheduled"] == 2


def test_mails_on_add_move_and_cancel(client, outbox):  # noqa: F811
    aid, links = _setup(client)
    jean = links["jean.dupont"][0]
    start = time.time() + 86400
    client.post(f"/api/assignments/{aid}/defense/slots", json={"user_id": jean, "starts_at": start, "notify": False})
    notify.flush()
    assert _mails(outbox) == []  # staff chose not to tell
    slot = _slots(client, aid)["jean.dupont"]
    client.post(f"/api/assignments/{aid}/defense/slots/bulk", json={"ids": [slot["id"]], "action": "shift", "minutes": 30})
    notify.flush()
    assert [m["subject"] for m in _mails(outbox)] == ["Defense scheduled: my_ls"]
    client.delete(f"/api/assignments/{aid}/defense/slots/{slot['id']}")
    notify.flush()
    cancel = _mails(outbox)[-1]
    assert cancel["subject"] == "Defense cancelled: my_ls" and notify.when(start + 1800) in cancel["text"]

    # a past slot is deleted silently
    client.post(f"/api/assignments/{aid}/defense/slots", json={"user_id": jean, "starts_at": time.time() - 3600, "notify": False})
    past = _slots(client, aid)["jean.dupont"]
    outbox.clear()
    client.delete(f"/api/assignments/{aid}/defense/slots/{past['id']}")
    notify.flush()
    assert _mails(outbox) == []

