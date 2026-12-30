import csv

import pytest

from catalogcheck.catalog import CatalogError, load, parse, save
from catalogcheck.checks import check
from catalogcheck.cli import main
from catalogcheck.fixes import fix, save_log


def test_other_names_for_the_columns():
    catalog = parse("Track Title,Main Artist,ISRC Code,release_date\nGolden Road,Nora Vale,X,Y")
    assert catalog.get(0, "title") == "Golden Road"
    assert catalog.get(0, "artist") == "Nora Vale"
    assert catalog.get(0, "release_date") == "Y"


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_other_separators(delimiter):
    text = delimiter.join(["Title", "Artist"]) + "\r\n" + delimiter.join(["Golden Road", "Nora"])
    assert parse(text).get(0, "artist") == "Nora"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "is empty"),
        ("Name,City\nNora,Portland", "needs a Title column"),
        ("Title,Artist\n", "has no songs in it"),
    ],
)
def test_files_that_are_not_catalogs(text, message):
    with pytest.raises(CatalogError, match=message):
        parse(text)


def test_symbols_and_capitals_in_column_names():
    names = ["℗ Line", "(C) Line", "TRACK_#", "Songwriter(s)", "UPC / EAN", "Song Name", "Artist"]
    catalog = parse(",".join(names) + "\n" + ",".join("1234567"))
    found = {key: catalog.raw(0, key) for key in catalog.columns}
    expected = {"p_line": "1", "c_line": "2", "track": "3", "writers": "4", "upc": "5"}
    assert found == expected | {"title": "6", "artist": "7"}


def test_saying_what_a_column_is():
    text = "Name of Track,Act,Mood\nGolden Road,Nora Vale,Calm"
    with pytest.raises(CatalogError, match="needs a Title column"):
        parse(text)
    catalog = parse(text, picks={"name of track": "title", "Act": "artist"})
    assert catalog.get(0, "title") == "Golden Road"
    assert catalog.unknown() == ["Mood"]


def test_rows_are_counted_the_way_a_spreadsheet_does():
    catalog = parse('Low Porch Records\n\nTitle,Artist\n"Golden\nRoad",Nora\n\nQuiet River,Nora')
    assert catalog.numbers == [4, 6]


def test_saving_keeps_columns_the_checks_ignore(tmp_path):
    catalog = parse('Title,Artist,Notes\nGolden Road,José,"Ask Ruth, then ""Hank""\nby Friday"')
    save(catalog, tmp_path / "copy.csv")
    assert (tmp_path / "copy.csv").read_bytes().startswith(b"\xef\xbb\xbf")  # for Excel
    again = load(tmp_path / "copy.csv")
    assert again.header == ["Title", "Artist", "Notes"]
    assert again.cells == catalog.cells


# Fixes


def test_one_fix_can_lead_to_another(catalog):
    song = catalog({"Title": "Golden  Road (Live) (Explicit)", "Artist": "the porch lights"}, {})
    fix(song)
    assert song.get(0, "title") == "Golden Road"
    assert song.get(0, "version") == "Live"
    assert song.get(0, "artist") == "The Porch Lights"
    assert check(song) == []


def test_guesses_are_left_for_a_person(catalog):
    songs = catalog(
        {"Release Date": "3/4/2025", "Songwriters": "Ruth"}, {"Songwriters": "Ruth Lee"}
    )
    before = [list(row) for row in songs.cells]
    assert fix(songs) == []
    assert songs.cells == before


def test_a_fix_can_add_a_column():
    catalog = parse("Title,Artist\nGolden Road (feat. Nora Vale),Cole Rivers")
    fix(catalog)
    assert catalog.header == ["Title", "Artist", "Featured artists"]
    assert catalog.cells == [["Golden Road", "Cole Rivers", "Nora Vale"]]


def test_the_log_has_every_change(catalog, tmp_path):
    songs = catalog({"ISRC": "US-S1Z-25-00001", "Genre": "folk"})
    save_log(songs, fix(songs), tmp_path / "log.csv")
    with (tmp_path / "log.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [(row["Row"], row["Column"], row["Before"], row["After"]) for row in rows] == [
        ("2", "ISRC", "US-S1Z-25-00001", "USS1Z2500001"),
        ("2", "Genre", "folk", "Folk"),
    ]


# The command


@pytest.fixture
def messy(tmp_path):
    path = tmp_path / "songs.csv"
    path.write_text(
        "Release,Artist,Title,ISRC\nNight Drive,Nora Vale,Golden Road,US-S1Z-25-00001\n"
        "Night Drive,Nora Vale,Quiet River,\n",
        encoding="utf-8",
    )
    return path


def test_check_says_what_is_wrong(messy, capsys):
    assert main(["check", str(messy), "--show"]) == 1
    shown = capsys.readouterr().out
    assert "1  can't go out yet" in shown
    assert "row 3, Quiet River" in shown
    assert "There's no column for UPC, songwriters" in shown


def test_skipping_a_rule(messy):
    assert main(["check", str(messy), "--skip", "isrc-missing"]) == 0


def test_a_rule_that_does_not_exist(messy, capsys):
    with pytest.raises(SystemExit):
        main(["check", str(messy), "--only", "isrc-mising"])
    assert "there's no rule called isrc-mising" in capsys.readouterr().err


def test_fix_never_touches_the_original(messy, capsys):
    before = messy.read_bytes()
    assert main(["fix", str(messy)]) == 0
    assert messy.read_bytes() == before
    assert load(messy.with_name("songs-fixed.csv")).raw(0, "isrc") == "USS1Z2500001"
    assert main(["fix", str(messy), "-o", str(messy)]) == 2
    assert "would replace your original" in capsys.readouterr().err
    assert messy.read_bytes() == before


def test_naming_a_column(tmp_path, capsys):
    path = tmp_path / "odd.csv"
    path.write_text("Name of Track,Artist\nGolden Road,Nora Vale", encoding="utf-8")
    assert main(["check", str(path)]) == 2
    assert "--column" in capsys.readouterr().err
    assert main(["check", str(path), "--column", "Name of Track=title"]) == 0
    with pytest.raises(SystemExit):
        main(["check", str(path), "--column", "Name of Track=song"])


def test_a_file_that_is_not_there(capsys):
    assert main(["check", "nope.csv"]) == 2
    assert capsys.readouterr().err == "catalog-check: nope.csv: No such file or directory\n"
