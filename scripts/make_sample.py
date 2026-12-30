"""Create the made-up catalogs in sample/.

`clean.csv` is a small label's catalog with nothing wrong in it. `catalog.csv` is the same
one after five years of spreadsheets: each mistake below is planted on purpose, and the
tests make sure every one is found. The codes start with US-S1Z and 614141, which are set
aside for examples and belong to nobody.

    python scripts/make_sample.py sample
"""

from __future__ import annotations

import csv
import random
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from catalogcheck.codes import check_digit, write_length

SEED = 11
LABEL = "Low Porch Records"
HEADER = (
    "Release",
    "UPC",
    "Release Artist",
    "Release Date",
    "Original Release Date",
    "Type",
    "Label",
    "P Line",
    "C Line",
    "Genre",
    "Track",
    "Title",
    "Version",
    "Artist",
    "Featured Artists",
    "ISRC",
    "Length",
    "Explicit",
    "Language",
    "Songwriters",
)


@dataclass(frozen=True)
class Artist:
    name: str
    genre: str
    writers: tuple[str, ...]
    singles: int
    eps: int
    albums: int


ARTISTS = (
    Artist("The Porch Lights", "Folk", ("Hank Miller", "Ruth Adler"), 3, 1, 1),
    Artist("Nora Vale", "Singer/Songwriter", ("Nora Vale",), 3, 1, 1),
    Artist("Harbor Kids", "Indie", ("Sam Whitlow", "Jenny Cho"), 2, 1, 1),
    Artist("Silver Maple", "Country", ("Wade Tucker",), 2, 1, 1),
    Artist("Night Ferry", "Electronic", ("Lena Frost", "Marco Silva"), 3, 1, 1),
    Artist("Cole Rivers", "R&B/Soul", ("Cole Rivers", "Tasha Greene"), 3, 1, 0),
    Artist("Café Lumen", "Jazz", ("André Laurent",), 1, 1, 1),
    Artist("Tin Lanterns", "Alternative", ("Pete Novak", "Gail Winters"), 2, 1, 1),
    Artist("DJ Sundown", "Dance", ("Omar Reid",), 3, 1, 0),
    Artist("Wild Acre", "Rock", ("Dean Foster", "Kelly Marsh"), 2, 1, 1),
    Artist("June Harper", "Pop", ("June Harper", "Tasha Greene"), 3, 0, 1),
    Artist("Slow Parade", "Ambient", ("Iris Bloom",), 1, 1, 0),
)
FIRST_WORDS = (
    "Borrowed Midnight Second Empty Golden Quiet Broken Summer Winter Electric Hollow Painted "
    "Paper Long Early Last Lost Northern Open Slow Yellow Crooked Distant Lucky"
).split()
SECOND_WORDS = (
    "Road Letter Window River Radio Garden Highway Kitchen Mirror Harbor Station Weather "
    "Signal Postcard Staircase Balcony Engine Avenue Lullaby Season"
).split()


def build(rng: random.Random) -> list[dict[str, str]]:
    """A catalog with nothing wrong in it."""
    titles = [f"{one} {two}" for one in FIRST_WORDS for two in SECOND_WORDS]
    rng.shuffle(titles)
    plans = []
    for artist in ARTISTS:
        kinds = ["Single"] * artist.singles + ["EP"] * artist.eps + ["Album"] * artist.albums
        day = date(2021, 1, 1) + timedelta(days=rng.randint(0, 500))
        for kind in kinds:  # singles lead up to the longer releases
            day += timedelta(days=rng.randint(90, 330))
            plans.append((day - timedelta(days=(day.weekday() - 4) % 7), artist, kind))
    plans.sort(key=lambda plan: (plan[0], plan[1].name))

    rows: list[dict[str, str]] = []
    singles: dict[str, list[dict[str, str]]] = {}
    for number, (day, artist, kind) in enumerate(plans, start=1):
        size = {"Single": 1, "EP": rng.randint(4, 6), "Album": rng.randint(9, 12)}[kind]
        reused = singles.pop(artist.name, []) if kind == "Album" else []
        songs = [dict(song) for song in reused]
        while len(songs) < size:
            songs.append(_song(rng, titles.pop(), artist, day, len(rows) + len(songs) + 1))
        rng.shuffle(songs)
        barcode = f"614141{number:05}"
        release = {
            "Release": songs[0]["Title"] if kind == "Single" else titles.pop(),
            "UPC": barcode + str(check_digit(barcode)),
            "Release Artist": artist.name,
            "Release Date": day.isoformat(),
            "Original Release Date": day.isoformat(),
            "Type": kind,
            "Label": LABEL,
            "P Line": f"{day.year} {LABEL}",
            "C Line": f"{day.year} {LABEL}",
            "Genre": artist.genre,
        }
        songs = [song | release | {"Track": str(n)} for n, song in enumerate(songs, start=1)]
        if kind == "Single":
            singles.setdefault(artist.name, []).append(songs[0])
        rows += songs
    return rows


def _song(rng, title: str, artist: Artist, day: date, number: int) -> dict[str, str]:
    guest = rng.choice(ARTISTS).name if rng.random() < 0.08 else ""
    return {
        "Title": title,
        "Version": "",
        "Artist": artist.name,
        "Featured Artists": guest if guest != artist.name else "",
        "ISRC": f"USS1Z{day.year % 100}{number:05}",
        "Length": write_length(rng.randint(130, 290)),
        "Explicit": "Yes" if rng.random() < 0.12 else "No",
        "Language": "Instrumental" if artist.name == "Slow Parade" else "English",
        "Songwriters": "; ".join(artist.writers),
    }


Planted = list[tuple[str, str]]  # the rule each mistake should set off, and the song it is on


def plant(rng: random.Random, rows: list[dict[str, str]]) -> Planted:
    """Add the mistakes that build up in a real catalog. Rows are changed in place."""
    planted: list[tuple[str, dict[str, str]]] = []
    names = list(dict.fromkeys(row["Release"] for row in rows))
    releases = {name: [row for row in rows if row["Release"] == name] for name in names}
    untouched = list(names)
    rng.shuffle(untouched)

    def pick(kind: str | None = None, artist: str | None = None) -> list[dict[str, str]]:
        """A release nothing has been done to yet, so mistakes do not pile up on one."""
        for name in untouched:
            release = releases[name]
            if kind in (None, release[0]["Type"]) and artist in (None, release[0]["Artist"]):
                untouched.remove(name)
                return release
        raise LookupError(f"no {kind} by {artist} left to change")

    def whole(rule: str, kind: str, column: str, change: Callable[[str], str]) -> None:
        release = pick(kind)
        for row in release:
            row[column] = change(row[column])
        planted.append((rule, release[0]))

    def song(rule: str, release: list[dict[str, str]], at: int, **changes: str) -> None:
        planted.append((rule, release[at]))
        release[at].update({key.replace("_", " "): value for key, value in changes.items()})

    def us_date(iso: str) -> str:
        year, month, day = iso.split("-")
        return f"{int(month)}/{int(day)}/{year}"

    # The easy ones, where there is only one right answer.
    dashes = "{0}-{1}-{2}-{3}"
    whole("code-style", "EP", "ISRC", lambda c: dashes.format(c[:2], c[2:5], c[5:7], c[7:]))
    whole("genre-unknown", "Album", "Genre", str.lower)
    whole("genre-unknown", "Single", "Genre", str.upper)
    whole("explicit-format", "EP", "Explicit", lambda v: {"Yes": "Y", "No": "N"}[v])
    whole("rights-format", "Single", "P Line", lambda v: f"℗ {v}")
    whole("rights-format", "EP", "C Line", lambda v: f"(C) {v}")
    whole("spaces", "Single", "Title", lambda v: f"{v} ")
    late = [n for n in untouched if int(releases[n][0]["Release Date"][-2:]) > 12]
    for name in late[:4]:
        untouched.remove(name)
        for row in releases[name]:
            row["Release Date"] = us_date(row["Release Date"])
        planted.append(("date-format", releases[name][0]))

    album = pick("Album", "The Porch Lights")
    song("artist-style", album, 1, Artist="THE PORCH LIGHTS")
    song("title-feat", album, 3, Title=f"{album[3]['Title']} (feat. Nora Vale)")
    song("title-version", album, 5, Title=f"{album[5]['Title']} (Live)", ISRC="USS1Z2590001")
    song("isrc-format", album, 7, ISRC=album[7]["ISRC"].replace("0", "O", 1))
    jazz = pick("Album", "Café Lumen")
    for at in (0, 1, 2):
        song("garbled", jazz, at, Artist="CafÃ© Lumen")
    song("garbled", jazz, 4, Songwriters="AndrÃ© Laurent")
    dance = pick("EP", "DJ Sundown")
    song("title-feat", dance, 0, Title=f"{dance[0]['Title']} ft. Cole Rivers")
    song(
        "title-version", dance, 1, Title=f"{dance[1]['Title']} - Extended Mix", ISRC="USS1Z2590002"
    )
    song("title-banned", dance, 2, Title=f"{dance[2]['Title']} (Original Mix)")
    single = pick("Single", "Cole Rivers")
    song("title-banned", single, 0, Title=f"{single[0]['Title']} (Explicit)", Explicit="Yes")
    single = pick("Single", "DJ Sundown")
    song("artist-style", single, 0, Artist="Dj Sundown")

    # The ones a person has to look at.
    album = pick("Album", "Wild Acre")
    song("isrc-missing", album, 2, ISRC="")
    song("isrc-missing", album, 6, ISRC="")
    song("writers-missing", album, 4, Songwriters="")
    song("writers-short", album, 8, Songwriters="Dean")
    song("splits-total", album, 0, Songwriters="Dean Foster 50%; Kelly Marsh 40%")
    album = pick("Album", "Night Ferry")
    song("placeholder", album, 6, Title="Track 7")
    song("isrc-shared", album, 3, ISRC=album[1]["ISRC"])
    song("length-short", album, 0, Length="0:24")
    song("release-mixed", album, 5, Release_Date=f"{int(album[5]['Release Date'][:4]) - 1}-12-01")
    album = pick("Album", "June Harper")
    twice = next(i for i, row in enumerate(album) if row["ISRC"][5:7] != row["Release Date"][2:4])
    song("isrc-split", album, twice, ISRC="USS1Z2590003")
    song("explicit-missing", album, (twice + 2) % len(album), Explicit="")
    song("artist-typo", album, (twice + 4) % len(album), Artist="June Harpr")
    ep = pick("EP", "Tin Lanterns")
    planted.append(("track-order", ep[2]))
    rows.remove(ep.pop(1))
    single = pick("Single", "Harbor Kids")
    song("artist-combined", single, 0, Artist="Harbor Kids & Nora Vale")
    single = pick("Single", "Nora Vale")
    song("title-case", single, 0, Title=single[0]["Title"].lower())
    whole("upc-format", "Single", "UPC", lambda v: v[:-2] + v[-1] + v[-2])
    whole("upc-format", "Single", "UPC", lambda v: v[:5] + v[6:])  # a number left out
    whole("upc-missing", "Single", "UPC", lambda v: "")
    whole("writers-missing", "Single", "Songwriters", lambda v: "")
    whole("date-format", "EP", "Release Date", lambda v: f"4/3/{v[:4]}")
    whole("type-mismatch", "EP", "Type", lambda v: "Album")
    return [(rule, song["Title"]) for rule, song in planted]


def write(folder: Path) -> Planted:
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    rows = build(rng)
    _save(folder / "clean.csv", rows)
    planted = plant(rng, rows)
    _save(folder / "catalog.csv", rows)
    return planted


def _save(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "sample")
    print(f"Wrote {target}/catalog.csv with {len(write(target))} mistakes planted in it")
