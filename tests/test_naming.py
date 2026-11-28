import pytest

from enki import naming


@pytest.mark.parametrize("first,last,expected", [
    ("Jean", "Dupont", "jean.dupont"),
    ("Éloïse", "Lefèvre", "eloise.lefevre"),
    ("Jean Éric", "De La Fontaine", "jean-eric.de-la-fontaine"),
    ("N'Golo", "Kanté", "n-golo.kante"),
    ("Søren", "Kierkegaard", "soren.kierkegaard"),
    ("  Anne-Marie ", "O’Neil", "anne-marie.o-neil"),
])
def test_default_username(first, last, expected):
    assert naming.default_username(first, last) == expected
    assert naming.valid_username(expected)


def test_default_username_needs_letters():
    with pytest.raises(ValueError):
        naming.default_username("!!", "Dupont")


def test_unique_username():
    taken = {"jean.dupont", "jean.dupont2"}
    assert naming.unique_username("jean.dupont", taken.__contains__) == "jean.dupont3"
    assert naming.unique_username("marie.curie", taken.__contains__) == "marie.curie"


@pytest.mark.parametrize("login,ok", [("octocat", True), ("a-b", True), ("-ab", False), ("a--b", False), ("x" * 40, False)])
def test_github_login(login, ok):
    assert naming.valid_github(login) is ok
