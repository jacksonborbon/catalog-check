"""The page checks catalogs in JavaScript. These tests hold it to the Python answers."""

import csv
import io
import json
import random
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import pytest

import catalogcheck
from catalogcheck.catalog import CatalogError, parse, save
from catalogcheck.checks import check, standing
from catalogcheck.fixes import fix
from catalogcheck.web import render, tables

ROOT = Path(__file__).parent.parent
PAGE = Path(catalogcheck.__file__).parent / "page"
SAMPLES = [(ROOT / "sample" / name).read_text("utf-8") for name in ("catalog.csv", "clean.csv")]

# Values that have caused trouble in real spreadsheets, or are close enough to.
STRANGE = """
||||||TBD|n/a|Track 7|Song 2|untitled 3|Untitled|soon|0|1|01|12|2.0|#1|US-S1Z-25-00001
ISRC USS1Z2500001|usS1z2500001|USS1Z25O0001|U5S1Z2500001|0SS1Z2500001|USS1Z0000000
USS1Z250001|USS1Z2500002|614141000012|61414100001|0614141000012|6.14141E+11|614141000013
61414-1000012|12345678905|3/14/2025|3/4/2025|2025-3-4|March 14, 2025|14. Mar. 2025
Mar 3rd 98|3/14/25|25/03/14|1998|2025-02-29|2024-02-29|2025 March 14|14 14 March
Song (feat. Nora Vale)|Song ft. Nora Vale (Live)|Leaving Ft. Worth
Song [Featuring Nora Vale & Cole Rivers]|(feat. Nora Vale)|Song feat. A, B and C
Song (Live)|Song - Live at Home|Song (Explicit)|Song (Live) (Clean)|Song - Original Mix
A - B - Demo|Song (Club Remix) (Album Version)|(Live)|Song (remastered 2011)|ALL CAPS
all lowercase|OK|DÉJÀ VU|CafÃ© Lumen|Café Lumen|CAFE LUMEN|Cafe Lumen|It’s Fine
Itâ€™s Fine|BeyoncÃ©|Ã|Ñandú|Straße|STRASSE|The Porch Lights|Porch Lights
THE PORCH LIGHTS|The Porch Light|The Porch Lights feat. Nora Vale|Nora Vale & Cole Rivers
Nora Vale x Cole Rivers|Nora Vale; Cole Rivers|Nora Vale | Cole Rivers|;|a ; ;b|Dean
Dean Foster|Traditional|Nora|Hank|Hank Miller; Dean|℗ 2025 Low Porch|(C)2025 Low Porch
2031 Later|Copyright 2025 Low Porch|Low Porch|2025|hip hop|Hip-Hop/Rap|r&b|R&B|folk|Polka
EP|ep|album|LP|Compilation|Yes|yes|Y|N|Clean|explicit|maybe|3:45|3.45|3;75|345|0:12
1:02:03|10:00|12:61|59:59|: |日本語 タイトル|ＡＢＣＤＥＦ|\u00a0Spaced\u00a0Out |Two  Spaces
Quote "Here"|Comma, Here|Tab\tHere|ⅣⅤⅥ ⅦⅧⅨ|e\u0301t\u00e9 et|ǅUNGLA|ß
""".strip()
VALUES = [value for line in STRANGE.split("\n") for value in line.split("|")]
VALUES += ["Ruth Adler 50%; Hank Miller 50%", "Ruth 60%; Hank Miller (50 %)", "Dean [33.3%]", "50%"]
VALUES += ["Two\nLines", "Two\r\nLines", "Two\rLines", ""]

COMPARE = """
const { parse, check, standing, fix } = require(process.argv[1])(JSON.parse(process.argv[2]));
const files = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(files.map((text) => {
  let catalog;
  try { catalog = parse(text); } catch { return null; }
  const before = check(catalog);
  const releases = standing(catalog, before);
  const changes = fix(catalog).map(({ problem, ...change }) => change);
  const { numbers } = catalog;
  return { before, releases, numbers, changes, after: check(catalog), csv: catalog.toCsv() };
})));
"""
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def scrambled(seed: int) -> str:
    """Part of the sample catalog with strange values dropped in at random."""
    rng = random.Random(seed)
    header, *rows = csv.reader(io.StringIO(rng.choice(SAMPLES)))
    start = rng.randrange(len(rows) - 5)
    rows = [list(row) for row in rows[start : start + rng.randint(1, 45)]]
    for _ in range(rng.randint(0, 40)):
        row = rng.choice(rows)
        column = rng.randrange(len(header))
        row[column] = rng.choice(
            [rng.choice(VALUES), rng.choice(VALUES), rng.choice(rows)[column], row[column] + " "]
        )
    for _ in range(rng.choice([0, 0, 1, 4])):  # files often leave a few columns out
        gone = rng.randrange(len(header))
        header = header[:gone] + header[gone + 1 :]
        rows = [row[:gone] + row[gone + 1 :] for row in rows]
    sheet = io.StringIO()
    ending = rng.choice(["\n", "\r\n"])
    writer = csv.writer(sheet, delimiter=rng.choice(",,,;\t"), lineterminator=ending)
    writer.writerows([header, *rows])
    return sheet.getvalue()


def in_node(files: list[str]) -> list[dict | None]:
    command = ["node", "-e", COMPARE, str(PAGE / "checks.js"), json.dumps(tables())]
    result = subprocess.run(
        command, input=json.dumps(files), capture_output=True, encoding="utf-8", check=True
    )
    return json.loads(result.stdout)


@needs_node
def test_the_browser_finds_and_fixes_the_same_things_as_python(tmp_path):
    files = SAMPLES + [scrambled(seed) for seed in range(150)]
    seen = set()
    for number, (text, answer) in enumerate(zip(files, in_node(files), strict=True)):
        try:
            catalog = parse(text)
        except CatalogError:
            assert answer is None, number
            continue
        before = check(catalog)
        seen.update(problem.rule for problem in before)
        assert answer["before"] == plain(before), number
        assert answer["releases"] == plain(standing(catalog, before)), number
        assert answer["numbers"] == catalog.numbers, number
        changes = [vars(change) | {"rule": change.problem.rule} for change in fix(catalog)]
        for change in changes:
            del change["problem"]
        assert answer["changes"] == changes, number
        assert answer["after"] == plain(check(catalog)), number
        save(catalog, tmp_path / "fixed.csv")
        assert answer["csv"] == (tmp_path / "fixed.csv").read_bytes().decode("utf-8-sig"), number
    assert seen == {rule["id"] for rule in tables()["rules"]}, "some rules were never tried"


def plain(items) -> list:
    return json.loads(json.dumps([asdict(item) for item in items]))


def test_a_title_cannot_break_out_of_the_page():
    nasty = "</script><script>alert(1)</script>"
    page = render(parse(f"Title,Artist\n{nasty},Nora Vale"), note=nasty, back_to='"><b>')
    assert nasty not in page
    assert '"><b>' not in page
    assert page.count("</script>") == 4
    assert "{{" not in page


def test_the_way_back_is_optional():
    catalog = parse("Title,Artist\nGolden Road,Nora Vale")
    assert 'id="back"' not in render(catalog)
    assert 'href="https://example.com/"' in render(catalog, back_to="https://example.com/")


def test_the_demo_in_the_repo_is_up_to_date():
    demo = (ROOT / "docs" / "index.html").read_text("utf-8")
    for part in ("checks.js", "sheets.js", "app.js", "style.css"):
        assert (PAGE / part).read_text("utf-8") in demo, f"{part} changed, so rebuild the demo"
