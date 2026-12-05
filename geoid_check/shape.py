"""Code kinds and the shape check for one cell. Codes stay text."""

import json
import re
from typing import Dict, Optional, Tuple

WIDTHS: Dict[str, int] = {
    "state": 2,
    "county3": 3,
    "county5": 5,
    "tract6": 6,
    "tract11": 11,
    "bg12": 12,
    "block15": 15,
    "zcta5": 5,
}

_DIGITS = re.compile(r"[0-9]+")
_FLOAT = re.compile(r"([0-9]+)\.0+")


def show(value: str) -> str:
    """Quote a cell for a message: JSON escapes, at most 40 characters."""
    if len(value) > 40:
        return json.dumps(value[:40]) + "..."
    return json.dumps(value)


def count_digits(count: int) -> str:
    """Say `1 digit` or `<count> digits`."""
    return "1 digit" if count == 1 else "%d digits" % count


def check_cell(value: str, kind: str) -> Optional[Tuple[str, str]]:
    """Return (check id, message) for a bad cell, or None when it is valid."""
    width = WIDTHS[kind]
    if value == "":
        return ("empty", "no value")
    match = _FLOAT.fullmatch(value)
    if match:
        number = match.group(1)
        if len(number) <= width:
            return (
                "float-suffix",
                "%s ends in a float suffix; as a code it is %s"
                % (show(value), show(number.zfill(width))),
            )
        return (
            "float-suffix",
            "%s ends in a float suffix and has %s, not %d"
            % (show(value), count_digits(len(number)), width),
        )
    if not _DIGITS.fullmatch(value):
        return ("non-digit", "%s has characters other than 0 to 9" % show(value))
    if len(value) < width:
        return (
            "zero-lost",
            "%s has %s, not %d; with leading zeros it is %s"
            % (show(value), count_digits(len(value)), width, show(value.zfill(width))),
        )
    if len(value) > width:
        return ("width", "%s has %s, not %d" % (show(value), count_digits(len(value)), width))
    return None
