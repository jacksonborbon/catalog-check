import pytest

from catalogcheck.codes import (
    check_digit,
    is_isrc,
    is_upc,
    read_date,
    read_length,
    repair_isrc,
    tidy_isrc,
    write_length,
)
from catalogcheck.text import distance, title_case, ungarble


@pytest.mark.parametrize(
    "typed", ["USS1Z2500001", "US-S1Z-25-00001", "us s1z 25 00001", "ISRC US-S1Z-25-00001"]
)
def test_an_isrc_reads_the_same_however_it_was_typed(typed):
    assert tidy_isrc(typed) == "USS1Z2500001"
    assert is_isrc(tidy_isrc(typed))


@pytest.mark.parametrize("code", ["USS1Z250001", "USS1Z25000011", "1SS1Z2500001", "USS1Z0000000"])
def test_bad_isrcs(code):
    assert not is_isrc(code)


def test_only_look_alikes_in_the_wrong_place_are_swapped():
    assert repair_isrc("USS1Z25OOO0I") == "USS1Z2500001"
    assert repair_isrc("U5S1Z2500001") is None  # a 5 could be an S, but that's a guess
    assert repair_isrc("USSOZ2500001") is None  # either one is allowed there, so it's fine


def test_check_digits():
    # The example GS1 uses to explain the sum.
    assert check_digit("629104150021") == 3
    assert is_upc("6291041500213")
    assert is_upc("036000291452")
    assert not is_upc("036000291453")
    assert not is_upc("36000291452")


@pytest.mark.parametrize(
    ("typed", "dates"),
    [
        ("3/14/2025", ["2025-03-14"]),
        ("3/4/2025", ["2025-03-04", "2025-04-03"]),
        ("3/3/2025", ["2025-03-03"]),
        ("3/14/25", ["2025-03-14"]),
        ("25/03/14", ["2014-03-25", "2025-03-14"]),
        ("2025/3/4", ["2025-03-04"]),
        ("March 14, 2025", ["2025-03-14"]),
        ("14. Mar. 2025", ["2025-03-14"]),
        ("Mar 3rd 98", ["1998-03-03"]),
        ("2/29/2025", []),
        ("2/29/2024", ["2024-02-29"]),
        ("45730", []),
        ("soon", []),
    ],
)
def test_every_date_a_value_could_mean(typed, dates):
    assert read_date(typed) == dates


def test_lengths():
    assert read_length("3:45") == 225
    assert read_length("1:02:03") == 3723
    assert read_length("3:75") is None
    assert write_length(3723) == "1:02:03"
    assert write_length(65) == "1:05"


def test_garbled_text():
    assert ungarble("BeyoncÃ©") == "Beyoncé"
    assert ungarble("Itâ€™s") == "It’s"
    assert ungarble("Beyoncé") is None
    assert ungarble("Plain") is None


def test_title_case_keeps_small_words_small_except_at_the_ends():
    assert title_case("THE END OF THE ROAD") == "The End of the Road"
    assert title_case("what are you waiting for") == "What Are You Waiting For"
    assert title_case("(don't) stop") == "(Don't) Stop"


def test_distance_gives_up_past_the_limit():
    assert distance("kitten", "sitting", 3) == 3
    assert distance("kitten", "sitting", 2) == 3
    assert distance("same", "same", 2) == 0
