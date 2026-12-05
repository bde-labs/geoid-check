"""Check the mapped columns of CSV rows: shape, list membership, drift, parts."""

import csv
import io
from typing import Dict, List, NamedTuple, Optional, Tuple

from .countylist import CountyList
from .shape import check_cell, show


class DataError(Exception):
    """The data file cannot be checked."""


class Finding(NamedTuple):
    row: int
    column: str
    check: str
    severity: str
    message: str


class Result(NamedTuple):
    rows: int
    findings: List[Finding]


# A level value and the column names it came from.
Level = Tuple[str, Tuple[str, ...]]

_LEVEL_NAMES = {2: "state", 5: "county", 11: "tract", 12: "block group"}


def _levels(valid: Dict[str, str], cols: Dict[str, str]) -> List[Tuple[int, Level, Optional[str]]]:
    """Build (width, (value, sources), single column or None) from state up to block.

    `valid` maps kind to the valid cell value; `cols` maps kind to column name.
    """
    out: List[Tuple[int, Level, Optional[str]]] = []
    if "state" in valid:
        out.append((2, (valid["state"], (cols["state"],)), cols["state"]))
    county: Optional[Level] = None
    if "county5" in cols:
        if "county5" in valid:
            county = (valid["county5"], (cols["county5"],))
            out.append((5, county, cols["county5"]))
    elif "state" in valid and "county3" in valid:
        county = (valid["state"] + valid["county3"], (cols["state"], cols["county3"]))
        out.append((5, county, None))
    if "tract11" in cols:
        if "tract11" in valid:
            out.append((11, (valid["tract11"], (cols["tract11"],)), cols["tract11"]))
    elif county is not None and "tract6" in valid:
        out.append((11, (county[0] + valid["tract6"], county[1] + (cols["tract6"],)), None))
    if "bg12" in valid:
        out.append((12, (valid["bg12"], (cols["bg12"],)), cols["bg12"]))
    if "block15" in valid:
        out.append((15, (valid["block15"], (cols["block15"],)), cols["block15"]))
    return out


def _county_source(valid: Dict[str, str], cols: Dict[str, str]) -> Optional[Tuple[str, str]]:
    """Return (5-digit county code, column to report on), or None."""
    if "county5" in cols:
        return (valid["county5"], cols["county5"]) if "county5" in valid else None
    if "state" in cols and "county3" in cols:
        if "state" in valid and "county3" in valid:
            return (valid["state"] + valid["county3"], cols["county3"])
        return None
    for kind in ("tract11", "bg12", "block15"):
        if kind in cols:
            return (valid[kind][:5], cols[kind]) if kind in valid else None
    return None


def check_row(
    number: int,
    cells: Dict[str, str],
    cols: Dict[str, str],
    counties: CountyList,
    also: Optional[CountyList],
) -> List[Finding]:
    """Check one row. `cells` maps column name to cell text."""
    findings: List[Finding] = []
    valid: Dict[str, str] = {}
    for kind, column in cols.items():
        value = cells.get(column, "")
        bad = check_cell(value, kind)
        if bad is None:
            valid[kind] = value
        else:
            findings.append(Finding(number, column, bad[0], "error", bad[1]))

    if "state" in valid and valid["state"] not in counties.states:
        findings.append(
            Finding(
                number,
                cols["state"],
                "unknown-state",
                "error",
                "state %s is not in %s" % (show(valid["state"]), counties.label),
            )
        )
    source = _county_source(valid, cols)
    if source is not None and source[0] not in counties.counties:
        code, column = source
        if also is not None and code in also.counties:
            findings.append(
                Finding(
                    number,
                    column,
                    "vintage-drift",
                    "error",
                    "county %s (%s) is not in %s but is in %s"
                    % (show(code), also.counties[code].name, counties.label, also.label),
                )
            )
        else:
            findings.append(
                Finding(
                    number,
                    column,
                    "unknown-county",
                    "error",
                    "county %s is not in %s" % (show(code), counties.label),
                )
            )

    if "county3" in valid and "county5" in valid and valid["county5"][2:] != valid["county3"]:
        findings.append(
            Finding(
                number,
                cols["county5"],
                "parts-mismatch",
                "error",
                "%s ends with %s, but %s is %s"
                % (show(valid["county5"]), show(valid["county5"][2:]), cols["county3"], show(valid["county3"])),
            )
        )
    if "tract6" in valid and "tract11" in valid and valid["tract11"][5:] != valid["tract6"]:
        findings.append(
            Finding(
                number,
                cols["tract11"],
                "parts-mismatch",
                "error",
                "%s ends with %s, but %s is %s"
                % (show(valid["tract11"]), show(valid["tract11"][5:]), cols["tract6"], show(valid["tract6"])),
            )
        )
    levels = _levels(valid, cols)
    for index in range(1, len(levels)):
        _, (value, _), column = levels[index]
        lower_width, (lower, sources), _ = levels[index - 1]
        if column is None:
            continue
        if value[:lower_width] != lower:
            findings.append(
                Finding(
                    number,
                    column,
                    "parts-mismatch",
                    "error",
                    "%s starts with %s, but the %s is %s (from %s)"
                    % (
                        show(value),
                        show(value[:lower_width]),
                        _LEVEL_NAMES[lower_width],
                        show(lower),
                        " + ".join(sources),
                    ),
                )
            )
    return findings


def check_csv(
    text: str,
    cols: Dict[str, str],
    counties: CountyList,
    also: Optional[CountyList],
) -> Result:
    """Check CSV text. `cols` maps kind to column name. Raise DataError on bad input."""
    if "\x00" in text:
        line = text.count("\n", 0, text.index("\x00")) + 1
        raise DataError("NUL character on line %d" % line)
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader, None)
        if not header:
            raise DataError("no header row")
        for column in cols.values():
            count = header.count(column)
            if count == 0:
                raise DataError("no column %s in the header" % show(column))
            if count > 1:
                raise DataError("column %s appears %d times in the header" % (show(column), count))
        positions = {column: header.index(column) for column in cols.values()}
        findings: List[Finding] = []
        rows = 0
        for record in reader:
            if not record:
                continue
            rows += 1
            cells = {
                column: (record[position] if position < len(record) else "")
                for column, position in positions.items()
            }
            findings.extend(check_row(reader.line_num, cells, cols, counties, also))
    except csv.Error:
        raise DataError("CSV error near line %d" % reader.line_num) from None
    return Result(rows, findings)
