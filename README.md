# Catalog Checker

[![tests](https://github.com/jacksonborbon/catalog-check/actions/workflows/tests.yml/badge.svg)](https://github.com/jacksonborbon/catalog-check/actions/workflows/tests.yml)

Finds wrong codes, missing credits, and other mistakes in a music catalog before it goes out to stores.

Give it a spreadsheet with one row per song. It tells you which releases are ready to send, fixes the easy mistakes, and gives you a list of the rest.

![Fixing the easy ones takes the example from 20 releases ready to 36, then a date that could be read two ways gets picked by hand](docs/demo.gif)

**[Try it in your browser](https://jacksonborbon.com/demo/catalog-check/)**. You can open your own spreadsheet there too. It stays on your computer.

## When you'd use it

- **Sending out a release.** Find out what's wrong with it before a store does.
- **Cleaning up an old catalog.** Fix the same few mistakes everywhere in one go.
- **Switching distributors.** Stores use the ISRC to match a song to its plays, so get those right before you move.
- **An artist with two pages.** It finds every way a name is written and picks the one you use most.
- **Missing info.** Get a list of what you still need from each artist.

## Why I built it

I ran an independent record label for five years. Part of that was going back through more than 1,600 older songs to fix their credits and ID codes. Streaming services rely on those to know what got played and who to pay, and one wrong character is hard to spot in a spreadsheet.

The label and songs in `sample` are made up.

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
     1  Two songs with the same ISRC             isrc-shared
     2  UPC isn't valid                          upc-format
     1  Songs on a release don't match           release-mixed
     1  Placeholder text                         placeholder
     4  Garbled letters                          garbled
     2  Featured artist in the title             title-feat
     2  Words stores don't allow in a title      title-banned
     2  Artist written two ways                  artist-style
     2  No songwriter                            writers-missing
     5  Date isn't in the right format           date-format
     1  Explicit is blank                        explicit-missing
     1  Track numbers don't line up              track-order

Worth a look
     1  One song with two ISRCs                  isrc-split
     1  No UPC                                   upc-missing
     5  Dashes or spaces in a code               code-style
     1  Extra spaces                             spaces
     2  Version in the title                     title-version
     1  All caps or all lowercase                title-case
     1  Artist name could be a typo              artist-typo
     1  Two artists in one field                 artist-combined
     1  Songwriter needs a full name             writers-short
     1  Splits don't add up to 100%              splits-total
     2  P line or C line looks off               rights-format
     2  Genre isn't one stores use               genre-unknown
     5  Explicit should be yes, no or clean      explicit-format
     1  Shorter than 30 seconds                  length-short
     1  Single, EP or album is wrong             type-mismatch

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
     2  UPC isn't valid                          upc-format
        row 16, Paper River: 614141000182
          The last number should be 0 if the others are right.
        row 19, Yellow Highway: 61414000159
          It has 11 numbers instead of 12 or 13.

Worth a look
     1  Songwriter needs a full name             writers-short
        row 143, Slow Station: Dean
          Probably Dean Foster, who's on other songs here.

32 of these can be fixed for you: catalog-check fix sample/catalog.csv
```

### Fix the easy ones

```console
$ catalog-check fix sample/catalog.csv -o fixed.xlsx
Fixed 32 problems (49 cells) and saved fixed.xlsx
Ready to send: 20 of 48 before, 36 of 48 now
21 problems left that need a person
```

It saves a copy and leaves your original alone. The Excel file has a second sheet with everything that changed. For a CSV, add `--log changes.csv` to get the same list.

It only fixes what has one right answer. For the rest, it makes a suggestion if it has one and lets you decide.

| What it finds | What it does |
| --- | --- |
| `US-S1Z-25-00162` | Takes out the dashes, since they aren't part of the code |
| `USS1Z25O0162` | Changes the letter O to a zero, because only numbers go there |
| `CafÃ© Lumen` | Puts back `Café Lumen` |
| `Golden Road (feat. Nora Vale)` | Moves Nora Vale to the featured artist column |
| `3/14/2025` | Writes it as `2025-03-14`, since there's no 14th month |
| `3/4/2025` | Asks you. It could be March 4 or April 3. |
| `Dean` as a songwriter | Suggests Dean Foster, if he's the only Dean in the catalog |
| Two songs with one ISRC | Tells you which came out first, and asks for the other one's code |

### Work through the rest in a browser

```bash
catalog-check web sample/catalog.csv catalog.html
```

This is the page from the demo with your catalog in it. It's one file, so you can send it to somebody who doesn't use Python. They can fix things, undo them, and download the result for Excel.

### Stop a bad delivery

`check` exits with 0 if nothing is blocked, 1 if something is, and 2 if it couldn't read the file. Put it in front of whatever sends your releases:

```bash
catalog-check check catalog.xlsx && ./deliver.sh
```

`--skip title-case` leaves out a rule you don't want.

## What it checks

There are 38 rules. `catalog-check rules` lists them with the reason for each one.

| Group | Looks for |
| --- | --- |
| Codes | ISRCs and UPCs that are missing, mistyped, or on two things at once |
| Names and titles | Artists written two ways, guests and versions stuck in the title, words stores don't allow, garbled letters, placeholders like "Track 7" |
| Credits | Songwriters who are missing or only have one name, and splits that don't add up to 100% |
| Dates and rights | Dates that could be read two ways, original dates after the release date, missing P and C lines |
| Details | Genre, language, explicit labels, song lengths, gaps in the track list, singles marked as albums |

The rules for codes come from the [ISRC standard](https://isrc.ifpi.org/isrc-standard/structure) and [GS1](https://www.gs1.org/services/check-digit-calculator), which runs barcodes. The ones for titles and names come from the [Apple Music Style Guide](https://help.apple.com/itc/musicstyleguide/en.lproj/static.html) and [Spotify's metadata guidelines](https://support.spotify.com/us/artists/article/metadata-formatting-guidelines/). If a rule has a source, it's linked in [`rules.json`](src/catalogcheck/rules.json) and in the demo.

Some problems stop a release, and others are only worth a look. A missing songwriter stops it. A title in all caps doesn't, because sometimes that's how the artist writes it.

## Your spreadsheet

Use an Excel file (`.xlsx`) or a CSV with one row per song. It needs a column for the song title, and one for the artist, release or ISRC. The rest are optional, and it'll tell you what it couldn't check.

The Excel file is the better choice. Excel rounds long numbers when it saves a CSV, so the UPC 614141000012 can turn into 6.14E+11. The Excel file still has every digit. Files saved from here store codes as text, so Excel leaves them alone.

It knows the common names for each column. If yours is different, say what it is:

```bash
catalog-check check catalog.xlsx --column "Name of Track=title"
```

Separate two names in one cell with a semicolon. Songwriter splits go after the name, like `Ruth Adler 60%; Hank Miller 40%`. Columns it doesn't know are left alone and saved with everything else.

<details>
<summary>Every column it knows</summary>

| Column | Also reads |
| --- | --- |
| Release | release title, release name, album, album title, album name, product, product title, product name |
| UPC | ean, upc/ean, ean/upc, upc code, barcode, release upc, product upc, gtin, icpn |
| Release artist | release artist name, album artist, product artist |
| Release date | digital release date, street date, live date |
| Original release date | original date, first release date |
| Type | release type, product type, format |
| Label | label name, record label, release label, imprint |
| P line | p copyright, phonographic copyright, (p) |
| C line | c copyright, copyright, (c) |
| Genre | primary genre, main genre |
| Disc | disc number, disc no, volume, volume number |
| Track | track number, track no, track num, number, position |
| Title | track title, track name, song, song title, song name, recording title, recording name |
| Version | track version, title version, recording version, version title, mix, mix name, subtitle |
| Artist | artists, artist name, track artist, track artists, main artist, main artists, primary artist, primary artists, recording artist, display artist, performer |
| Featured artists | featured artist, featuring, features, feat, featured, guest artist |
| ISRC | isrc code, track isrc, recording isrc |
| Length | track length, duration, track duration, recording duration, time, running time |
| Explicit | explicit content, explicit lyrics, parental advisory, advisory |
| Language | audio language, lyrics language, track language |
| Songwriters | songwriter, writers, writer, composers, composer, writer names, composer names, written by |

</details>

## Design decisions

- **It never guesses for you.** A wrong fix is worse than a problem you know about, so it only makes changes that don't take any judgment.
- **It checks again after every fix.** Repairing a garbled name can show that it's also written two ways. It keeps going until there's nothing easy left.
- **The oldest ISRC wins.** A recording keeps its code for life, so when a song has two, it suggests the one from the earliest release. If the lengths are more than 10 seconds apart, it treats them as different recordings.
- **A mistake on an album counts once.** If all 12 songs have the same bad UPC, you fix it in one place.
- **The page does its own checking.** You can edit things and open your own file there, so it can't rely on answers worked out ahead of time. The checks are written once in Python and once in JavaScript. A test runs both on 150 scrambled copies of the example and compares every problem and every fix, word for word.

## Limits

- It can tell when a code is typed wrong. It can't look up who the code belongs to. [ISRC Search](https://isrcsearch.ifpi.org/) can.
- It can't hear the audio, so it trusts the length and explicit columns.
- It only changes your file. To change something that's already in stores, send it to your distributor.
- The title rules expect English.
- Every store has its own genre list. This one uses the names most of them share.

## Development

```bash
pytest                # the browser test also needs Node.js, and is skipped without it
ruff check .
python scripts/make_sample.py sample   # recreate the made-up label

# Rebuild the online demo after changing the page, the rules or the sample
catalog-check web sample/catalog.csv docs/index.html \
  --note "A made-up label that's switching distributors" --back-to https://jacksonborbon.com/
```

The sample starts as a clean catalog, then a script plants 45 mistakes in it. The tests make sure it finds all of them, and that it finds nothing wrong with the clean one.

| File | Job |
| --- | --- |
| `src/catalogcheck/rules.json` | What each rule is called, why it matters, and where it comes from |
| `src/catalogcheck/catalog.py` | Match up the columns, and group songs into releases |
| `src/catalogcheck/sheets.py` | Read and write Excel files |
| `src/catalogcheck/checks.py` | Every check |
| `src/catalogcheck/codes.py` | ISRCs, barcodes, dates and lengths |
| `src/catalogcheck/text.py` | Compare names, repair garbled letters, capitalize titles |
| `src/catalogcheck/fixes.py` | Make the easy fixes and keep a log |
| `src/catalogcheck/cli.py` | Commands and output |
| `src/catalogcheck/web.py` and `page/` | The browser version |

## License

[MIT](LICENSE)
