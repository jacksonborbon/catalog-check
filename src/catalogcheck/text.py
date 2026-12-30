"""Small text helpers. page/checks.js has the same ones, and the tests compare the results."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

SMALL_WORDS = frozenset("a an and as at but by for from in nor of on or the to vs with".split())

# How Windows-1252 numbers the characters it moved. Everything else below 256 keeps its number.
WINDOWS = {
    char: 0x80 + index
    for index, char in enumerate("€\x81‚ƒ„…†‡ˆ‰Š‹Œ\x8dŽ\x8f\x90‘’“”•\u2013\u2014˜™š›œ\x9džŸ")
}


def clean(text: str) -> str:
    """Drop the spaces around a value, and any doubles inside it."""
    return " ".join(text.split())


def skeleton(text: str) -> str:
    """Just the letters and numbers, so two ways of writing one name compare as equal."""
    # NFKD splits é into e and an accent, and the accent is dropped with the punctuation.
    return "".join(filter(str.isalnum, unicodedata.normalize("NFKD", text))).lower()


def ungarble(text: str) -> str | None:
    """Undo text that was saved as UTF-8 and opened as something else ("BeyoncÃ©")."""
    if text.isascii():
        return None
    data = bytearray()
    for char in text:
        number = WINDOWS.get(char, ord(char))
        if number > 255:
            return None
        data.append(number)
    try:
        fixed = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return fixed if fixed != text else None


def title_case(text: str) -> str:
    words = text.lower().split(" ")
    last = len(words) - 1
    return " ".join(
        word if word in SMALL_WORDS and 0 < index < last else _capital(word)
        for index, word in enumerate(words)
    )


def _capital(word: str) -> str:
    """Capitalize the first letter, past any opening bracket or quote."""
    for index, char in enumerate(word):
        if char.isalpha():
            return word[:index] + char.upper() + word[index + 1 :]
    return word


def distance(one: str, two: str, limit: int) -> int:
    """How many letters differ, giving up once it passes the limit."""
    if abs(len(one) - len(two)) > limit:
        return limit + 1
    previous = list(range(len(two) + 1))
    for i, a in enumerate(one, start=1):
        current = [i]
        for j, b in enumerate(two, start=1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (a != b)))
        previous = current
    return min(previous[-1], limit + 1)


def listed(words: Sequence[str]) -> str:
    if len(words) < 3:
        return " and ".join(words)
    return f"{', '.join(words[:-1])}, and {words[-1]}"
