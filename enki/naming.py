"""Usernames: firstname.lastname in lowercase ASCII, accents removed."""
import re
import unicodedata

_SEP = re.compile(r"[\s_'’]+")
_KEEP = re.compile(r"[^a-z0-9-]")
_DASHES = re.compile(r"-{2,}")
USERNAME_RE = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
GITHUB_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")


def ascii_slug(text: str) -> str:
    """'Jean Éric' -> 'jean-eric', "N'Golo" -> 'n-golo', 'Ørsted' -> 'orsted'."""
    text = text.replace("ø", "o").replace("Ø", "O").replace("æ", "ae").replace("Æ", "AE")
    text = text.replace("œ", "oe").replace("Œ", "OE").replace("ß", "ss")
    text = _SEP.sub("-", text.strip().lower())
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = _KEEP.sub("", text)
    return _DASHES.sub("-", text).strip("-")


def default_username(first_name: str, last_name: str) -> str:
    first, last = ascii_slug(first_name), ascii_slug(last_name)
    if not first or not last:
        raise ValueError("first and last name must contain letters")
    return f"{first}.{last}"


def unique_username(base: str, taken) -> str:
    """base, then base2, base3... `taken(name) -> bool`."""
    if not taken(base):
        return base
    n = 2
    while taken(f"{base}{n}"):
        n += 1
    return f"{base}{n}"


def valid_username(name: str) -> bool:
    return 3 <= len(name) <= 64 and bool(USERNAME_RE.match(name))


def valid_github(login: str) -> bool:
    return bool(GITHUB_RE.match(login))
