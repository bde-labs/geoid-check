"""Compare two county lists by 5-digit code."""

from typing import List, NamedTuple

from .countylist import County, CountyList


class Drift(NamedTuple):
    only_in_first: List[County]
    only_in_second: List[County]


def compare(first: CountyList, second: CountyList) -> Drift:
    """Return the counties only in the first list and only in the second, by code."""
    only_first = [first.counties[code] for code in sorted(set(first.counties) - set(second.counties))]
    only_second = [second.counties[code] for code in sorted(set(second.counties) - set(first.counties))]
    return Drift(only_first, only_second)


def group_lines(counties: List[County]) -> List[str]:
    """One line per state: `  <USPS> <state code>: <code> <code> ...`, in code order."""
    lines: List[str] = []
    current = ""
    codes: List[str] = []
    usps = ""
    for county in counties:
        state = county.code[:2]
        if state != current:
            if codes:
                lines.append("  %s %s: %s" % (usps, current, " ".join(codes)))
            current, usps, codes = state, county.usps, []
        codes.append(county.code)
    if codes:
        lines.append("  %s %s: %s" % (usps, current, " ".join(codes)))
    return lines
