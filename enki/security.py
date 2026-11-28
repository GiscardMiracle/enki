"""Password hashing (scrypt) and one-time tokens."""
import hashlib
import hmac
import secrets

MIN_PASSWORD = 10
_N, _R, _P = 2**14, 8, 1
# Hashed when the account is unknown, so response time does not reveal which accounts exist.
_DUMMY_SALT = secrets.token_bytes(16)


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        _scrypt(password, _DUMMY_SALT)
        return False
    _, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Password must be at least {MIN_PASSWORD} characters long."
    if len(password) > 256:
        return "Password is too long."
    return None


def new_token() -> tuple[str, str]:
    """-> (token given to the user, hash stored in the database)."""
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
