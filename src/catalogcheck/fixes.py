"""Apply the fixes that need nobody's judgment, and keep a record of every one."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from catalogcheck.catalog import Catalog
from catalogcheck.checks import RULES, Problem, check

# One fix can uncover another (a garbled name that is also spelled two ways), so it checks
# again after each pass. Real catalogs settle in two or three.
PASSES = 10
TITLE = {rule["id"]: rule["title"] for rule in RULES}


@dataclass(frozen=True)
class Change:
    row: int
    field: str
    before: str
    after: str
    problem: Problem  # why it changed


def apply(catalog: Catalog, problems: Iterable[Problem]) -> list[Change]:
    """Make the suggested changes. If two want the same cell, the second one waits."""
    changes = []
    touched = set()
    for problem in problems:
        cells = {(row, name) for row in problem.rows for name in problem.changes}
        if cells & touched:
            continue
        touched |= cells
        for row in problem.rows:
            for name, after in problem.changes.items():
                before = catalog.raw(row, name)
                if before != after:
                    catalog.set(row, name, after)
                    changes.append(Change(row, name, before, after, problem))
    return changes


def fix(
    catalog: Catalog, wanted: Callable[[Problem], bool] = lambda problem: problem.safe
) -> list[Change]:
    """Fix everything that is safe to fix. The catalog is changed in place."""
    changes: list[Change] = []
    for _ in range(PASSES):
        made = apply(catalog, [p for p in check(catalog) if p.changes and wanted(p)])
        if not made:
            break
        changes += made
    return changes


def log(catalog: Catalog, changes: Iterable[Change]) -> list[list[str]]:
    """Every change as a table, with the row it's on in the original file."""
    rows = [["Row", "Release", "Title", "Column", "Before", "After", "Why"]]
    for change in changes:
        number = str(catalog.numbers[change.row])
        release, title = (catalog.get(change.row, name) for name in ("release", "title"))
        column = catalog.header[catalog.columns[change.field]]
        why = TITLE[change.problem.rule]
        rows.append([number, release, title, column, change.before, change.after, why])
    return rows


def save_log(catalog: Catalog, changes: Iterable[Change], path: Path | str) -> None:
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows(log(catalog, changes))
