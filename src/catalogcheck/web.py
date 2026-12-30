"""Save a catalog and its problems as one page that works without a server.

The page checks the catalog again after every fix, and it can open other files, so the
checks also exist in JavaScript (page/checks.js). The lists they work from come from here.
"""

from __future__ import annotations

import csv
import html
import io
import json
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path

from catalogcheck import checks, codes, text
from catalogcheck.catalog import FIELDS, RELEASE_FIELDS, Catalog


def tables() -> dict:
    """Every list the checks use, so the page never has its own copy."""
    return {
        "rules": checks.RULES,
        "fields": FIELDS,
        "releaseFields": RELEASE_FIELDS,
        "textFields": checks.TEXT_FIELDS,
        "nameFields": checks.NAME_FIELDS,
        "fieldNames": checks.FIELD_NAMES,
        "expected": checks.EXPECTED,
        "banned": sorted(checks.BANNED),
        "filler": sorted(checks.FILLER),
        "oneName": sorted(checks.ONE_NAME),
        "genres": checks.GENRES,
        "otherGenres": checks.OTHER_GENRES,
        "types": checks.TYPES,
        "explicit": checks.EXPLICIT,
        "otherExplicit": checks.OTHER_EXPLICIT,
        "smallWords": sorted(text.SMALL_WORDS),
        "windows": list(text.WINDOWS.items()),
        "months": codes.MONTHS,
    }


def render(catalog: Catalog, note: str = "", back_to: str = "", skip: Sequence[str] = ()) -> str:
    """Fill in the page."""
    back = (
        f'<a id="back" class="back" href="{html.escape(back_to)}" aria-label="Back to website">'
        '<b aria-hidden="true">&larr;</b><span>Back to website</span></a>'
    )
    page = files("catalogcheck") / "page"
    sheet = io.StringIO()
    writer = csv.writer(sheet)
    writer.writerow(catalog.header)
    writer.writerows(catalog.cells)
    everything = {
        "note": note,
        "catalog": sheet.getvalue(),
        "skip": list(skip),
        "tables": tables(),
    }
    data = json.dumps(everything, ensure_ascii=False, separators=(",", ":"))
    parts = {
        "{{back}}": back if back_to else "",
        "{{style}}": (page / "style.css").read_text("utf-8"),
        "{{checks}}": (page / "checks.js").read_text("utf-8"),
        "{{sheets}}": (page / "sheets.js").read_text("utf-8"),
        "{{app}}": (page / "app.js").read_text("utf-8"),
        # A title containing "</script>" must not be able to end the data early.
        "{{data}}": data.replace("<", "\\u003c"),
    }
    # The data goes in last, so nothing inside it can be mistaken for a placeholder.
    result = (page / "index.html").read_text("utf-8")
    for placeholder, value in parts.items():
        result = result.replace(placeholder, value)
    return result


def save_page(catalog: Catalog, path: Path | str, **options) -> None:
    Path(path).write_text(render(catalog, **options), encoding="utf-8")
