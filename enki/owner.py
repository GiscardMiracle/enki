"""The owner account: created at first start, recoverable from the server.

    python -m enki.owner             reset the owner's password (asks for it)
"""
import getpass
import sys

from . import config, db, naming, security


def bootstrap() -> None:
    """Creates the owner from ENKI_OWNER_* while the database has no account."""
    with db.tx() as c:
        if db.row(c, "SELECT id FROM users LIMIT 1"):
            return
        if not config.OWNER_EMAIL or not config.OWNER_PASSWORD:
            sys.exit("No account yet: set ENKI_OWNER_EMAIL and ENKI_OWNER_PASSWORD to create the owner.")
        if problem := security.password_problem(config.OWNER_PASSWORD):
            sys.exit(f"ENKI_OWNER_PASSWORD: {problem}")
        if not naming.valid_username(config.OWNER_USERNAME):
            sys.exit("ENKI_OWNER_USERNAME: lowercase letters, digits, '.' and '-' only.")
        first, _, last = config.OWNER_NAME.partition(" ")
        c.execute(
            "INSERT INTO users (username, first_name, last_name, email, kind, is_owner, password_hash, created_at) "
            "VALUES (?, ?, ?, ?, 'staff', 1, ?, ?)",
            config.OWNER_USERNAME, first or "Owner", last, config.OWNER_EMAIL,
            security.hash_password(config.OWNER_PASSWORD), db.now(),
        )


def _reset() -> None:
    db.init()
    with db.read() as c:
        u = db.row(c, "SELECT id, username FROM users WHERE is_owner=1")
    if not u:
        sys.exit("No owner account yet: start the server once with ENKI_OWNER_* set.")
    password = getpass.getpass(f"New password for {u['username']}: ")
    if problem := security.password_problem(password):
        sys.exit(problem)
    with db.tx() as c:
        c.execute(
            "UPDATE users SET password_hash=?, session_version=session_version+1, active=1 WHERE id=?",
            security.hash_password(password), u["id"],
        )
    print("Owner password updated.")


if __name__ == "__main__":
    _reset()
