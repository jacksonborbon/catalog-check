import pytest

from catalogcheck.catalog import Catalog, parse
from catalogcheck.checks import check

GOOD = {
    "Release": "Night Drive",
    "UPC": "614141000012",
    "Release Artist": "The Porch Lights",
    "Release Date": "2025-03-14",
    "Original Release Date": "2025-03-14",
    "Type": "Single",
    "Label": "Low Porch",
    "P Line": "2025 Low Porch",
    "C Line": "2025 Low Porch",
    "Genre": "Folk",
    "Track": "1",
    "Title": "Golden Road",
    "Version": "",
    "Artist": "The Porch Lights",
    "Featured Artists": "",
    "ISRC": "USS1Z2500001",
    "Length": "3:45",
    "Explicit": "No",
    "Language": "English",
    "Songwriters": "Ruth Adler",
}


@pytest.fixture
def catalog():
    """Build a catalog from the ways each song differs from a perfect one."""

    def build(*songs: dict[str, str]) -> Catalog:
        rows = []
        for number, song in enumerate(songs, start=1):
            own = {"Track": str(number), "ISRC": f"USS1Z25{number:05}"}
            if number > 1:
                own["Title"] = f"Golden Road {'I' * number}"
            rows.append(GOOD | own | song)
        built = parse(",".join(GOOD) + "\n" + ",".join(GOOD))  # the cells are filled in below
        built.cells = [[row[column] for column in GOOD] for row in rows]
        return built

    return build


@pytest.fixture
def problems(catalog):
    """The problems a set of songs has, as (rule, message) pairs."""

    def find(*songs: dict[str, str]) -> list[tuple[str, str]]:
        return [(problem.rule, problem.message) for problem in check(catalog(*songs))]

    return find
