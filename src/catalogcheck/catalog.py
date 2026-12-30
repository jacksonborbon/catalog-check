"""Read and write a catalog: a CSV with one row per song."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from catalogcheck.text import clean, skeleton

# Every field the checks know, with the names other spreadsheets use for it.
FIELDS = {
    "release": ("release", "release title", "album", "album title", "product title"),
    "upc": ("upc", "upc/ean", "ean", "barcode", "upc code"),
    "release_artist": ("release artist", "album artist", "primary artist", "product artist"),
    "release_date": ("release date", "digital release date", "street date"),
    "original_date": ("original release date", "original date", "first release date"),
    "type": ("type", "release type", "format", "product type"),
    "label": ("label", "label name", "record label"),
    "p_line": ("p line", "p-line", "℗ line", "phonographic copyright"),
    "c_line": ("c line", "c-line", "© line", "copyright"),
    "genre": ("genre", "primary genre", "main genre"),
    "disc": ("disc", "disc number", "disc no", "disc #", "volume"),
    "track": ("track", "track number", "track no", "track #", "sequence", "#"),
    "title": ("title", "track title", "song", "song title", "track name"),
    "version": ("version", "track version", "title version", "mix", "subtitle"),
    "artist": ("artist", "track artist", "main artist", "artists", "track artists"),
    "featured": ("featured artists", "featured artist", "featuring", "features"),
    "isrc": ("isrc", "isrc code"),
    "length": ("length", "duration", "time", "track length", "running time"),
    "explicit": ("explicit", "parental advisory", "explicit content", "advisory"),
    "language": ("language", "audio language", "lyrics language"),
    "writers": ("songwriters", "songwriter", "writers", "writer", "composers", "composer"),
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


class CatalogError(Exception):
    """A file that cannot be read as a catalog."""


@dataclass
class Catalog:
    header: list[str]  # the columns as they were in the file
    columns: dict[str, int]  # which column holds each known field
    cells: list[list[str]]  # every row, including columns the checks ignore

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

    def set(self, row: int, name: str, value: str) -> None:
        if name not in self.columns:  # a fix can need a column the file never had
            self.columns[name] = len(self.header)
            self.header.append(FIELDS[name][0].capitalize())
            for cells in self.cells:
                cells.append("")
        self.cells[row][self.columns[name]] = value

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


def load(path: Path | str) -> Catalog:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise CatalogError(f"{path} is not UTF-8 text. Save it as a UTF-8 CSV") from error
    return parse(text, str(path))


def parse(text: str, name: str = "the file") -> Catalog:
    first_line = text.lstrip().partition("\n")[0]
    delimiter = max(",;\t", key=first_line.count)  # some countries' spreadsheets use semicolons
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        rows = [row for row in reader if any(map(clean, row))]
    except csv.Error as error:
        raise CatalogError(f"{name} is not a CSV ({error})") from error
    if not rows:
        raise CatalogError(f"{name} is empty")
    header, cells = rows[0], rows[1:]
    known = {alias: key for key, aliases in FIELDS.items() for alias in aliases}
    columns: dict[str, int] = {}
    for index, title in enumerate(header):
        key = known.get(clean(title).lower().replace("_", " "))
        if key and key not in columns:
            columns[key] = index
    if "title" not in columns or not {"isrc", "artist", "release"} & set(columns):
        raise CatalogError(f"{name} needs a Title column, and an ISRC, Artist or Release column")
    if not cells:
        raise CatalogError(f"{name} has no songs in it")
    width = len(header)
    return Catalog(header, columns, [(row + [""] * width)[:width] for row in cells])


def save(catalog: Catalog, path: Path | str) -> None:
    # The "-sig" tells Excel the file is UTF-8. Without it, Beyoncé opens as BeyoncÃ©.
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(catalog.header)
        writer.writerows(catalog.cells)
