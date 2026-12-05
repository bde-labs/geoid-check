"""Read a Census county list in the reference or the Gazetteer layout."""

import re
from typing import Dict, List, NamedTuple

REFERENCE_START = ["STATE", "STATEFP", "COUNTYFP", "COUNTYNS", "COUNTYNAME"]
GAZETTEER_START = ["USPS", "GEOID", "GEOIDFQ", "ANSICODE", "NAME"]

_TWO = re.compile(r"[0-9]{2}")
_THREE = re.compile(r"[0-9]{3}")
_FIVE = re.compile(r"[0-9]{5}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class ListError(Exception):
    """The county list cannot be used."""


class County(NamedTuple):
    code: str
    name: str
    usps: str


class CountyList(NamedTuple):
    label: str
    layout: str
    counties: Dict[str, County]
    states: Dict[str, str]


def parse_list(label: str, text: str) -> CountyList:
    """Parse pipe-delimited list text. Raise ListError on any doubt."""
    lines = [line[:-1] if line.endswith("\r") else line for line in text.split("\n")]
    if lines[-1] == "":
        lines.pop()
    if not lines:
        raise ListError("empty county list")
    header = [field.strip() for field in lines[0].split("|")]
    if header[:5] == REFERENCE_START:
        layout = "reference"
    elif header[:5] == GAZETTEER_START:
        layout = "gazetteer"
    else:
        raise ListError(
            "unknown county list header (want STATE|STATEFP|COUNTYFP|COUNTYNS|COUNTYNAME"
            " or USPS|GEOID|GEOIDFQ|ANSICODE|NAME)"
        )
    counties: Dict[str, County] = {}
    states: Dict[str, str] = {}
    for number, line in enumerate(lines[1:], start=2):
        if line.strip() == "":
            continue
        if _CONTROL.search(line):
            raise ListError("line %d: control character" % number)
        fields: List[str] = [field.strip() for field in line.split("|")]
        if len(fields) < len(header):
            raise ListError("line %d: %d fields, header has %d" % (number, len(fields), len(header)))
        if layout == "reference":
            statefp, countyfp = fields[1], fields[2]
            if not _TWO.fullmatch(statefp) or not _THREE.fullmatch(countyfp):
                raise ListError("line %d: bad STATEFP or COUNTYFP" % number)
            code, name, usps = statefp + countyfp, fields[4], fields[0]
        else:
            code, name, usps = fields[1], fields[4], fields[0]
            if not _FIVE.fullmatch(code):
                raise ListError("line %d: bad GEOID" % number)
        if code in counties:
            raise ListError("line %d: county %s repeated" % (number, code))
        counties[code] = County(code, name, usps)
        states.setdefault(code[:2], usps)
    if not counties:
        raise ListError("no county rows")
    return CountyList(label, layout, counties, states)
