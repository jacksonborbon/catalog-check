"""The catalog-check command."""

from __future__ import annotations

import argparse
import sys
import textwrap
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from catalogcheck.catalog import FIELDS, Catalog, CatalogError, load, save
from catalogcheck.checks import RULES, Problem, check, not_checked, standing
from catalogcheck.fixes import fix, log, save_log
from catalogcheck.text import listed

COLUMN_NAMES = {
    "isrc": "ISRC",
    "upc": "UPC",
    "writers": "songwriters",
    "release_date": "release date",
    "p_line": "P line",
    "c_line": "C line",
}
LEVELS = (("error", "Has to be fixed"), ("warning", "Worth a look"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="catalog-check", description="Check a music catalog before it goes out to stores."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    one = commands.add_parser("check", help="show what's wrong, and which releases are ready")
    one.add_argument("file", help="an Excel file or CSV with one row per song")
    one.add_argument("--show", action="store_true", help="list every problem, song by song")
    one.add_argument("--only", metavar="RULE", action="append", help="show just this kind")

    two = commands.add_parser("fix", help="save a copy with the easy ones fixed")
    two.add_argument("file")
    two.add_argument("-o", "--output", help="where to save it (default: FILE-fixed)")
    two.add_argument("--log", help="also save a list of every change")

    three = commands.add_parser("web", help="save the results as a page you can work in")
    three.add_argument("file")
    three.add_argument("output", help="the .html file to create")
    three.add_argument("--note", default="", help="a line to show under the title")
    three.add_argument(
        "--back-to", metavar="URL", default="", help="add a button that goes back to this page"
    )

    for command in (one, two, three):
        command.add_argument(
            "--skip", metavar="RULE", action="append", default=[], help="leave this kind out"
        )
        command.add_argument(
            "--column",
            metavar="NAME=FIELD",
            action="append",
            default=[],
            help='say what a column is, like "Cat Title=title"',
        )
    commands.add_parser("rules", help="list every check, and why it matters")

    args = parser.parse_args(argv)
    known = {rule["id"] for rule in RULES}
    for name in [*getattr(args, "skip", []), *(getattr(args, "only", None) or [])]:
        if name not in known:
            parser.error(f"there's no rule called {name} (see catalog-check rules)")
    picks = dict(pick.rpartition("=")[::2] for pick in getattr(args, "column", []))
    for name, key in picks.items():
        if not name or key not in FIELDS:
            parser.error(f"--column needs a name and one of these: {', '.join(FIELDS)}")
    args.column = picks
    try:
        return {"check": _check, "fix": _fix, "web": _web, "rules": _rules}[args.command](args)
    except CatalogError as error:
        print(f"catalog-check: {error}", file=sys.stderr)
        if "needs a Title" in str(error):
            print('Say which columns those are with --column "NAME=FIELD".', file=sys.stderr)
    except BrokenPipeError:  # piped into something that stopped reading, like head
        sys.stderr.close()
    except OSError as error:
        print(f"catalog-check: {error.filename}: {error.strerror}", file=sys.stderr)
    return 2


def _find(catalog: Catalog, skip: Sequence[str]) -> list[Problem]:
    return [problem for problem in check(catalog) if problem.rule not in skip]


def _check(args: argparse.Namespace) -> int:
    catalog = load(args.file, args.column)
    problems = _find(catalog, args.skip)
    print(f"{_count(len(catalog.releases()), 'release')}, {_count(len(catalog.rows), 'song')}")
    blocked = _print_standing(catalog, problems)

    shown = [p for p in problems if not args.only or p.rule in args.only]
    counts = Counter(problem.rule for problem in shown)
    details = args.show or args.only
    for level, heading in LEVELS:
        rules = [rule for rule in RULES if rule["level"] == level and counts[rule["id"]]]
        if not rules:
            continue
        print(f"\n{heading}")
        for rule in rules:
            if details and rule is not rules[0]:
                print()
            print(f"  {counts[rule['id']]:>4}  {rule['title']:<40} {rule['id']}")
            if details:
                _print_problems(catalog, [p for p in shown if p.rule == rule["id"]])

    missing = [COLUMN_NAMES.get(name, name) for name in not_checked(catalog)]
    if missing:
        them = "it" if len(missing) == 1 else "them"
        print(f"\nThere's no column for {listed(missing)}, so nothing checked {them}.")
    if catalog.unknown():
        print(f"\nLeft alone, because the name isn't familiar: {listed(catalog.unknown())}.")
        print('If one of them matters, say what it is with --column "NAME=FIELD".')
    safe = sum(problem.safe for problem in problems)
    if safe:
        print(f"\n{safe} of these can be fixed for you: catalog-check fix {args.file}")
    return 1 if blocked else 0


def _print_standing(catalog: Catalog, problems: Sequence[Problem]) -> int:
    counts = Counter(release.status for release in standing(catalog, problems))
    print(f"  {counts['ready']:>4}  ready to send")
    if counts["look"]:
        print(f"  {counts['look']:>4}  worth a look first")
    if counts["fix"]:
        print(f"  {counts['fix']:>4}  can't go out yet")
    return counts["fix"]


def _print_problems(catalog: Catalog, problems: Sequence[Problem]) -> None:
    for problem in problems:
        first = problem.rows[0]
        where = f"row {catalog.numbers[first]}"
        if len(problem.rows) > 1:
            where = f"rows {catalog.numbers[first]} to {catalog.numbers[problem.rows[-1]]}"
        name = catalog.get(first, "title" if len(problem.rows) == 1 else "release")
        value = f": {problem.value.strip()}" if problem.value.strip() not in ("", name) else ""
        print(f"        {where}, {name or 'no title'}{value}")
        print(f"          {problem.message}")


def _fix(args: argparse.Namespace) -> int:
    source = Path(args.file)
    output = (
        Path(args.output)
        if args.output
        else source.with_name(f"{source.stem}-fixed{source.suffix}")
    )
    if output.exists() and output.samefile(source):
        raise CatalogError("that would replace your original. Give the copy another name")
    catalog = load(source, args.column)
    before = Counter(r.status for r in standing(catalog, _find(catalog, args.skip)))
    changes = fix(catalog, lambda problem: problem.safe and problem.rule not in args.skip)
    save(catalog, output, log(catalog, changes) if changes else None)
    fixed = len({id(change.problem) for change in changes})
    print(f"Fixed {_count(fixed, 'problem')} ({_count(len(changes), 'cell')}) and saved {output}")
    if args.log:
        save_log(catalog, changes, args.log)
        print(f"Every change is listed in {args.log}")
    problems = _find(catalog, args.skip)
    after = Counter(release.status for release in standing(catalog, problems))
    total = len(catalog.releases())
    print(f"Ready to send: {before['ready']} of {total} before, {after['ready']} of {total} now")
    if problems:
        print(f"{_count(len(problems), 'problem')} left that need a person")
    return 0


def _web(args: argparse.Namespace) -> int:
    from catalogcheck.web import save_page

    catalog = load(args.file, args.column)
    save_page(catalog, args.output, note=args.note, back_to=args.back_to, skip=args.skip)
    print(f"Saved {args.output}. Open it in any browser.")
    return 0


def _rules(args: argparse.Namespace) -> int:
    group = ""
    for rule in RULES:
        if rule["group"] != group:
            group = rule["group"]
            print(f"\n{group}" if rule is not RULES[0] else group)
        print(f"  {rule['id']:<17} {rule['title']}")
        why = textwrap.wrap(rule["why"], 78)
        print(textwrap.indent("\n".join(why), " " * 20))
    return 0


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}" if number == 1 else f"{number:,} {noun}s"
