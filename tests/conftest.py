import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp(prefix="enki-test-")
os.environ.update(
    ENKI_DATA_DIR=_tmp,
    ENKI_OWNER_USERNAME="owner",
    ENKI_OWNER_EMAIL="owner@example.com",
    ENKI_OWNER_PASSWORD="owner-password-123",
    ENKI_SMTP_HOST="",
    ENKI_GITHUB_ORG="academia-ingenii",
)


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from enki import config, main

    config.DB_PATH.unlink(missing_ok=True)
    for suffix in ("-wal", "-shm"):
        config.DB_PATH.with_name(config.DB_PATH.name + suffix).unlink(missing_ok=True)
    main.auth.login_guard.hits.clear()
    with TestClient(main.app) as c:
        yield c


def login(client, user="owner", password="owner-password-123"):
    r = client.post("/api/auth/login", json={"login": user, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def activate(client, link: str, password: str = "student-password-1"):
    token = link.split("token=")[1]
    r = client.post("/api/auth/set-password", json={"token": token, "password": password})
    assert r.status_code == 200, r.text
    return r.json()
