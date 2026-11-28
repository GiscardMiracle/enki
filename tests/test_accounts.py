from conftest import activate, login


def _group(client, slug, kind, permissions=(), scope=()):
    r = client.post("/api/groups", json={"slug": slug, "name": slug, "kind": kind,
                                         "permissions": list(permissions), "scope": list(scope)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _user(client, first, last, kind, groups=(), **extra):
    r = client.post("/api/users", json={"first_name": first, "last_name": last, "kind": kind,
                                        "email": f"{first}.{last}@example.com".lower(), "groups": list(groups), **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_owner_signs_in(client):
    me = login(client)
    assert me["role"] == "owner"
    assert "users.manage" in me["permissions"]


def test_wrong_password(client):
    r = client.post("/api/auth/login", json={"login": "owner", "password": "nope"})
    assert r.status_code == 401


def test_account_without_group_is_pending(client):
    login(client)
    u = _user(client, "Éloïse", "Lefèvre", "student")
    assert u["username"] == "eloise.lefevre"
    assert u["link"]  # no SMTP: the link is handed back to the admin
    client.post("/api/auth/logout")
    me = activate(client, u["link"])
    assert me["role"] == "pending"
    assert client.get("/api/groups").status_code == 403


def test_student_group_gives_student_role(client):
    login(client)
    promo = _group(client, "students-2031", "students")
    u = _user(client, "Jean", "Dupont", "student", [promo])
    client.post("/api/auth/logout")
    assert activate(client, u["link"])["role"] == "student"


def test_duplicate_names_get_a_number(client):
    login(client)
    a = _user(client, "Jean", "Dupont", "student")
    r = client.post("/api/users", json={"first_name": "Jean", "last_name": "Dupont", "kind": "student",
                                        "email": "other@example.com"})
    assert a["username"] == "jean.dupont"
    assert r.json()["username"] == "jean.dupont2"


def test_student_cannot_join_staff_group(client):
    login(client)
    staff = _group(client, "evaluators", "staff", ["defenses.grade"])
    r = client.post("/api/users", json={"first_name": "A", "last_name": "B", "kind": "student",
                                        "email": "a@example.com", "groups": [staff]})
    assert r.status_code == 400


def test_evaluator_cannot_create_accounts(client):
    login(client)
    ev = _group(client, "evaluators", "staff", ["defenses.grade"])
    u = _user(client, "Eva", "Luator", "staff", [ev])
    client.post("/api/auth/logout")
    me = activate(client, u["link"])
    assert me["role"] == "staff" and me["permissions"] == ["defenses.grade"]
    r = client.post("/api/users", json={"first_name": "X", "last_name": "Y", "kind": "student", "email": "x@example.com"})
    assert r.status_code == 403


def test_admin_cannot_touch_owner_or_escalate(client):
    login(client)
    admins = _group(client, "admins", "staff", ["users.manage", "groups.manage"])
    u = _user(client, "Ada", "Admin", "staff", [admins])
    client.post("/api/auth/logout")
    activate(client, u["link"])
    owner_id = next(x["id"] for x in client.get("/api/users").json() if x["is_owner"])
    assert client.patch(f"/api/users/{owner_id}", json={"active": False}).status_code == 403
    assert client.delete(f"/api/users/{owner_id}").status_code == 403
    # Cannot grant a permission they do not hold.
    r = client.post("/api/groups", json={"slug": "integrators", "name": "Integrators", "kind": "staff",
                                         "permissions": ["integrations.manage"]})
    assert r.status_code == 403


def test_csv_import_dry_run_then_commit(client):
    login(client)
    promo = _group(client, "students-2031", "students")
    csv = ("prénom;nom;email;github\n"
           "Jean;Dupont;jean@example.com;jdupont\n"
           "Marie;Curie;marie@example.com;\n"
           "Bad;Row;not-an-email;\n"
           "Jean;Dupont;jean2@example.com;jdupont\n").encode()
    files = {"file": ("s.csv", csv, "text/csv")}
    r = client.post("/api/users/import", files=files, data={"kind": "student", "groups": str(promo), "dry_run": "true"})
    rows = r.json()["rows"]
    assert [x["status"] for x in rows] == ["ok", "ok", "error", "error"]
    assert client.get("/api/users").json().__len__() == 1  # nothing created
    r = client.post("/api/users/import", files=files, data={"kind": "student", "groups": str(promo), "dry_run": "false"})
    assert [c["username"] for c in r.json()["created"]] == ["jean.dupont", "marie.curie"]
    members = client.get(f"/api/groups/{promo}/members").json()
    assert {m["username"] for m in members} == {"jean.dupont", "marie.curie"}


def test_link_is_single_use(client):
    login(client)
    u = _user(client, "Jean", "Dupont", "student")
    client.post("/api/auth/logout")
    activate(client, u["link"])
    token = u["link"].split("token=")[1]
    assert client.post("/api/auth/set-password", json={"token": token, "password": "another-password"}).status_code == 400


def test_deactivation_ends_sessions(client):
    login(client)
    promo = _group(client, "students-2031", "students")
    u = _user(client, "Jean", "Dupont", "student", [promo])
    from fastapi.testclient import TestClient

    from enki import main
    student = TestClient(main.app)
    activate(student, u["link"])
    assert student.get("/api/auth/me").status_code == 200
    assert client.patch(f"/api/users/{u['id']}", json={"active": False}).status_code == 200
    assert student.get("/api/auth/me").status_code == 401
