"""Every check. Each one looks at the catalog and yields the problems it finds.

A problem can come with a suggestion. If the answer is certain (a dropped zero, a stray
space) it is marked safe, and `fix` applies it. Anything a person should decide is not.
page/checks.js runs the same checks in the browser, and the tests hold the two together.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from importlib.resources import files

from catalogcheck import codes
from catalogcheck.catalog import Catalog, join, split
from catalogcheck.text import clean, distance, skeleton, title_case, ungarble

RULES = json.loads((files("catalogcheck") / "rules.json").read_text("utf-8"))
LEVEL = {rule["id"]: rule["level"] for rule in RULES}
_ORDER = {rule["id"]: index for index, rule in enumerate(RULES)}

SAME_LENGTH = 10  # seconds. Past this, the ISRC rules treat it as a different recording.
MANY = 3  # a name used this many times more than a near match is probably the right one

TEXT_FIELDS = (
    "release release_artist type label p_line c_line genre "
    "title version artist featured language writers"
).split()
EXPECTED = "isrc upc writers release_date p_line c_line genre explicit language".split()
NAME_FIELDS = ("release_artist", "artist", "featured")
FIELD_NAMES = {
    "release": "release title",
    "release_artist": "release artist",
    "title": "song title",
    "artist": "artist",
}

FEAT = r"(?:feat\.?|ft\.?|featuring)"
FEAT_IN_BRACKETS = re.compile(rf"\s*[(\[]\s*{FEAT}\s+([^)\]]+?)\s*[)\]]", re.I)
FEAT_AT_END = re.compile(rf"\s+{FEAT}\s+([^()\[\]]+?)(?=\s*[(\[]|\s-\s|$)", re.I)
ENDING = re.compile(r"^(.+)\s*(?:[(\[]\s*([^()\[\]]+?)\s*[)\]]|\s-\s(.+))$")
VERSION = re.compile(
    r"^(?:live|live (?:at|in|from|on) .+|(?:.+ )?(?:remix|mix|edit|version|demo|instrumental|"
    r"acoustic|unplugged|remaster|remastered)|remastered [0-9]{4})$",
    re.I,
)
BANNED = frozenset(
    {
        "explicit",
        "explicit version",
        "clean",
        "clean version",
        "exclusive",
        "album version",
        "original mix",
        "full version",
        "digital single",
        "official music video",
        "lossless",
        "atmos",
        "dolby atmos",
    }
)
FILLER = frozenset({"tbd", "tba", "n/a", "???", "unknown", "unknown artist", "untitled track"})
# "Song" is left out because Song 2 is a real song.
NUMBERED = re.compile(r"^(?:track|title|untitled)\s*#?\s*[0-9]+$", re.I)
ONE_NAME = frozenset({"traditional", "trad."})  # credits that are complete as they are
SHARE = re.compile(r"\s*[(\[]?\s*([0-9]{1,3}(?:\.[0-9]+)?)\s*%\s*[)\]]?$")
SYMBOL = re.compile(r"^(?:℗|©|\((?:p|c)\)|copyright)\s*", re.I)

GENRES = (
    "Alternative",
    "Ambient",
    "Blues",
    "Children's Music",
    "Christian & Gospel",
    "Classical",
    "Comedy",
    "Country",
    "Dance",
    "Easy Listening",
    "Electronic",
    "Folk",
    "Hip-Hop/Rap",
    "Holiday",
    "Indie",
    "Jazz",
    "Latin",
    "Metal",
    "New Age",
    "Pop",
    "Punk",
    "R&B/Soul",
    "Reggae",
    "Rock",
    "Singer/Songwriter",
    "Soundtrack",
    "Spoken Word",
    "World",
)
OTHER_GENRES = {
    "hiphop": "Hip-Hop/Rap",
    "rap": "Hip-Hop/Rap",
    "rnb": "R&B/Soul",
    "rb": "R&B/Soul",
    "soul": "R&B/Soul",
    "altrock": "Alternative",
    "alternativerock": "Alternative",
    "electronica": "Electronic",
    "edm": "Dance",
    "indierock": "Indie",
    "indiepop": "Indie",
    "singersongwriter": "Singer/Songwriter",
    "gospel": "Christian & Gospel",
    "christian": "Christian & Gospel",
    "kids": "Children's Music",
    "childrens": "Children's Music",
}
TYPES = ("", "single", "ep", "album")  # words like Compilation are left alone
EXPLICIT = ("Yes", "No", "Clean")
OTHER_EXPLICIT = {
    "y": "Yes",
    "true": "Yes",
    "1": "Yes",
    "explicit": "Yes",
    "e": "Yes",
    "n": "No",
    "false": "No",
    "0": "No",
    "not explicit": "No",
    "none": "No",
}


@dataclass(frozen=True)
class Problem:
    rule: str
    rows: tuple[int, ...]
    field: str
    value: str
    message: str
    changes: dict[str, str] = field(default_factory=dict)  # new value for each field, if known
    safe: bool = False  # True if the change needs nobody's judgment

    @property
    def level(self) -> str:
        return LEVEL[self.rule]


def check(catalog: Catalog) -> list[Problem]:
    """Every problem in the catalog, in the order of the rules and then the file."""
    found = [problem for part in CHECKS for problem in part(catalog)]
    return sorted(found, key=lambda p: (_ORDER[p.rule], p.rows[0]))


def not_checked(catalog: Catalog) -> list[str]:
    """Fields the file has no column for, so their checks were skipped."""
    return [name for name in EXPECTED if not catalog.has(name)]


@dataclass(frozen=True)
class Release:
    rows: tuple[int, ...]
    status: str  # "ready", "look" if there are only warnings, or "fix" if anything blocks it


def standing(catalog: Catalog, problems: Iterable[Problem]) -> list[Release]:
    """Where each release stands, in the order of the file."""
    levels: dict[int, set[str]] = {}
    for problem in problems:
        for row in problem.rows:
            levels.setdefault(row, set()).add(problem.level)
    releases = []
    for rows in catalog.releases():
        found = set().union(*(levels.get(row, ()) for row in rows))
        status = "fix" if "error" in found else "look" if found else "ready"
        releases.append(Release(tuple(rows), status))
    return releases


# Codes


def _isrc(catalog: Catalog) -> Iterator[Problem]:
    for rows, value in catalog.units("isrc"):
        if not clean(value):
            message = "If it's a new recording, your distributor can assign one."
            yield Problem("isrc-missing", rows, "isrc", value, message)
            continue
        code = codes.tidy_isrc(value)
        if codes.is_isrc(code):
            if code != value:
                changes = {"isrc": code}
                yield Problem("code-style", rows, "isrc", value, f"It's {code}.", changes, True)
            continue
        fixed = codes.repair_isrc(code)
        if fixed:
            where = "number" if fixed[5:] != code[5:] else "letter"
            typed = "letter" if where == "number" else "number"
            message = f"There's a {typed} where a {where} goes."
            yield Problem("isrc-format", rows, "isrc", value, message, {"isrc": fixed}, True)
        elif len(code) != 12:
            message = f"It has {len(code)} characters instead of 12."
            yield Problem("isrc-format", rows, "isrc", value, message)
        elif code.endswith("0000000"):
            yield Problem("isrc-format", rows, "isrc", value, "This is filler, not a real code.")
        else:
            message = "The letters and numbers are in the wrong places."
            yield Problem("isrc-format", rows, "isrc", value, message)


def _good_isrc(catalog: Catalog, row: int) -> str:
    code = codes.tidy_isrc(catalog.raw(row, "isrc"))
    return code if codes.is_isrc(code) else ""


def _recording(catalog: Catalog, row: int) -> tuple[str, str, str]:
    """What makes two rows the same recording, however the title was typed."""
    title = _without_feat(catalog.get(row, "title"))[0]
    version = catalog.get(row, "version")
    censored = "clean" in (version.lower(), catalog.get(row, "explicit").lower())
    while True:
        base, ending = _ending(title)
        censored = censored or ending.lower() in ("clean", "clean version")
        if VERSION.match(ending):
            version = version or ending
        elif ending.lower() not in BANNED:
            break
        title = base
    if version.lower() in BANNED:
        version = ""
    artist = FEAT_AT_END.sub("", catalog.main_artist(row))
    kind = skeleton(version) + ("/clean" if censored else "")  # a clean edit has its own code
    return skeleton(title), kind, skeleton(artist)


def _same_recording(one: tuple[str, str, str], two: tuple[str, str, str]) -> bool:
    """Same song and version. The artist can be off by a typo or an extra name."""
    if one[:2] != two[:2]:
        return False
    a, b = one[2].removeprefix("the"), two[2].removeprefix("the")
    return a.startswith(b) or b.startswith(a) or distance(a, b, 2) <= 2


def _isrc_shared(catalog: Catalog) -> Iterator[Problem]:
    by_code: dict[str, list[int]] = {}
    for row in catalog.rows:
        code = _good_isrc(catalog, row)
        if code:
            by_code.setdefault(code, []).append(row)
    for rows in by_code.values():
        if len(rows) < 2:
            continue
        # The song that came out with it first most likely owns it, so the others are wrong.
        names = {row: _recording(catalog, row) for row in rows}
        owner = min(rows, key=lambda r: (_known_date(catalog, r, "release_date") or "9999", r))
        for row in rows:
            if _same_recording(names[owner], names[row]):
                continue
            message = f"It's also on {_song(catalog, owner)}{_and_first(catalog, owner, row)}"
            yield Problem("isrc-shared", (row,), "isrc", catalog.raw(row, "isrc"), message)


def _isrc_split(catalog: Catalog) -> Iterator[Problem]:
    recordings: dict[tuple, list[int]] = {}
    for row in catalog.rows:
        key = _recording(catalog, row)
        if key[0] and key[2] and _good_isrc(catalog, row):
            recordings.setdefault(key, []).append(row)
    for rows in recordings.values():
        # The code from the first time it came out is the one to keep.
        first = min(rows, key=lambda r: (_known_date(catalog, r, "release_date") or "9999", r))
        code = _good_isrc(catalog, first)
        length = codes.read_length(catalog.get(first, "length"))
        for row in rows:
            other = codes.read_length(catalog.get(row, "length"))
            differs = length and other and abs(length - other) > SAME_LENGTH
            if _good_isrc(catalog, row) == code or differs:
                continue
            where = catalog.get(first, "release") or "another release"
            message = f"It's {code} on {where}{_and_first(catalog, first, row)}"
            value = catalog.raw(row, "isrc")
            yield Problem("isrc-split", (row,), "isrc", value, message, {"isrc": code})


def _and_first(catalog: Catalog, first: int, row: int) -> str:
    """The end of a sentence about another song, with why that one gets to keep its code."""
    one, two = (_known_date(catalog, r, "release_date") for r in (first, row))
    return ", which came out first." if one and two and one < two else "."


def _upc(catalog: Catalog) -> Iterator[Problem]:
    for rows, value in catalog.units("upc"):
        if not clean(value):
            yield Problem("upc-missing", rows, "upc", value, "Your distributor can assign one.")
            continue
        code = codes.tidy_upc(value)
        if codes.is_upc(code):
            if code != value:
                changes = {"upc": code}
                yield Problem("code-style", rows, "upc", value, f"It's {code}.", changes, True)
        elif re.fullmatch(r"[0-9](\.[0-9]+)?[eE]\+?[0-9]+", code):
            message = (
                "Excel rounded it to save this CSV. Check the Excel file and you'll get all of it."
            )
            yield Problem("upc-format", rows, "upc", value, message)
        elif not re.fullmatch(r"[0-9]+", code):
            yield Problem("upc-format", rows, "upc", value, "It should only have numbers.")
        elif len(code) == 11 and codes.is_upc("0" + code):
            message = "Excel dropped the zero at the front."
            yield Problem("upc-format", rows, "upc", value, message, {"upc": "0" + code}, True)
        elif len(code) in (12, 13):
            digit = codes.check_digit(code[:-1])
            message = f"The last number should be {digit} if the others are right."
            yield Problem("upc-format", rows, "upc", value, message)
        else:
            message = f"It has {len(code)} numbers instead of 12 or 13."
            yield Problem("upc-format", rows, "upc", value, message)


def _good_upc(catalog: Catalog, row: int) -> str:
    code = codes.tidy_upc(catalog.raw(row, "upc"))
    return code if codes.is_upc(code) else ""


def _upc_across(catalog: Catalog) -> Iterator[Problem]:
    releases = catalog.releases()
    users: dict[str, list[int]] = {}
    for index, release in enumerate(releases):
        if not catalog.get(release[0], "release"):
            continue
        counts = Counter(code for row in release if (code := _good_upc(catalog, row)))
        for code in counts:
            users.setdefault(code, []).append(index)
        if len(counts) < 2:
            continue
        ranked = counts.most_common(2)
        most = ranked[0][0] if ranked[0][1] > ranked[1][1] else ""
        for code in counts:
            if code == most:
                continue
            rows = tuple(row for row in release if _good_upc(catalog, row) == code)
            message = f"The rest of it has {most}." if most else "Its songs are split between two."
            changes = {"upc": most} if most else {}
            yield Problem("upc-mixed", rows, "upc", catalog.raw(rows[0], "upc"), message, changes)
    for code, indexes in users.items():
        firsts = [releases[index][0] for index in indexes]
        owner = min(firsts, key=lambda r: (_known_date(catalog, r, "release_date") or "9999", r))
        for index in indexes:
            first = releases[index][0]
            if first == owner:
                continue
            rows = tuple(row for row in releases[index] if _good_upc(catalog, row) == code)
            also = catalog.get(owner, "release")
            message = f"It's also on {also}{_and_first(catalog, owner, first)}"
            yield Problem("upc-shared", rows, "upc", catalog.raw(rows[0], "upc"), message)


# Names and titles


def _names(catalog: Catalog) -> Iterator[Problem]:
    for name, label in FIELD_NAMES.items():
        for rows, value in catalog.units(name):
            if clean(value):
                continue
            changes = {}
            if name == "artist" and catalog.get(rows[0], "release_artist"):
                changes = {"artist": catalog.get(rows[0], "release_artist")}
            message = f"There's no {label}."
            yield Problem("missing-name", rows, name, value, message, changes)

    for name in ("release", "release_artist", "title", "artist", "label", "writers"):
        for rows, value in catalog.units(name):
            text = clean(value)
            numbered = name in ("release", "title") and NUMBERED.match(text)
            if text.lower() in FILLER or numbered:
                message = "This was never filled in."
                yield Problem("placeholder", rows, name, value, message)

    for name in TEXT_FIELDS:
        for rows, value in catalog.units(name):
            fixed = ungarble(value)
            if fixed is not None:
                message = f'It should read "{clean(fixed)}".'
                yield Problem("garbled", rows, name, value, message, {name: fixed}, True)
            elif clean(value) and clean(value) != value:
                message = "There's a space that shouldn't be there."
                yield Problem("spaces", rows, name, value, message, {name: clean(value)}, True)


def _without_feat(title: str) -> tuple[str, str]:
    """A title without its featured artist, and who that was."""
    for pattern in (FEAT_IN_BRACKETS, FEAT_AT_END):
        match = pattern.search(title)
        if match and clean(title[: match.start()]):
            return clean(title[: match.start()] + title[match.end() :]), clean(match[1])
    return title, ""


def _ending(title: str) -> tuple[str, str]:
    """Split "Song (Live)" or "Song - Live" into the song and its ending."""
    match = ENDING.match(title)
    return (clean(match[1]), clean(match[2] or match[3])) if match else (title, "")


def _titles(catalog: Catalog) -> Iterator[Problem]:
    artists = {
        skeleton(artist)
        for name in ("release_artist", "artist")
        for _, value in catalog.units(name)
        for artist in split(value)
    }
    for name in ("release", "title"):
        for rows, value in catalog.units(name):
            title = clean(value)
            if _without_feat(title)[1]:
                yield _feat(catalog, rows, name, value, artists)
                continue
            base, ending = _ending(title)
            if ending.lower() in BANNED:
                changes = {name: base}
                word = ending.lower().split(" ")[0]
                if word in ("explicit", "clean") and name == "title":
                    if catalog.has("explicit") and not catalog.get(rows[0], "explicit"):
                        changes["explicit"] = "Yes" if word == "explicit" else "Clean"
                message = f'"{ending}" has to come out.'
                yield Problem("title-banned", rows, name, value, message, changes, True)
            elif name == "title" and ending and VERSION.match(ending):
                version = catalog.get(rows[0], "version")
                message = f'"{ending}" goes in the version field.'
                if not version or skeleton(version) == skeleton(ending):
                    changes = {"title": base} if version else {"title": base, "version": ending}
                    yield Problem("title-version", rows, name, value, message, changes, True)
                else:
                    message = f'The version field already says "{version}".'
                    yield Problem("title-version", rows, name, value, message)
            letters = [char for char in title if char.isalpha()]
            if len(letters) > 4 and (title == title.upper() or title == title.lower()):
                kind = "all caps" if title == title.upper() else "all lowercase"
                changes = {name: title_case(title)}
                yield Problem("title-case", rows, name, value, f"It's in {kind}.", changes)

    for rows, value in catalog.units("version"):
        if clean(value).lower() in BANNED:
            message = f'"{clean(value)}" has to come out.'
            yield Problem("title-banned", rows, "version", value, message, {"version": ""}, True)


def _feat(catalog, rows, name, value, artists) -> Problem:
    without, guest = _without_feat(clean(value))
    # "Leaving Ft. Worth" has no guest in it, so brackets or a known artist make it certain.
    certain = bool(FEAT_IN_BRACKETS.search(clean(value))) or skeleton(guest) in artists
    message = f"{guest} goes in the featured artist field."
    if name == "release":
        return Problem("title-feat", rows, name, value, message, {name: without}, certain)
    listed = split(catalog.raw(rows[0], "featured"))
    # "A & B" could be two guests or one band, so a person gets the last word.
    guests = [part for part in map(clean, re.split(r",|\s&\s|\sand\s", guest)) if part]
    new = [g for g in guests if skeleton(g) not in {skeleton(n) for n in listed}]
    changes = {name: without}
    if new:
        changes["featured"] = join([*listed, *new])
    return Problem("title-feat", rows, name, value, message, changes, certain and len(guests) == 1)


def _artists(catalog: Catalog) -> Iterator[Problem]:
    counts: Counter[str] = Counter()
    for name in NAME_FIELDS:
        for _, value in catalog.units(name):
            if ungarble(value) is None:
                counts.update(list(dict.fromkeys(split(value))))
    spellings: dict[str, list[str]] = {}
    for artist in counts:
        spellings.setdefault(skeleton(artist), []).append(artist)
    # The spelling used most is the one to keep. A tie goes to whichever came first.
    best = {key: max(names, key=lambda n: counts[n]) for key, names in spellings.items() if key}
    totals = {key: sum(counts[n] for n in names) for key, names in spellings.items() if key}

    for name in NAME_FIELDS:
        for rows, value in catalog.units(name):
            artists = split(value)
            if ungarble(value) is not None:
                continue
            wrong = [a for a in artists if skeleton(a) in best and best[skeleton(a)] != a]
            if wrong:
                right = join(best.get(skeleton(a), a) for a in artists)
                kept = best[skeleton(wrong[0])]
                message = f"It's {kept} everywhere else."
                safe = all(counts[best[skeleton(a)]] > counts[a] for a in wrong)
                yield Problem("artist-style", rows, name, value, message, {name: right}, safe)
                continue
            for artist in artists:
                close = _close_name(skeleton(artist), totals)
                if close:
                    right = join(best[close] if a == artist else a for a in artists)
                    message = f"It's very close to {best[close]}."
                    yield Problem("artist-typo", rows, name, value, message, {name: right})
                    break

    for rows, value in catalog.units("artist"):
        artists = split(value)
        if len(artists) != 1:
            continue
        guest = FEAT_AT_END.search(artists[0])
        if guest:
            listed = split(catalog.raw(rows[0], "featured"))
            changes = {
                "artist": clean(artists[0][: guest.start()] + artists[0][guest.end() :]),
                "featured": join(dict.fromkeys([*listed, clean(guest[1])])),
            }
            message = f"{clean(guest[1])} goes in the featured artist field."
            yield Problem("artist-combined", rows, "artist", value, message, changes)
            continue
        parts = [clean(p) for p in re.split(r",|\s(?:&|and|x|vs\.?|/)\s", artists[0], flags=re.I)]
        if len(parts) > 1 and all(skeleton(part) in best for part in parts):
            changes = {"artist": join(best[skeleton(part)] for part in parts)}
            message = "These are both artists in this catalog."
            yield Problem("artist-combined", rows, "artist", value, message, changes)


def _close_name(key: str, totals: dict[str, int]) -> str | None:
    """A much more common name that is a letter or two away."""
    if len(key) < 6:
        return None
    limit = 1 if len(key) < 10 else 2
    for other, count in totals.items():
        if other == key or count < MANY * totals.get(key, 0):
            continue
        if (
            other.removeprefix("the") == key.removeprefix("the")
            or distance(key, other, limit) <= limit
        ):
            return other
    return None


# Credits


def _writer(text: str) -> tuple[str, str]:
    """A songwriter's name, and their share as it was written: "Ruth Adler (50%)"."""
    match = SHARE.search(text)
    return (clean(text[: match.start()]), text[match.start() :]) if match else (text, "")


def _writers(catalog: Catalog) -> Iterator[Problem]:
    full: dict[str, list[str]] = {}
    for row in catalog.rows:
        for writer, _ in map(_writer, split(catalog.raw(row, "writers"))):
            if " " in writer:
                names = full.setdefault(skeleton(writer.split(" ")[0]), [])
                if writer not in names:
                    names.append(writer)
    for rows, value in catalog.units("writers"):
        listed = [_writer(text) for text in split(value)]
        writers = [name for name, _ in listed]
        if not any(writers):
            message = "Ask the artist who wrote it."
            yield Problem("writers-missing", rows, "writers", value, message)
            continue
        shares = [float(SHARE.search(share)[1]) for _, share in listed if share]
        total = round(sum(shares), 2)
        if shares and len(shares) < len(listed):
            message = "Some of the writers have a share and some don't."
            yield Problem("splits-total", rows, "writers", value, message)
        elif shares and abs(total - 100) > 0.05:  # three writers at 33.33% each is fine
            message = f"They add up to {total:g}%."
            yield Problem("splits-total", rows, "writers", value, message)
        short = [w for w in writers if w and " " not in w and w.lower() not in FILLER | ONE_NAME]
        if not short:
            continue
        matches = {w: full.get(skeleton(w), []) for w in short}
        if all(len(names) == 1 for names in matches.values()):
            names = [matches[w][0] if w in matches else w for w in writers]
            full_names = zip(names, (share for _, share in listed), strict=True)
            changes = {"writers": join(name + share for name, share in full_names)}
            message = f"Probably {matches[short[0]][0]}, who's on other songs here."
            yield Problem("writers-short", rows, "writers", value, message, changes)
        else:
            message = f"{short[0]} needs a last name."
            yield Problem("writers-short", rows, "writers", value, message)


# Dates and rights


def _known_date(catalog: Catalog, row: int, name: str) -> str | None:
    value = catalog.get(row, name)
    if codes.is_date(value):
        return value
    options = codes.read_date(value)
    return options[0] if len(options) == 1 else None


def _dates(catalog: Catalog) -> Iterator[Problem]:
    for name in ("release_date", "original_date"):
        for rows, value in catalog.units(name):
            text = clean(value)
            if not text:
                if name == "release_date":
                    yield Problem("date-missing", rows, name, value, "Add the day it goes live.")
                continue
            year_only = name == "original_date" and re.fullmatch(r"(19|20)[0-9]{2}", text)
            if year_only or codes.is_date(value):
                continue
            options = codes.read_date(text)
            if codes.is_date(text):
                options = [text]
            if len(options) == 1:
                message = f"It's {codes.say_date(options[0])}."
                yield Problem("date-format", rows, name, value, message, {name: options[0]}, True)
            elif options:
                message = f"It could be {' or '.join(map(codes.say_date, options))}."
                yield Problem("date-format", rows, name, value, message)
            else:
                message = "It should be the year, month and day, like 2025-03-14."
                yield Problem("date-format", rows, name, value, message)

    for release in catalog.releases():
        if len({_known_date(catalog, row, "release_date") for row in release}) > 1:
            continue  # release-mixed has to be settled first
        for row in release:
            went_out = _known_date(catalog, row, "release_date")
            original = _known_date(catalog, row, "original_date")
            if went_out and original and original > went_out:
                message = f"The release date is {codes.say_date(went_out)}."
                value = catalog.raw(row, "original_date")
                rows = tuple(r for r in release if catalog.raw(r, "original_date") == value)
                yield Problem("date-order", rows, "original_date", value, message)
                break


def _rights(catalog: Catalog) -> Iterator[Problem]:
    for name in ("p_line", "c_line"):
        for rows, value in catalog.units(name):
            text = clean(value)
            went_out = _known_date(catalog, rows[0], "release_date")
            label = catalog.get(rows[0], "label")
            guess = {name: f"{went_out[:4]} {label}"} if went_out and label else {}
            if not text:
                message = "It's usually the year and the label."
                yield Problem("rights-missing", rows, name, value, message, guess)
                continue
            plain = SYMBOL.sub("", text)
            year = re.match(r"([0-9]{4}) \S", plain)
            if not year:
                message = "It doesn't start with a year."
                yield Problem("rights-format", rows, name, value, message, guess)
            elif went_out and year[1] > went_out[:4]:
                message = f"The year is after the release date ({went_out[:4]})."
                yield Problem("rights-format", rows, name, value, message)
            elif plain != text:
                message = "Leave the symbol off."
                yield Problem("rights-format", rows, name, value, message, {name: plain}, True)


# Details


def _details(catalog: Catalog) -> Iterator[Problem]:
    genres = {skeleton(genre): genre for genre in GENRES} | OTHER_GENRES
    for rows, value in catalog.units("genre"):
        text = clean(value)
        if not text:
            yield Problem("genre-missing", rows, "genre", value, "Pick the closest one.")
        elif text not in GENRES:
            known = genres.get(skeleton(text))
            if known:
                message = f"Stores call it {known}."
                changes = {"genre": known}
                yield Problem("genre-unknown", rows, "genre", value, message, changes, True)
            else:
                yield Problem("genre-unknown", rows, "genre", value, "Pick the closest one.")

    for rows, value in catalog.units("explicit"):
        text = clean(value)
        if not text:
            message = "Listen for anything a store would label."
            yield Problem("explicit-missing", rows, "explicit", value, message)
        elif value not in EXPLICIT:
            known = OTHER_EXPLICIT.get(text.lower()) or next(
                (word for word in EXPLICIT if word.lower() == text.lower()), None
            )
            message = f"That means {known.lower()}." if known else "Use Yes, No or Clean."
            changes = {"explicit": known} if known else {}
            yield Problem("explicit-format", rows, "explicit", value, message, changes, bool(known))

    for rows, value in catalog.units("language"):
        if not clean(value):
            message = "Use Instrumental if nobody sings."
            yield Problem("language-missing", rows, "language", value, message)

    for rows, value in catalog.units("length"):
        text = clean(value)
        if not text:
            continue
        seconds = codes.read_length(text)
        if seconds is None:
            changes = {}
            if re.fullmatch(r"[0-9]{1,2}[.;,][0-9]{2}", text) and int(text[-2:]) < 60:
                changes = {"length": f"{text[:-3]}:{text[-2:]}"}
            elif re.fullmatch(r"[0-9]{2,4}", text):
                changes = {"length": codes.write_length(int(text))}
            message = f"Probably {changes['length']}." if changes else "Check it against the audio."
            yield Problem("length-format", rows, "length", value, message, changes)
        elif seconds < 30:
            message = f"It's {seconds} seconds long."
            yield Problem("length-short", rows, "length", value, message)


def _release_mixed(catalog: Catalog) -> Iterator[Problem]:
    names = {"release": "title", "release_date": "date", "type": "type", "label": "label"}
    for release in catalog.releases():
        for name, word in names.items():
            values: dict[str, list[int]] = {}
            for row in release:
                value = catalog.get(row, name)
                if name == "release_date":
                    value = _known_date(catalog, row, name) or ""
                if value:
                    values.setdefault(value, []).append(row)
            if len(values) < 2:
                continue
            ranked = sorted(values, key=lambda v: -len(values[v]))
            clear = len(values[ranked[0]]) > len(values[ranked[1]])
            for value, rows in values.items():
                if clear and value == ranked[0]:
                    continue
                other = ranked[0] if value != ranked[0] else ranked[1]
                other = codes.say_date(other) if name == "release_date" else other
                message = f"The {word} is {other} on the rest of it."
                if not clear:
                    message = f"The {word} is {other} on some of the other songs."
                changes = {name: ranked[0]} if clear else {}
                raw = catalog.raw(rows[0], name)
                yield Problem("release-mixed", tuple(rows), name, raw, message, changes)


def _whole_releases(catalog: Catalog) -> Iterator[Problem]:
    for release in catalog.releases():
        complete = True
        if catalog.has("track"):
            numbers = {row: catalog.get(row, "track") for row in release}
            wrong = [row for row in release if not re.fullmatch(r"[0-9]{1,3}", numbers[row])]
            for row in wrong:
                complete = False
                message = "It should be a plain number."
                yield Problem("track-order", (row,), "track", catalog.raw(row, "track"), message)
            discs: dict[str, list[int]] = {}
            for row in () if wrong else release:
                discs.setdefault(catalog.get(row, "disc"), []).append(row)
            for songs in discs.values():
                expected = 1
                for row in sorted(songs, key=lambda r: (int(numbers[r]), r)):
                    number = int(numbers[row])
                    if number != expected:
                        complete = False
                        if number < expected:
                            message = f"Two songs are both track {number}."
                        elif number == expected + 1:
                            message = f"Track {expected} is missing."
                        else:
                            message = f"Tracks {expected} to {number - 1} are missing."
                        value = catalog.raw(row, "track")
                        yield Problem("track-order", (row,), "track", value, message)
                    expected = max(expected, number + 1)

        lengths = [codes.read_length(catalog.get(row, "length")) for row in release]
        value = catalog.raw(release[0], "type")
        typed = clean(value).lower()
        if not catalog.has("type") or typed not in TYPES or not complete or None in lengths:
            continue
        right = _type_of(lengths)
        if typed != right.lower():
            songs = "1 song" if len(release) == 1 else f"{len(release)} songs"
            kind = {"Single": "a single", "EP": "an EP", "Album": "an album"}[right]
            music = codes.write_length(sum(lengths))
            message = f"With {songs} and {music} of music, it's {kind}."
            rows = tuple(release)
            yield Problem("type-mismatch", rows, "type", value, message, {"type": right})


def _type_of(lengths: list[int]) -> str:
    long_song = any(length >= 600 for length in lengths)
    if len(lengths) > 6 or sum(lengths) > 1800:
        return "Album"
    return "Single" if len(lengths) < 4 and not long_song else "EP"


def _song(catalog: Catalog, row: int) -> str:
    artist = catalog.main_artist(row)
    return f'"{catalog.get(row, "title")}"' + (f" by {artist}" if artist else "")


CHECKS = (
    _isrc,
    _isrc_shared,
    _isrc_split,
    _upc,
    _upc_across,
    _release_mixed,
    _names,
    _titles,
    _artists,
    _writers,
    _dates,
    _rights,
    _details,
    _whole_releases,
)
