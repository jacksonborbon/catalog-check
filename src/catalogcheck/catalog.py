"""Read and write a catalog: a spreadsheet with one row per song."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from catalogcheck.sheets import SheetError, read, write
from catalogcheck.text import clean, skeleton

# Every field the checks know, with the names other spreadsheets use for it. Capitals, spaces
# and punctuation are ignored, so "P-Line" and "p_line" both match "p line".
FIELDS = {
    "release": (
        ("release", "release title", "release name", "album", "album title", "album name")
        + ("product", "product title", "product name")
    ),
    "upc": (
        ("upc", "ean", "upc/ean", "ean/upc", "upc code", "barcode", "release upc")
        + ("product upc", "gtin", "icpn")
    ),
    "release_artist": ("release artist", "release artist name", "album artist", "product artist"),
    "release_date": ("release date", "digital release date", "street date", "live date"),
    "original_date": ("original release date", "original date", "first release date"),
    "type": ("type", "release type", "product type", "format"),
    "label": ("label", "label name", "record label", "release label", "imprint"),
    "p_line": ("p line", "p copyright", "phonographic copyright", "(p)"),
    "c_line": ("c line", "c copyright", "copyright", "(c)"),
    "genre": ("genre", "primary genre", "main genre"),
    "disc": ("disc", "disc number", "disc no", "volume", "volume number"),
    "track": ("track", "track number", "track no", "track num", "number", "position"),
    "title": (
        ("title", "track title", "track name", "song", "song title", "song name")
        + ("recording title", "recording name")
    ),
    "version": (
        ("version", "track version", "title version", "recording version", "version title")
        + ("mix", "mix name", "subtitle")
    ),
    "artist": (
        ("artist", "artists", "artist name", "track artist", "track artists", "main artist")
        + ("main artists", "primary artist", "primary artists", "recording artist")
        + ("display artist", "performer")
    ),
    "featured": (
        ("featured artists", "featured artist", "featuring", "features", "feat")
        + ("featured", "guest artist")
    ),
    "isrc": ("isrc", "isrc code", "track isrc", "recording isrc"),
    "length": (
        ("length", "track length", "duration", "track duration", "recording duration")
        + ("time", "running time")
    ),
    "explicit": (
        "explicit",
        "explicit content",
        "explicit lyrics",
        "parental advisory",
        "advisory",
    ),
    "language": ("language", "audio language", "lyrics language", "track language"),
    "writers": (
        ("songwriters", "songwriter", "writers", "writer", "composers", "composer")
        + ("writer names", "composer names", "written by")
    ),
}
# These belong to the whole release, so the same value repeats on each of its songs.
RELEASE_FIELDS = (
    "release",
    "upc",
    "release_artist",
    "release_date",
    "original_date",
    "type",
    "label",
    "p_line",
    "c_line",
    "genre",
)

HEADER_WITHIN = 10  # how many rows down the column names can start


class CatalogError(Exception):
    """A file that cannot be read as a catalog."""


@dataclass
class Catalog:
    header: list[str]  # the columns as they were in the file
    columns: dict[str, int]  # which column holds each known field
    cells: list[list[str]]  # every row, including columns the checks ignore
    numbers: list[int]  # the row each song was on, counting the way a spreadsheet does

    @property
    def rows(self) -> range:
        return range(len(self.cells))

    def has(self, name: str) -> bool:
        return name in self.columns

    def raw(self, row: int, name: str) -> str:
        """The value as typed. Fields the file does not have read as blank."""
        return self.cells[row][self.columns[name]] if name in self.columns else ""

    def get(self, row: int, name: str) -> str:
        return clean(self.raw(row, name))

    def main_artist(self, row: int) -> str:
        """Whose song it is. Some files only name the artist for the whole release."""
        names = split(self.raw(row, "artist")) or split(self.raw(row, "release_artist"))
        return names[0] if names else ""

    def set(self, row: int, name: str, value: str) -> None:
        if name not in self.columns:  # a fix can need a column the file never had
            self.columns[name] = len(self.header)
            self.header.append(FIELDS[name][0].capitalize())
            for cells in self.cells:
                cells.append("")
        self.cells[row][self.columns[name]] = value

    def unknown(self) -> list[str]:
        """Columns that were not recognized. They are kept, but nothing checks them."""
        known = set(self.columns.values())
        return [name for i, name in enumerate(self.header) if i not in known and clean(name)]

    def releases(self) -> list[list[int]]:
        """Rows grouped by release, in the order they appear.

        Two rows go together if the title matches along with the artist or the barcode, so a
        typo in one of those does not split an album in half.
        """
        releases: list[list[int]] = []
        known: dict[tuple, list[int]] = {}
        for row in self.rows:
            title = skeleton(self.get(row, "release"))
            artist = skeleton(self.get(row, "release_artist"))
            barcode = skeleton(self.get(row, "upc"))
            keys = [(title, "artist", artist)] if title else []
            if barcode:
                keys.append((title, "upc", barcode))
            release = next((known[key] for key in keys if key in known), None)
            if release is None:
                release = []
                releases.append(release)
            release.append(row)
            for key in keys:
                known.setdefault(key, release)
        return releases

    def units(self, name: str) -> Iterator[tuple[tuple[int, ...], str]]:
        """Each value to check, with the rows it covers.

        A song's own fields give one unit per row. A release's fields give one unit per
        value, so a mistake on a 12-song album is reported once and fixed everywhere.
        """
        if not self.has(name):
            return
        if name not in RELEASE_FIELDS:
            for row in self.rows:
                yield (row,), self.raw(row, name)
            return
        for release in self.releases():
            values: dict[str, list[int]] = {}
            for row in release:
                values.setdefault(self.raw(row, name), []).append(row)
            for value, rows in values.items():
                yield tuple(rows), value


def split(value: str) -> list[str]:
    """Several names in one cell are separated by semicolons."""
    return [name for name in map(clean, value.replace("|", ";").split(";")) if name]


def join(names: Iterable[str]) -> str:
    return "; ".join(names)


def load(path: Path | str, picks: Mapping[str, str] | None = None) -> Catalog:
    """Open a CSV or an Excel file. Picks say what a column is, if its name is unusual."""
    data = Path(path).read_bytes()
    if data.startswith(b"PK"):
        try:
            sheets = read(data)
        except SheetError as error:
            raise CatalogError(f"{path} {error}") from error
        return from_sheets(sheets, str(path), picks)
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise CatalogError(f"{path} is an older or locked Excel file. Save it as .xlsx first")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CatalogError(f"{path} is not UTF-8 text. Use the Excel file instead") from error
    return parse(text, str(path), picks)


def parse(text: str, name: str = "the file", picks: Mapping[str, str] | None = None) -> Catalog:
    first_line = text.lstrip().partition("\n")[0]
    delimiter = max(",;\t", key=first_line.count)  # some countries' spreadsheets use semicolons
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error as error:
        raise CatalogError(f"{name} is not a CSV ({error})") from error
    return from_sheets([rows], name, picks)


def from_sheets(
    sheets: Sequence[list[list[str]]], name: str, picks: Mapping[str, str] | None = None
) -> Catalog:
    """The first sheet that has a catalog in it."""
    sheets = [rows for rows in sheets if any(any(map(clean, row)) for row in rows)]
    if not sheets:
        raise CatalogError(f"{name} is empty")
    for rows in sheets:
        found = _header(rows, picks or {})
        if found:
            start, columns = found
            break
    else:
        raise CatalogError(f"{name} needs a Title column, and an ISRC, Artist or Release column")
    header = list(rows[start])
    songs = [i for i in range(start + 1, len(rows)) if any(map(clean, rows[i]))]
    if not songs:
        raise CatalogError(f"{name} has no songs in it")
    width = len(header)
    cells = [(rows[i] + [""] * width)[:width] for i in songs]
    return Catalog(header, columns, cells, [i + 1 for i in songs])


def _header(rows: list[list[str]], picks: Mapping[str, str]) -> tuple[int, dict[str, int]] | None:
    """Find the row with the column names. Some sheets have a title or a logo above it."""
    for index, row in enumerate(rows[:HEADER_WITHIN]):
        columns = match_columns(row, picks)
        if "title" in columns and {"isrc", "artist", "release"} & set(columns):
            return index, columns
    return None


def match_columns(header: Sequence[str], picks: Mapping[str, str]) -> dict[str, int]:
    known = {_plain(alias): key for key, aliases in FIELDS.items() for alias in aliases}
    chosen = {_plain(title): key for title, key in picks.items()}
    columns: dict[str, int] = {}
    for names in (chosen, known):  # what somebody picked comes first
        for index, title in enumerate(header):
            key = names.get(_plain(title))
            taken = index in columns.values() or _plain(title) in chosen and names is known
            if key and key not in columns and not taken:
                columns[key] = index
    return columns


def _plain(title: str) -> str:
    """A column name without its symbols. "℗ Line" and "(P) Line" come out as "pline"."""
    return skeleton(title.replace("℗", "p").replace("©", "c").replace("#", "number"))


def save(catalog: Catalog, path: Path | str, changes: list[list[str]] | None = None) -> None:
    """Save a CSV, or an Excel file with the changes on a second sheet."""
    rows = [catalog.header, *catalog.cells]
    if Path(path).suffix.lower() == ".xlsx":
        sheets = [("Catalog", rows)] + ([("Changes", changes)] if changes else [])
        Path(path).write_bytes(write(sheets))
        return
    # The "-sig" tells Excel the file is UTF-8. Without it, Beyoncé opens as BeyoncÃ©.
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows(rows)
