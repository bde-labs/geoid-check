"""Command line: check a CSV, or print the drift between two county lists."""

import json
import sys
from typing import Callable, Dict, List, Optional, TextIO

from .checker import DataError, check_csv
from .countylist import CountyList, ListError, parse_list
from .drift import compare, group_lines
from .shape import WIDTHS

LIMIT = 64 * 1024 * 1024

USAGE = (
    "usage: python3 -B -m geoid_check --counties LIST [--also LIST] [--json]"
    " --col NAME=KIND [--col NAME=KIND ...] DATA.csv\n"
    "       python3 -B -m geoid_check --drift-report --counties LIST --also LIST [--json]\n"
    "KIND is one of: " + ", ".join(WIDTHS) + "\n"
)

NOT_CHECKED = (
    "whether a code is the right place for the row; tract, block group, block and ZCTA"
    " codes against any list; tract labels such as 2231.01; block suffix letters;"
    " the 14-digit GEO.ID form; tract boundary changes between census years"
)

Reader = Callable[[str], bytes]


class UsageError(Exception):
    """Bad command line."""


class InputError(Exception):
    """A file cannot be read or used."""


def read_file(path: str) -> bytes:
    """Read at most LIMIT + 1 bytes."""
    with open(path, "rb") as handle:
        return handle.read(LIMIT + 1)


class Options:
    def __init__(self) -> None:
        self.counties: Optional[str] = None
        self.also: Optional[str] = None
        self.json = False
        self.drift = False
        self.cols: Dict[str, str] = {}
        self.data: Optional[str] = None


def parse_args(argv: List[str]) -> Options:
    opts = Options()
    names: List[str] = []
    index = 0
    for arg in argv:
        try:
            arg.encode("utf-8")
        except UnicodeEncodeError:
            raise UsageError("an argument is not valid UTF-8") from None
        if any(ord(char) < 32 or ord(char) == 127 for char in arg):
            raise UsageError("an argument has a control character")
    while index < len(argv):
        arg = argv[index]
        if arg in ("--counties", "--also", "--col"):
            if index + 1 >= len(argv) or argv[index + 1].startswith("-"):
                raise UsageError("%s needs a value" % arg)
            value = argv[index + 1]
            index += 2
            if arg == "--counties":
                if opts.counties is not None:
                    raise UsageError("--counties given twice")
                opts.counties = value
            elif arg == "--also":
                if opts.also is not None:
                    raise UsageError("--also given twice")
                opts.also = value
            else:
                name, sep, kind = value.rpartition("=")
                if not sep or name == "":
                    raise UsageError("--col wants NAME=KIND, got %s" % json.dumps(value))
                if kind not in WIDTHS:
                    raise UsageError("unknown KIND %s" % json.dumps(kind))
                if kind in opts.cols:
                    raise UsageError("KIND %s given twice" % kind)
                if name in names:
                    raise UsageError("column %s given twice" % json.dumps(name))
                names.append(name)
                opts.cols[kind] = name
            continue
        if arg in ("--json", "--drift-report"):
            attr = "json" if arg == "--json" else "drift"
            if getattr(opts, attr):
                raise UsageError("%s given twice" % arg)
            setattr(opts, attr, True)
        elif arg.startswith("-"):
            raise UsageError("unknown option %s" % json.dumps(arg))
        elif opts.data is not None:
            raise UsageError("give one DATA.csv")
        else:
            opts.data = arg
        index += 1
    if opts.counties is None:
        raise UsageError("--counties is required")
    if opts.drift:
        if opts.also is None:
            raise UsageError("--drift-report needs --also")
        if opts.cols or opts.data is not None:
            raise UsageError("--drift-report takes no --col and no DATA.csv")
    else:
        if not opts.cols:
            raise UsageError("give at least one --col NAME=KIND")
        if opts.data is None:
            raise UsageError("give one DATA.csv")
    return opts


def load_text(path: str, reader: Reader) -> str:
    try:
        raw = reader(path)
    except OSError:
        raise InputError("%s: input error: cannot read file" % path) from None
    if len(raw) > LIMIT:
        raise InputError("%s: input error: larger than %d bytes" % (path, LIMIT))
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError("%s: input error: not UTF-8 text" % path) from None


def load_list(path: str, reader: Reader) -> CountyList:
    text = load_text(path, reader)
    try:
        return parse_list(path, text)
    except ListError as error:
        raise InputError("%s: input error: %s" % (path, error)) from None


def run(opts: Options, reader: Reader, stdout: TextIO) -> int:
    assert opts.counties is not None
    counties = load_list(opts.counties, reader)
    also = load_list(opts.also, reader) if opts.also is not None else None
    if opts.drift:
        assert also is not None
        drift = compare(counties, also)
        if opts.json:
            payload = {
                "first": counties.label,
                "second": also.label,
                "only_in_first": [c._asdict() for c in drift.only_in_first],
                "only_in_second": [c._asdict() for c in drift.only_in_second],
            }
            stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        else:
            for label, items in ((counties.label, drift.only_in_first), (also.label, drift.only_in_second)):
                stdout.write("only in %s (%d counties):\n" % (label, len(items)))
                for line in group_lines(items):
                    stdout.write(line + "\n")
        return 0
    assert opts.data is not None
    text = load_text(opts.data, reader)
    try:
        result = check_csv(text, opts.cols, counties, also)
    except DataError as error:
        raise InputError("%s: input error: %s" % (opts.data, error)) from None
    if opts.json:
        payload = {
            "file": opts.data,
            "rows": result.rows,
            "findings": [f._asdict() for f in result.findings],
            "not_checked": NOT_CHECKED,
        }
        stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    else:
        for f in result.findings:
            stdout.write("%s:%d %s %s %s: %s\n" % (opts.data, f.row, f.column, f.check, f.severity, f.message))
        stdout.write("%s: %d row(s), %d finding(s)\n" % (opts.data, result.rows, len(result.findings)))
        stdout.write("not checked: %s\n" % NOT_CHECKED)
    return 1 if any(f.severity == "error" for f in result.findings) else 0


def main(
    argv: List[str],
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
    reader: Reader = read_file,
) -> int:
    try:
        opts = parse_args(argv)
    except UsageError as error:
        stderr.write(USAGE + "error: %s\n" % error)
        return 2
    try:
        return run(opts, reader, stdout)
    except InputError as error:
        stderr.write("%s\n" % error)
        return 2


def main_cli() -> int:
    return main(sys.argv[1:], sys.stdout, sys.stderr)
