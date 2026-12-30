import pytest

from catalogcheck.catalog import parse
from catalogcheck.checks import RULES, check, not_checked, standing

ALBUM = {"Release": "Album", "UPC": "614141000029"}


def only(problems, rule):
    return [message for found, message in problems if found == rule]


def test_a_perfect_catalog_has_no_problems(problems):
    assert problems({}, {}, {}) == []


@pytest.mark.parametrize(
    ("rule", "song"),
    [
        ("isrc-missing", {"ISRC": ""}),
        ("isrc-format", {"ISRC": "USS1Z25001"}),
        ("isrc-format", {"ISRC": "USS1Z0000000"}),
        ("upc-missing", {"UPC": " "}),
        ("upc-format", {"UPC": "614141000013"}),
        ("upc-format", {"UPC": "6.14141E+11"}),
        ("code-style", {"ISRC": "US-S1Z-25-00001"}),
        ("missing-name", {"Title": ""}),
        ("placeholder", {"Title": "Track 7"}),
        ("placeholder", {"Songwriters": "TBD"}),
        ("garbled", {"Songwriters": "AndrÃ© Laurent"}),
        ("spaces", {"Title": "Golden  Road"}),
        ("title-feat", {"Title": "Golden Road (feat. Nora Vale)"}),
        ("title-version", {"Title": "Golden Road - Live"}),
        ("title-banned", {"Title": "Golden Road (Explicit)"}),
        ("title-banned", {"Version": "Original Mix"}),
        ("title-case", {"Title": "GOLDEN ROAD"}),
        ("writers-missing", {"Songwriters": ""}),
        ("writers-short", {"Songwriters": "Ruth"}),
        ("splits-total", {"Songwriters": "Ruth Adler 50%; Hank Miller (40%)"}),
        ("splits-total", {"Songwriters": "Ruth Adler 50%; Hank Miller"}),
        ("date-missing", {"Release Date": ""}),
        ("date-format", {"Release Date": "3/4/2025"}),
        ("date-order", {"Original Release Date": "2025-03-15"}),
        ("rights-missing", {"P Line": ""}),
        ("rights-format", {"C Line": "Low Porch"}),
        ("rights-format", {"C Line": "2026 Low Porch"}),
        ("genre-missing", {"Genre": ""}),
        ("genre-unknown", {"Genre": "Porchcore"}),
        ("explicit-missing", {"Explicit": ""}),
        ("explicit-format", {"Explicit": "maybe"}),
        ("language-missing", {"Language": ""}),
        ("length-format", {"Length": "3.45"}),
        ("length-short", {"Length": "0:12"}),
        ("track-order", {"Track": "2"}),
        ("type-mismatch", {"Type": "Album"}),
    ],
)
def test_one_mistake_sets_off_one_rule(problems, rule, song):
    assert [found for found, _ in problems(song)] == [rule]


@pytest.mark.parametrize(
    "song",
    [
        {"Title": "Song 2"},
        {"Title": "Untitled"},
        {"Title": "Live and Let Go"},
        {"Title": "Dancing with Nora"},
        {"Title": "OK"},
        {"Title": "Golden Road (Reprise)"},
        {"Original Release Date": "1974"},
        {"Songwriters": "Traditional; Ruth Adler"},
        {"Songwriters": "Ruth Adler|Hank Miller"},
        {"Songwriters": "Ruth Adler 33.33%; Hank Miller 33.33%; Sam Whitlow 33.33%"},
        {"Explicit": "Clean"},
        {"Type": "Compilation"},
        {"UPC": "4006381333931"},
    ],
)
def test_things_that_only_look_wrong(problems, song):
    assert problems(song) == []


# Comparing songs and releases


def test_the_song_that_came_out_first_keeps_a_shared_isrc(catalog):
    same = {"ISRC": "USS1Z2500001"}
    (problem,) = check(catalog({}, {"Title": "Quiet River"} | same))
    assert problem.rule == "isrc-shared"
    assert problem.rows == (1,)
    assert problem.message == 'It\'s also on "Golden Road" by The Porch Lights.'

    late = ALBUM | {"Track": "1", "Release Date": "2025-09-05"}
    (problem,) = check(catalog(late | same, {"Title": "Quiet River", "Track": "1"} | same))
    assert problem.rows == (0,)
    assert problem.message.endswith("by The Porch Lights, which came out first.")


@pytest.mark.parametrize(
    "again",
    [{}, {"Title": "GOLDEN ROAD "}, {"Title": "Golden Road (Explicit)"}, {"Artist": "Porch Light"}],
)
def test_a_single_that_is_also_on_the_album_keeps_its_isrc(problems, again):
    song = {"Title": "Golden Road", "ISRC": "USS1Z2500001", "Track": "1"}
    assert only(problems({}, ALBUM | song | again), "isrc-shared") == []


def test_the_first_isrc_is_the_one_to_keep(catalog):
    again = ALBUM | {"Title": "Golden Road", "Track": "1", "Release Date": "2025-09-05"}
    (problem,) = check(catalog(again, {"Title": "Golden Road", "Track": "1"}))
    assert problem.rule == "isrc-split"
    assert problem.message == "It's USS1Z2500002 on Night Drive, which came out first."
    assert not problem.safe


@pytest.mark.parametrize("change", [{"Length": "3:56"}, {"Version": "Live"}, {"Explicit": "Clean"}])
def test_a_different_recording_should_have_its_own_isrc(problems, change):
    again = ALBUM | {"Title": "Golden Road", "Track": "1"} | change
    assert only(problems({}, again), "isrc-split") == []


def test_barcodes_across_releases(problems):
    later = {"Release": "Another", "Track": "1", "Release Date": "2025-09-05"}
    assert only(problems({}, later), "upc-shared") == [
        "It's also on Night Drive, which came out first."
    ]
    odd = {"UPC": "614141000029"}
    assert only(problems({}, {}, odd), "upc-mixed") == ["The rest of it has 614141000012."]


def test_a_song_that_disagrees_with_its_release(problems):
    found = problems({}, {}, {"Release Date": "2025-03-21", "Original Release Date": ""})
    assert found == [("release-mixed", "The date is March 14, 2025 on the rest of it.")]


def test_a_typo_in_the_artist_does_not_split_a_release(problems):
    found = problems({}, {}, {"Release Artist": "The Porch Lihgts"})
    assert [rule for rule, _ in found] == ["artist-typo"]


def test_tracks(problems):
    assert only(problems({}, {"Track": "4"}), "track-order") == ["Tracks 2 to 3 are missing."]
    assert only(problems({}, {"Track": "1"}), "track-order") == ["Two songs are both track 1."]


def test_each_disc_starts_over():
    rows = ["Release,Artist,Title,Disc,Track"]
    rows += [f"Night Drive,Nora Vale,Song {d}{t},{d},{t}" for d in "12" for t in "123"]
    assert check(parse("\n".join(rows))) == []


def test_release_types(problems):
    assert only(problems({"Length": "10:00"}), "type-mismatch") == [
        "With 1 song and 10:00 of music, it's an EP."
    ]
    assert only(problems(*[{}] * 7), "type-mismatch") == [
        "With 7 songs and 26:15 of music, it's an album."
    ]
    assert only(problems({"Length": ""}, {}, {}, {}), "type-mismatch") == []  # can't tell yet


# Names


def test_the_spelling_used_most_wins(catalog):
    found = check(catalog({"Artist": "the porch lights"}, {}))
    assert [(p.rule, p.changes, p.safe) for p in found] == [
        ("artist-style", {"artist": "The Porch Lights"}, True)
    ]


def test_two_artists_in_one_field(problems):
    both = {"Artist": "Nora Vale & Harbor Kids"}
    assert problems(both) == []  # it could be a duo's name
    known = [ALBUM | {"Artist": name} for name in ("Nora Vale", "Harbor Kids")]
    assert only(problems(both, *known), "artist-combined") == [
        "These are both artists in this catalog."
    ]


def test_a_guest_is_only_moved_automatically_when_it_is_certain(catalog):
    def safe(title, **others):
        return next(p.safe for p in check(catalog({"Title": title} | others)))

    assert safe("Golden Road (feat. Nora Vale)")
    assert not safe("Golden Road (feat. Nora Vale & Cole Rivers)")  # two people, or a band?
    assert not safe("Leaving Ft. Worth")


def test_a_guest_before_the_version(catalog):
    (problem,) = check(catalog({"Title": "Golden Road feat. Nora Vale (Live)"}))
    assert problem.changes == {"title": "Golden Road (Live)", "featured": "Nora Vale"}


def test_a_full_name_keeps_its_share(catalog):
    known = {"Songwriters": "Ruth Adler; Hank Miller"}
    found = check(catalog({"Songwriters": "Ruth (60%); Hank (40%)"}, known))
    assert found[0].changes == {"writers": "Ruth Adler (60%); Hank Miller (40%)"}


# The whole file


def test_missing_columns_are_reported_once():
    catalog = parse("Title,Artist,Release\nGolden Road,Nora Vale,Night Drive")
    assert check(catalog) == []
    assert "isrc" in not_checked(catalog)
    assert "title" not in not_checked(catalog)


def test_songs_without_a_release_column_are_grouped_by_barcode():
    catalog = parse("Title,Artist,UPC\nOne Road,Nora Vale,614141000012\nTwo,Nora Vale,614141000012")
    assert check(catalog) == []
    assert len(catalog.releases()) == 1


def test_standing(catalog):
    songs = catalog(
        {}, ALBUM | {"Track": "1", "ISRC": ""}, {"Release": "B", "UPC": "", "Track": "1"}
    )
    assert [r.status for r in standing(songs, check(songs))] == ["ready", "fix", "look"]


def test_every_rule_is_explained():
    assert len({rule["id"] for rule in RULES}) == len(RULES)
    for rule in RULES:
        assert rule["level"] in ("error", "warning")
        assert rule["title"] and rule["why"].endswith(".")
        assert ("source" in rule) == ("url" in rule), rule["id"]
