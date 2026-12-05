# geoid-check

Check Census place codes in a CSV for shape errors and county-list membership.

[![Checks](https://github.com/bde-labs/geoid-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/geoid-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a county list and a CSV on your machine.
uvx --from git+https://github.com/bde-labs/geoid-check geoid-check --counties path/to/counties.txt --col state=state --col county5=county5 path/to/places.csv

# Or install as a CLI command, then pass local files
pipx install git+https://github.com/bde-labs/geoid-check
geoid-check --counties path/to/counties.txt --col state=state --col county5=county5 path/to/places.csv
```

`uvx` and `pipx` do not ship sample files. This repository does not bundle a Census list. Pass files that already exist on your machine. A one-row check against a one-county list exits 0:

```
/tmp/sf-places.csv: 1 row(s), 0 finding(s)
not checked: whether a code is the right place for the row; tract, block group, block and ZCTA codes against any list; tract labels such as 2231.01; block suffix letters; the 14-digit GEO.ID form; tract boundary changes between census years
```

That output is from a pipe-delimited list whose header is `USPS|GEOID|GEOIDFQ|ANSICODE|NAME|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG`, one data row `TX|48201|0500000US48201|01383886|Harris County|0|0|0|0|0|0`, and a CSV:

```
state,county5
48,48201
```

`--bogus` exits 2. `--drift-report` exits 0.

An offline checker for the Census place codes in a CSV file: state, county, census tract, block group, block and ZCTA codes. It finds spreadsheet damage (a lost leading zero, a `.0` float suffix), codes that are not in a county list you give it, counties that changed between two Census list years, and a tract, block group or block whose leading digits do not match the county or tract beside it.

This is an engineering demo, tested on made-up rows. It checks code shape and list membership, not whether a code is the right place for a row. The Census files win.

It reads only the files you name. It never opens a network connection, never writes a file and never turns a code into a number.

## Run

Python 3.9 or newer, standard library only.

```
python3 -B -m geoid_check --counties LIST [--also LIST] [--json] --col NAME=KIND [--col NAME=KIND ...] DATA.csv
python3 -B -m geoid_check --drift-report --counties LIST --also LIST [--json]
```

- `--col NAME=KIND` maps a CSV header name to a code kind. Give each kind and each name once. If the name itself has `=` in it, the last `=` splits name from kind.
- `KIND` is one of `state` (2 digits), `county3` (3), `county5` (5), `tract6` (6), `tract11` (11), `bg12` (12), `block15` (15) or `zcta5` (5).
- `--counties LIST` is the county list to check against. `--also LIST` is a second list, usually another year.
- `--drift-report` prints the counties only in the first list and only in the second, grouped by state.
- No file name or column name may start with `-` (write `./-name.csv` instead), and no argument may hold a control character or bytes that are not UTF-8.

### County lists

The tool never downloads a list. Save one of these Census files and pass its path:

- the county reference file, pipe-delimited, header `STATE|STATEFP|COUNTYFP|COUNTYNS|COUNTYNAME|...`, for example `https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt`;
- the Gazetteer county file (unzip it first), pipe-delimited, header `USPS|GEOID|GEOIDFQ|ANSICODE|NAME|...`, for example `https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_counties_national.zip`.

The layout is found from the header line. Lists must be UTF-8 and pipe-delimited (older tab-delimited Gazetteer files are not read). A bad header, a short line, a control character, a bad code or a repeated county stops the run with an input error.

## Output

One line per finding, then a summary and the "not checked" line:

```
data.csv:7 county5 float-suffix error: "48201.0" ends in a float suffix; as a code it is "48201"
data.csv: 15 row(s), 1 finding(s)
not checked: whether a code is the right place for the row; ...
```

The row number is the line number in the file (the last line of the record when a quoted value spans lines). Empty lines are skipped; a line holding only spaces is a row. A file with only a header has 0 rows and exits 0. `--json` prints `{"file", "rows", "findings", "not_checked"}` with each finding as `{"row", "column", "check", "severity", "message"}`.

Exit codes: 1 when there is any `error` finding, 0 when there is none, 2 for a usage error or an input error (a file that cannot be read, is larger than 64 MiB, is not UTF-8, has bad CSV quoting, a field longer than 131,072 characters or a NUL character, has no header on its first line, or lacks a mapped column). `--drift-report` exits 0.

## What it checks

Every finding is an `error`.

Shape, for each mapped cell, in this order (values are never trimmed):

| Check | When |
|---|---|
| `empty` | the cell is empty (a missing cell in a short row counts as empty) |
| `float-suffix` | digits then `.0` (or `.00`...), the mark a float column leaves; the message gives the code with zeros put back |
| `non-digit` | any character other than ASCII 0 to 9 (spaces, `-`, `E+`, other scripts' digits) |
| `zero-lost` | too few digits; the message gives the value padded with leading zeros |
| `width` | too many digits |

Only cells that pass the shape check take part in the checks below.

Codes, against `--counties` (state codes are not compared with `--also`):

| Check | When |
|---|---|
| `unknown-state` | a `state` cell is not the first two digits of any county in the list |
| `unknown-county` | the row's county is not in the list |
| `vintage-drift` | the row's county is not in `--counties` but is in `--also` (replaces `unknown-county`) |

The row's county comes from the `county5` column when it is mapped; else from `state` plus `county3` when both are mapped (reported on `county3`); else from the first five digits of `tract11`, `bg12` or `block15` (the first of these that is mapped).

Parts, `parts-mismatch`:

- `county5` does not end with `county3`, or `tract11` does not end with `tract6`;
- each code does not start with the next lower code in the row: state, county, tract, block group, block. The county is `county5` when that column is mapped, else `state` + `county3`; the tract is `tract11` when that column is mapped, else county + `tract6`. When a mapped column's cell is bad, that level is skipped and the next lower valid level is used. Only `county5`, `tract11`, `bg12` and `block15` columns are reported.

## Not checked

Whether a code is the right place for the row; tract, block group, block and ZCTA codes against any list; tract labels such as `2231.01`; block suffix letters; the 14-digit `GEO.ID` form; tract boundary changes between census years.

## Example: 2020 list against 2025 Gazetteer

On the two Census files above, `--drift-report --counties national_county2020.txt --also 2025_Gaz_counties_national.txt` lists 22 counties only in 2020 (the 8 Connecticut counties `09001` to `09015`, and 14 rows in American Samoa, Guam, the Northern Mariana Islands, the U.S. Minor Outlying Islands and the U.S. Virgin Islands, which the Gazetteer file does not carry) and 9 only in 2025 (the Connecticut planning regions `09110` to `09190`).

## Sources

- Census, Understanding Geographic Identifiers (GEOIDs): https://www.census.gov/programs-surveys/geography/guidance/geo-identifiers.html
- Census county reference file 2020 and 2025 Gazetteer county file, linked above.

## Test

```
bash check
```

The tests build small county lists (real Census codes and names, which are public facts) and made-up CSV rows in memory. They need no network and write no files.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/geoid-check/issues) or start a [discussion](https://github.com/bde-labs/geoid-check/discussions). Run `bash check` from the repository root to verify all tests offline.
