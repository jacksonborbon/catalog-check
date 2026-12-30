"""Excel files, read and written by both Python and the browser."""

import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

import catalogcheck
from catalogcheck.catalog import CatalogError, load, save
from catalogcheck.checks import check
from catalogcheck.sheets import SheetError, read, write

PAGE = Path(catalogcheck.__file__).parent / "page"
ROWS = [
    ["Title", "UPC", "Notes"],
    ["Golden Road", "036000291452", 'Ask "Ruth" <today> & tomorrow'],
    ["Café Lumen ", "", "Two\nlines"],
    ["", "", "日本語"],
]

# What Excel writes when somebody types a catalog in by hand: codes stored as numbers, dates
# as days since 1900, and "3:45" as a time of day. Empty rows are left out.
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPED = {
    "xl/workbook.xml": f"""<workbook {MAIN} xmlns:r="{LINKS}"><sheets>
        <sheet name="Old" sheetId="1" state="hidden" r:id="rId1"/>
        <sheet name="Label copy" sheetId="2" r:id="rId2"/></sheets></workbook>""",
    "xl/_rels/workbook.xml.rels": """<Relationships>
        <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
        <Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>""",
    "xl/sharedStrings.xml": f"""<sst {MAIN}><si><t>Title</t></si><si><t>Artist</t></si>
        <si><r><t>Golden </t></r><r><rPr><b/></rPr><t>Road</t></r>
        <rPh sb="0" eb="1"><t>x</t></rPh></si>
        </sst>""",
    "xl/styles.xml": f"""<styleSheet {MAIN}><numFmts>
        <numFmt numFmtId="164" formatCode="[$-409]mmmm\\ d\\,\\ yyyy;@"/>
        <numFmt numFmtId="165" formatCode="[m]:ss"/>
        <numFmt numFmtId="166" formatCode="0.00&quot; days&quot;"/></numFmts>
        <cellStyleXfs><xf numFmtId="14"/></cellStyleXfs>
        <cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="20"/><xf numFmtId="165"/>
        <xf numFmtId="166"/><xf numFmtId="14"/></cellXfs></styleSheet>""",
    "xl/worksheets/sheet1.xml": f"<worksheet {MAIN}><sheetData/></worksheet>",
    "xl/worksheets/sheet2.xml": f"""<worksheet {MAIN}><sheetData>
        <row r="2"><c r="A2" t="s"><v>0</v></c><c r="B2" t="s"><v>1</v></c>
          <c r="C2" t="inlineStr"><is><t>UPC</t></is></c>
          <c r="D2" t="str"><v>Release Date</v></c></row>
        <row r="4"><c r="A4" t="s"><v>2</v></c><c r="C4"><v>614141000012</v></c>
          <c r="D4" s="1"><v>45720</v></c><c r="E4" s="2"><v>0.15625</v></c>
          <c r="F4" s="3"><v>2.8356481481481479E-3</v></c><c r="G4" t="b"><v>1</v></c>
          <c r="H4" s="4"><v>3.5</v></c><c r="AB4" s="5"><v>45720.75</v></c><c r="AC4" s="1"/></row>
        </sheetData></worksheet>""",
}
IN_NODE = """
const Sheets = require(process.argv[1]);
const [file, rows] = JSON.parse(require("fs").readFileSync(0, "utf8"));
(async () => {
  const read = await Sheets.read(new Uint8Array(Buffer.from(file, "hex")));
  const written = Buffer.from(await Sheets.write([["Catalog", rows]]).arrayBuffer());
  console.log(JSON.stringify([read, written.toString("hex")]));
})();
"""


def typed() -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as book:
        for name, text in TYPED.items():
            book.writestr(name, text)
    return data.getvalue()


def test_what_excel_shows_is_what_gets_read():
    (rows,) = read(typed())
    assert rows[0] == rows[2] == []
    assert rows[1] == ["Title", "Artist", "UPC", "Release Date"]
    assert rows[3][:8] == [
        "Golden Road",
        "",
        "614141000012",  # Excel shows 6.14141E+11 here, but the file has all of it
        "2025-03-04",
        "3:45",
        "4:05",
        "Yes",
        "3.5",
    ]
    assert rows[3][27] == "2025-03-04"


def test_a_catalog_comes_back_the_same(tmp_path):
    path = tmp_path / "songs.xlsx"
    path.write_bytes(write([("Catalog", ROWS), ("Changes", [["Row"], ["2"]])]))
    catalog = load(path, {"Notes": "artist"})
    assert [catalog.header, *catalog.cells] == ROWS
    save(catalog, path)
    assert load(path, {"Notes": "artist"}).cells == catalog.cells


def test_codes_survive_a_trip_through_excel(tmp_path, catalog):
    save(catalog({}, {}), tmp_path / "songs.xlsx")
    assert check(load(tmp_path / "songs.xlsx")) == []


@pytest.mark.parametrize("data", [b"PK not really", b"PK\x05\x06" + bytes(18)])
def test_files_that_only_look_like_excel(tmp_path, data):
    with pytest.raises(SheetError):
        read(data)
    (tmp_path / "bad.xlsx").write_bytes(data)
    with pytest.raises(CatalogError, match="could not be read as an Excel file"):
        load(tmp_path / "bad.xlsx")


def test_older_excel_files_are_explained(tmp_path):
    (tmp_path / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0" + bytes(100))
    with pytest.raises(CatalogError, match="Save it as .xlsx first"):
        load(tmp_path / "old.xls")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("data", [typed(), write([("One", ROWS), ("Two", ROWS[:1])])])
def test_the_browser_reads_and_writes_the_same_files_as_python(data):
    result = subprocess.run(
        ["node", "-e", IN_NODE, str(PAGE / "sheets.js")],
        input=json.dumps([data.hex(), ROWS]),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    seen, written = json.loads(result.stdout)
    assert seen == read(data)
    trimmed = [row[: max((i + 1 for i, cell in enumerate(row) if cell), default=0)] for row in ROWS]
    assert read(bytes.fromhex(written)) == [trimmed]
