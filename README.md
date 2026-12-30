# Catalog Checker

[![tests](https://github.com/jacksonborbon/catalog-check/actions/workflows/tests.yml/badge.svg)](https://github.com/jacksonborbon/catalog-check/actions/workflows/tests.yml)

Checks a music catalog for wrong codes, missing credits, and other mistakes before it goes out to streaming services.

Give it a spreadsheet with one row per song. It says which releases are ready to send, what's wrong with the rest, and why it matters. It can fix the easy ones for you, and it leaves anything that needs a decision to a person.

![Fixing the easy problems takes the catalog from 20 releases ready to 36, then a date with two possible readings gets picked by hand](docs/demo.gif)

**[Try it in your browser](https://jacksonborbon.com/demo/catalog-check/)**. You can open your own file there too, and it never leaves your computer.

## When you'd use it

- **Sending out a release.** Find the missing songwriter before the store does.
- **Cleaning up an old catalog.** Years of spreadsheets leave the same few mistakes everywhere. Fix those in one go and spend your time on the rest.
- **Plays going to the wrong song.** Two recordings can end up with one code, or one recording with two.
- **An artist with two pages.** It finds every spelling of a name and goes with the one you use most.
- **Handing off work.** Get a list of what's left, song by song, to send to whoever has the answers.

## Why I built it

I ran an independent record label for five years. Part of that was going back through more than 1,600 older songs to fix the credits and ID codes. Streaming services rely on those to know what got played and who to pay, and one wrong character is easy to miss in a spreadsheet.

The label and all of its songs in `sample` are made up.

## Quick start

Needs Python 3.10 or newer, and nothing else.

```bash
git clone https://github.com/jacksonborbon/catalog-check.git
cd catalog-check
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

catalog-check check sample/catalog.csv
```

## What it can do

### Say which releases are ready

```console
$ catalog-check check sample/catalog.csv
48 releases, 175 songs
    20  ready to send
    11  worth a look first
    17  can't go out yet

Has to be fixed
     2  No ISRC                                  isrc-missing
     1  ISRC isn't valid                         isrc-format
     3  One ISRC on two recordings               isrc-shared
     2  Barcode isn't valid                      upc-format
     1  Songs on one release don't agree         release-mixed
     1  Filler text                              placeholder
     4  Garbled letters                          garbled
     2  Featured artist in the title             title-feat
     2  Words stores don't allow in titles       title-banned
     2  Artist written two ways                  artist-style
     2  No songwriter                            writers-missing
     5  Date can't be read for sure              date-format
     1  Not marked explicit or clean             explicit-missing
     1  Track numbers don't line up              track-order

Worth a look
     1  Two ISRCs on one recording               isrc-split
     1  No barcode                               upc-missing
     5  Code has extra characters                code-style
     1  Extra spaces                             spaces
     2  Version in the title                     title-version
     1  All caps or all lowercase                title-case
     1  Artist name might be a typo              artist-typo
     1  Two artists in one field                 artist-combined
     1  Songwriter without a full name           writers-short
     2  Copyright line looks off                 rights-format
     2  Genre isn't on the usual list            genre-unknown
     5  Explicit field needs a yes or no         explicit-format
     1  Shorter than 30 seconds                  length-short
     1  Wrong release type                       type-mismatch

32 of these can be fixed for you: catalog-check fix sample/catalog.csv
```

Add `--show` to see every song, or `--only` to look at one kind of problem:

```console
$ catalog-check check sample/catalog.csv --only upc-format --only writers-short
48 releases, 175 songs
    20  ready to send
    11  worth a look first
    17  can't go out yet

Has to be fixed
     2  Barcode isn't valid                      upc-format
        row 16, Paper River: 614141000182
          The last number should be 0 if the others are right.
        row 19, Yellow Highway: 6.14141E+11
          A spreadsheet shortened this number, so the real one has to be looked up.

Worth a look
     1  Songwriter without a full name           writers-short
        row 143, Slow Station: Dean
          Probably Dean Foster, who's on other songs here.

32 of these can be fixed for you: catalog-check fix sample/catalog.csv
```

### Fix the easy ones

```console
$ catalog-check fix sample/catalog.csv -o fixed.csv --log changes.csv
Made 49 changes and saved fixed.csv
Every change is listed in changes.csv
Ready to send: 20 of 48 before, 36 of 48 now
22 problems left that need a person
```

It saves a copy and never touches your original. The log has every change, with what each cell said before.

An easy one has only one right answer. Everything else gets a suggestion if there is one, and waits for you.

| What it finds | What it does |
| --- | --- |
| `US-S1Z-25-00162` | Takes out the dashes, since they aren't part of the code |
| `USS1Z25O0162` | Changes the letter O to a zero, because only numbers go there |
| `CafÃ© Lumen` | Puts back `Café Lumen` |
| `Golden Road (feat. Nora Vale)` | Moves Nora Vale to the featured artist column |
| `3/14/2025` | Writes it as `2025-03-14`, since there's no 14th month |
| `3/4/2025` | Asks you. It could be March 4 or April 3. |
| `Dean` as a songwriter | Suggests Dean Foster, if he's the only Dean in the catalog |
| One ISRC on two songs | Asks you. It can't tell which song the code belongs to. |

### Work through the rest in a browser

```bash
catalog-check web sample/catalog.csv catalog.html
```

That's the page in the demo, with your catalog in it. It's one file, so you can send it to someone who doesn't use Python. They can fix things, undo them, and download the result.

### Stop a bad delivery

`check` exits with 0 if nothing is blocked, 1 if something is, and 2 if it couldn't read the file. Put it in front of whatever sends your releases:

```bash
catalog-check check catalog.csv && ./deliver.sh
```

`--skip title-case` leaves out a rule you don't want.

## What it checks

There are 37 rules. `catalog-check rules` lists them all with the reason for each one.

| Group | Looks for |
| --- | --- |
| Codes | ISRCs and barcodes that are missing, mistyped, shared by two songs or releases, or different for the same one |
| Names and titles | Artists spelled two ways, guests and versions stuck in the title, words stores don't allow, garbled letters, filler like "Track 7" |
| Credits | Songwriters who are missing or only have a first name |
| Dates and rights | Dates that could be read two ways, original dates that come after the release, missing copyright lines |
| Details | Genre, language, explicit labels, song lengths, gaps in the track list, singles marked as albums |

The rules about codes come from the [ISRC standard](https://isrc.ifpi.org/isrc-standard/structure) and [GS1](https://www.gs1.org/services/check-digit-calculator), which runs barcodes. The ones about titles and names come from the [Apple Music Style Guide](https://help.apple.com/itc/musicstyleguide/en.lproj/static.html) and [Spotify's metadata guidelines](https://support.spotify.com/us/artists/article/metadata-formatting-guidelines/). Where a rule has a source, it's linked in [`rules.json`](src/catalogcheck/rules.json) and in the demo.

Some problems stop a release and others are only worth a look. A missing songwriter stops it. A title in all caps doesn't, because sometimes that's how the artist writes it.

## Your spreadsheet

Save it as a CSV with one row per song. It needs a Title column, plus Artist, Release or ISRC. The rest are optional, and it'll tell you which ones it couldn't check.

It knows the common names for each column, like `Barcode` for UPC or `Composer` for Songwriters. Separate two names in one cell with a semicolon. Columns it doesn't recognize are left alone and saved with everything else.

<details>
<summary>Every column it knows</summary>

| Column | Also reads |
| --- | --- |
| Release | release title, album, album title, product title |
| UPC | upc/ean, ean, barcode, upc code |
| Release Artist | album artist, primary artist, product artist |
| Release Date | digital release date, street date |
| Original Release Date | original date, first release date |
| Type | release type, format, product type |
| Label | label name, record label |
| P Line | p-line, ℗ line, phonographic copyright |
| C Line | c-line, © line, copyright |
| Genre | primary genre, main genre |
| Disc | disc number, disc no, disc #, volume |
| Track | track number, track no, track #, sequence, # |
| Title | track title, song, song title, track name |
| Version | track version, title version, mix, subtitle |
| Artist | track artist, main artist, artists, track artists |
| Featured Artists | featured artist, featuring, features |
| ISRC | isrc code |
| Length | duration, time, track length, running time |
| Explicit | parental advisory, explicit content, advisory |
| Language | audio language, lyrics language |
| Songwriters | songwriter, writers, writer, composers, composer |

</details>

## Design decisions

- **A guess is never made for you.** A wrong fix is worse than a problem you know about, so it only makes changes that don't need judgment.
- **It checks again after every fix.** Repairing a garbled name can show that it's also spelled two ways. It keeps going until there's nothing easy left.
- **The oldest ISRC wins.** A recording keeps its code for life, so when one has two, it suggests the one from the earliest release. If the lengths are more than 10 seconds apart, it treats them as different recordings.
- **A mistake on an album is one problem.** If all 12 songs have the same bad barcode, you fix it once.
- **The page does its own checking.** It has to, because you can edit things and open your own file. The rules are written once in Python and once in JavaScript. A test runs both on 150 scrambled copies of the sample and compares every problem and every fix, word for word.

## Limits

- It can tell that a code is written correctly. It can't look up whether the code is registered to that song.
- It never hears the audio, so it trusts the length and explicit columns.
- The title rules expect English.
- Stores have their own genre lists. This one uses the names most of them share.
- Stores change their rules. Check with your distributor if something looks off.

## Development

```bash
pytest                # the browser test also needs Node.js, and is skipped without it
ruff check .
python scripts/make_sample.py sample   # recreate the made-up label

# Rebuild the online demo after changing the page, the rules or the sample
catalog-check web sample/catalog.csv docs/index.html \
  --note "A made-up record label" --back-to https://jacksonborbon.com/
```

The sample starts as a clean catalog, then a script plants 44 mistakes in it. The tests make sure it finds all of them, and that it finds nothing wrong with the clean one.

| File | Job |
| --- | --- |
| `src/catalogcheck/rules.json` | What each rule is called, why it matters, and where it comes from |
| `src/catalogcheck/catalog.py` | Read and save spreadsheets, and group songs into releases |
| `src/catalogcheck/checks.py` | Every check |
| `src/catalogcheck/codes.py` | ISRCs, barcodes, dates and lengths |
| `src/catalogcheck/text.py` | Compare names, repair garbled letters, capitalize titles |
| `src/catalogcheck/fixes.py` | Make the easy fixes and keep a log |
| `src/catalogcheck/cli.py` | Commands and output |
| `src/catalogcheck/web.py` and `page/` | The browser version |

## License

[MIT](LICENSE)
