"""ISRCs, barcodes, dates and lengths."""

from __future__ import annotations

import re
from datetime import date

ISRC = re.compile(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}")
MONTHS = (
    "january february march april may june july august september october november december"
).split()


def tidy_isrc(text: str) -> str:
    """Take off what people add to make a code easier to read."""
    code = re.sub(r"[\s\-_.]", "", text.upper())
    return code[4:] if len(code) == 16 and code.startswith("ISRC") else code


def is_isrc(code: str) -> bool:
    return bool(ISRC.fullmatch(code)) and not code.endswith("0000000")


def repair_isrc(code: str) -> str | None:
    """Swap look-alike characters, where the position allows only a letter or only a number."""
    if len(code) != 12:
        return None
    letters = code[:2].replace("0", "O").replace("1", "I")
    numbers = code[5:].replace("O", "0").replace("I", "1").replace("L", "1")
    fixed = letters + code[2:5] + numbers
    return fixed if fixed != code and is_isrc(fixed) else None


def tidy_upc(text: str) -> str:
    return re.sub(r"[\s\-']", "", text)


def check_digit(digits: str) -> int:
    """The last digit of a barcode, worked out from the ones before it (GS1 mod 10)."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits)))
    return -total % 10


def is_upc(code: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{12,13}", code)) and check_digit(code[:-1]) == int(code[-1])


def read_length(text: str) -> int | None:
    """Seconds in "3:45" or "1:02:03"."""
    if not re.fullmatch(r"([0-9]{1,2}:)?[0-9]{1,2}:[0-9]{2}", text):
        return None
    parts = [int(part) for part in text.split(":")]
    if any(part > 59 for part in parts[1:]):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds


def write_length(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, left = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{left:02}" if hours else f"{minutes}:{left:02}"


def make_date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def is_date(text: str) -> bool:
    match = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text)
    return bool(match) and make_date(*map(int, match.groups())) is not None


def read_date(text: str) -> list[str]:
    """Every date a value could mean. One answer is certain, two is a guess, none is a dead end."""
    text = text.lower().replace(",", " ")
    if match := re.fullmatch(r"([0-9]{4})[-/. ]([0-9]{1,2})[-/. ]([0-9]{1,2})", text):
        found = [make_date(*map(int, match.groups()))]
    elif match := re.fullmatch(r"([0-9]{1,2})[-/. ]([0-9]{1,2})[-/. ]([0-9]{4})", text):
        one, two, year = map(int, match.groups())
        found = [make_date(year, one, two), make_date(year, two, one)]
    elif match := re.fullmatch(r"([0-9]{1,2})[-/. ]([0-9]{1,2})[-/. ]([0-9]{2})", text):
        one, two, three = map(int, match.groups())
        year = _full_year(three)
        found = [make_date(year, one, two), make_date(year, two, one)]
        if len(match[1]) == 2:  # 25/03/14 could start with the year
            found.append(make_date(_full_year(one), two, three))
    else:
        words = re.sub(r"([0-9])(st|nd|rd|th)\b", r"\1", text).split()
        words = [word.rstrip(".") for word in words]
        month = next(
            (
                n
                for n, name in enumerate(MONTHS, start=1)
                for w in words
                if len(w) >= 3 and name.startswith(w)
            ),
            0,
        )
        numbers = [int(w) for w in words if re.fullmatch(r"[0-9]+", w)]
        if len(words) != 3 or not month or len(numbers) != 2:
            return []
        day, year = sorted(numbers) if max(numbers) > 99 else numbers
        found = [make_date(year if year > 99 else _full_year(year), month, day)]
    return list(dict.fromkeys(value for value in found if value))


def _full_year(short: int) -> int:
    return short + (2000 if short < 70 else 1900)


def say_date(iso: str) -> str:
    year, month, day = map(int, iso.split("-"))
    return f"{MONTHS[month - 1].capitalize()} {day}, {year}"
