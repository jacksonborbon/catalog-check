"""The made-up catalog has mistakes planted in it on purpose. Every one has to be found."""

from collections import Counter
from pathlib import Path

import make_sample
import pytest

from catalogcheck.catalog import load
from catalogcheck.checks import RULES, check, standing
from catalogcheck.fixes import fix

SAMPLE = Path(__file__).parent.parent / "sample"


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sample")
    return folder, make_sample.write(folder)


def test_the_files_in_the_repo_are_up_to_date(planted):
    folder, _ = planted
    for name in ("clean.csv", "catalog.csv"):
        assert (folder / name).read_text("utf-8") == (SAMPLE / name).read_text("utf-8")


def test_nothing_is_wrong_with_the_clean_one():
    assert check(load(SAMPLE / "clean.csv")) == []


def test_every_planted_mistake_is_found(planted):
    _, mistakes = planted
    catalog = load(SAMPLE / "catalog.csv")
    found = {
        (problem.rule, catalog.raw(row, "title"))
        for problem in check(catalog)
        for row in problem.rows
    }
    assert [mistake for mistake in mistakes if mistake not in found] == []


def test_nothing_else_is_reported(planted):
    _, mistakes = planted
    found = {problem.rule for problem in check(load(SAMPLE / "catalog.csv"))}
    assert found == {rule for rule, _ in mistakes}


def test_fixing_the_easy_ones_gets_more_releases_out():
    catalog = load(SAMPLE / "catalog.csv")
    before = Counter(release.status for release in standing(catalog, check(catalog)))
    fix(catalog)
    after = Counter(release.status for release in standing(catalog, check(catalog)))
    assert after["ready"] > before["ready"] * 1.5
    assert after["fix"] > 0  # some of them still need a person
    assert not any(problem.safe for problem in check(catalog))


def test_the_readme_has_the_right_numbers(planted):
    readme = (SAMPLE.parent / "README.md").read_text("utf-8")
    assert f"There are {len(RULES)} rules" in readme
    assert f"plants {len(planted[1])} mistakes" in readme
