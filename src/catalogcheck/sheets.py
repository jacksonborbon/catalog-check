"""Read and write Excel files.

A CSV is only text, so Excel guesses what each value is and rounds a barcode like
614141000012 to 6.14141E+11. The Excel file still has every digit, which is why it's the
better one to check. Files saved from here mark every cell as text, so nothing gets rounded
the next time either. page/sheets.js does the same in the browser.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from xml.etree import ElementTree
from xml.sax.saxutils import escape

Rows = list[list[str]]

# Excel's own format numbers. Anything else describes itself in the file.
DATES = {*range(14, 18), 22, *range(27, 32), *range(34, 37), *range(50, 59)}
TIMES = {*range(18, 22), 32, 33, *range(45, 48)}
CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")  # XML has no way to write these


class SheetError(Exception):
    """A file that is not a readable Excel file."""


def read(data: bytes) -> list[Rows]:
    """The rows of every visible sheet, as the text a person would see."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            return list(_sheets(book))
    except (zipfile.BadZipFile, KeyError, ValueError, ElementTree.ParseError) as error:
        raise SheetError("could not be read as an Excel file") from error


def _sheets(book: zipfile.ZipFile) -> Iterator[Rows]:
    workbook = _parse(book, "xl/workbook.xml")
    targets = {
        link.get("Id"): link.get("Target", "").removeprefix("/xl/")
        for link in _parse(book, "xl/_rels/workbook.xml.rels")
    }
    names = set(book.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = [_text(item) for item in _parse(book, "xl/sharedStrings.xml")]
    kinds = _kinds(_parse(book, "xl/styles.xml")) if "xl/styles.xml" in names else []
    properties = next(_find(workbook, "workbookPr"), None)
    from_1904 = properties is not None and properties.get("date1904") in ("1", "true")

    for sheet in _find(workbook, "sheet"):
        link = next((value for key, value in sheet.attrib.items() if key.endswith("}id")), None)
        target = targets.get(link, "")
        if sheet.get("state", "visible") != "visible" or not target.startswith("worksheets/"):
            continue
        yield _rows(_parse(book, f"xl/{target}"), shared, kinds, from_1904)


def _rows(sheet, shared: list[str], kinds: list[str], from_1904: bool) -> Rows:
    rows: Rows = []
    for row in _find(sheet, "row"):
        number = int(row.get("r", len(rows) + 1))
        rows += [[] for _ in range(number - len(rows))]  # empty rows are left out of the file
        cells = rows[number - 1]
        for cell in _find(row, "c"):
            place = re.match(r"[A-Z]+", cell.get("r", ""))
            column = _column(place[0]) if place else len(cells)
            cells += [""] * (column + 1 - len(cells))
            cells[column] = _value(cell, shared, kinds, from_1904)
    return rows


def _value(cell, shared: list[str], kinds: list[str], from_1904: bool) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(_text(item) for item in _find(cell, "is"))
    value = next((item.text or "" for item in _find(cell, "v")), "")
    if kind == "s":
        return shared[int(value)] if value else ""
    if kind == "b":
        return "Yes" if value == "1" else "No"
    if kind != "n" or not value:
        return value
    number = float(value)
    style = int(cell.get("s", 0))
    shown_as = kinds[style] if style < len(kinds) else ""
    if shown_as == "date" and 0 < number < 2958466:  # the last day of 9999
        start = date(1904, 1, 1) if from_1904 else date(1899, 12, 30)
        return (start + timedelta(days=int(number))).isoformat()
    if shown_as in ("time", "minutes") and 0 <= number < 100:
        seconds = round(number * 86400)
        hours, minutes, left = seconds // 3600, seconds // 60 % 60, seconds % 60
        if shown_as == "minutes":  # 3:45 typed into Excel is stored as 3 hours, 45 minutes
            return f"{hours}:{minutes:02}"
        return f"{hours}:{minutes:02}:{left:02}" if hours else f"{minutes}:{left:02}"
    return str(int(number)) if number.is_integer() and abs(number) < 1e15 else repr(number)


def _kinds(styles) -> list[str]:
    """Whether each cell style shows a date, a time, or just a number."""
    codes = {
        int(item.get("numFmtId", 0)): item.get("formatCode", "") for item in _find(styles, "numFmt")
    }
    formats = next(_find(styles, "cellXfs"), None)
    if formats is None:
        return []
    return [
        _kind(int(item.get("numFmtId", 0)), codes)
        for item in formats
        if item.tag.endswith("}xf") or item.tag == "xf"
    ]


def _kind(number: int, codes: dict[int, str]) -> str:
    if number not in codes:
        if number in DATES:
            return "date"
        if number in (18, 20):  # these two leave the seconds off
            return "minutes"
        return "time" if number in TIMES else ""
    code = re.sub(r'"[^"]*"|\\.|_.|\*.', "", codes[number].lower())
    elapsed = re.search(r"\[(h+|m+|s+)\]", code)
    code = re.sub(r"\[[^\]]*\]", "", code)
    if re.search("[yd]", code):
        return "date"
    if elapsed or re.search("[hs]", code):
        return "time" if "s" in code or (elapsed and "s" in elapsed[0]) else "minutes"
    return ""


def _parse(book: zipfile.ZipFile, name: str):
    return ElementTree.fromstring(book.read(name))


def _find(element, name: str) -> Iterator:
    """Everything with this name inside an element, whatever its namespace."""
    return (item for item in element.iter() if item.tag == name or item.tag.endswith(f"}}{name}"))


def _text(element) -> str:
    """The words in a cell. Pronunciation guides (rPh) are not part of them."""
    parts = []
    for child in element:
        name = child.tag.rpartition("}")[2]
        if name == "t":
            parts.append(child.text or "")
        elif name == "r":
            parts.append(_text(child))
    return "".join(parts)


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


# Writing

TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def write(sheets: Sequence[tuple[str, Sequence[Sequence[str]]]]) -> bytes:
    """An Excel file with a bold first row, where every cell is text."""
    numbers = range(1, len(sheets) + 1)
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{PACKAGE}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{TYPE}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{TYPE}.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{TYPE}.worksheet+xml"/>'
            for n in numbers
        )
        + "</Types>",
        "_rels/.rels": f'<Relationships xmlns="{PACKAGE}/relationships">'
        f'<Relationship Id="rId1" Type="{LINKS}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{LINKS}"><sheets>'
        + "".join(
            f'<sheet name="{escape(name)}" sheetId="{n}" r:id="rId{n}"/>'
            for n, (name, _) in zip(numbers, sheets, strict=True)
        )
        + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE}/relationships">'
        + "".join(
            f'<Relationship Id="rId{n}" Type="{LINKS}/worksheet" Target="worksheets/sheet{n}.xml"/>'
            for n in numbers
        )
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="{LINKS}/styles" Target="styles.xml"/>'
        "</Relationships>",
        # Format 49 is Text. Style 1 is a plain cell and style 2 is the bold first row.
        "xl/styles.xml": f'<styleSheet xmlns="{MAIN}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        "</cellStyleXfs>"
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '<xf numFmtId="49" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" '
        'applyFont="1"/></cellXfs><cellStyles count="1">'
        '<cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
    }
    for number, (_, rows) in zip(numbers, sheets, strict=True):
        parts[f"xl/worksheets/sheet{number}.xml"] = _sheet(rows)

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as book:
        for name, text in parts.items():
            # A fixed date, so the same catalog always makes the same file.
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            book.writestr(entry, HEAD + text)
    return data.getvalue()


def _sheet(rows: Sequence[Sequence[str]]) -> str:
    width = max(map(len, rows))
    longest = [max(len(row[i]) for row in rows if i < len(row)) for i in range(width)]
    columns = "".join(
        f'<col min="{i}" max="{i}" width="{min(max(size + 2, 8), 40)}" style="1" customWidth="1"/>'
        for i, size in enumerate(longest, start=1)
    )
    body = "".join(
        f'<row r="{r}">'
        + "".join(
            f'<c r="{_letters(c)}{r}" s="{2 if r == 1 else 1}" t="inlineStr">'
            f'<is><t xml:space="preserve">{escape(CONTROL.sub("", value))}</t></is></c>'
            for c, value in enumerate(row)
            if value
        )
        + "</row>"
        for r, row in enumerate(rows, start=1)
    )
    return (
        f'<worksheet xmlns="{MAIN}"><sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        f"</sheetView></sheetViews><cols>{columns}</cols><sheetData>{body}</sheetData>"
        # Without this, Excel puts a green warning on every code for being text.
        f'<ignoredErrors><ignoredError sqref="A1:{_letters(width - 1)}{len(rows)}" '
        'numberStoredAsText="1"/></ignoredErrors></worksheet>'
    )


def _letters(column: int) -> str:
    letters = ""
    column += 1
    while column:
        column, left = divmod(column - 1, 26)
        letters = chr(65 + left) + letters
    return letters
