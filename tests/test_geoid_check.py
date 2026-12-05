"""Tests for geoid_check. Every list and CSV is built in memory; nothing is written."""

import io
import json
import os
import unittest
from typing import Dict, List, Tuple

from geoid_check.checker import DataError, check_csv
from geoid_check.cli import LIMIT, NOT_CHECKED, main, read_file
from geoid_check.countylist import ListError, parse_list
from geoid_check.shape import WIDTHS, check_cell

# Real Census codes and names (public facts). Other fields are placeholders.
GAZ_HEADER = "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG"
GAZ_ROWS = [
    ("AL", "01001", "00161526", "Autauga County"),
    ("CT", "09110", "02830244", "Capitol Planning Region"),
    ("CT", "09120", "02830245", "Greater Bridgeport Planning Region"),
    ("CT", "09130", "02830246", "Lower Connecticut River Valley Planning Region"),
    ("CT", "09140", "02830249", "Naugatuck Valley Planning Region"),
    ("CT", "09150", "02830250", "Northeastern Connecticut Planning Region"),
    ("CT", "09160", "02830251", "Northwest Hills Planning Region"),
    ("CT", "09170", "02830252", "South Central Connecticut Planning Region"),
    ("CT", "09180", "02830253", "Southeastern Connecticut Planning Region"),
    ("CT", "09190", "02830254", "Western Connecticut Planning Region"),
    ("TX", "48201", "01383886", "Harris County"),
    ("PR", "72001", "01804480", "Adjuntas Municipio"),
]
REF_HEADER = "STATE|STATEFP|COUNTYFP|COUNTYNS|COUNTYNAME|CLASSFP|FUNCSTAT"
REF_ROWS = [
    ("AL", "01", "001", "00161526", "Autauga County"),
    ("CT", "09", "001", "00212794", "Fairfield County"),
    ("CT", "09", "003", "00212338", "Hartford County"),
    ("CT", "09", "005", "00212796", "Litchfield County"),
    ("CT", "09", "007", "00212797", "Middlesex County"),
    ("CT", "09", "009", "00212798", "New Haven County"),
    ("CT", "09", "011", "00212799", "New London County"),
    ("CT", "09", "013", "00212668", "Tolland County"),
    ("CT", "09", "015", "00212801", "Windham County"),
    ("TX", "48", "201", "01383886", "Harris County"),
    ("AS", "60", "010", "01805240", "Eastern District"),
    ("PR", "72", "001", "01804480", "Adjuntas Municipio"),
]


def gazetteer_text() -> str:
    lines = [GAZ_HEADER]
    for usps, geoid, ansi, name in GAZ_ROWS:
        lines.append("|".join([usps, geoid, "0500000US" + geoid, ansi, name, "0", "0", "0", "0", "0", "0"]))
    return "\n".join(lines) + "\n"


def reference_text() -> str:
    lines = [REF_HEADER]
    for usps, statefp, countyfp, ns, name in REF_ROWS:
        lines.append("|".join([usps, statefp, countyfp, ns, name, "H1", "A"]))
    return "\n".join(lines) + "\n"


COLS4 = ["--col", "state=state", "--col", "county3=county3", "--col", "county5=county5", "--col", "tract11=tract11"]
HEADER4 = "state,county3,county5,tract11"


def run(argv: List[str], files: Dict[str, bytes]) -> Tuple[int, str, str]:
    def reader(path: str) -> bytes:
        if path not in files:
            raise OSError("missing")
        return files[path]

    out, err = io.StringIO(), io.StringIO()
    code = main(argv, out, err, reader)
    return code, out.getvalue(), err.getvalue()


def lists() -> Dict[str, bytes]:
    return {"c2025.txt": gazetteer_text().encode(), "c2020.txt": reference_text().encode()}


def check(rows: List[str], header: str = HEADER4, cols: List[str] = COLS4, also: bool = False) -> List[Tuple[int, str, str, str]]:
    files = lists()
    files["data.csv"] = (header + "\n" + "\n".join(rows) + "\n").encode()
    argv = ["--counties", "c2025.txt"] + (["--also", "c2020.txt"] if also else []) + cols + ["--json", "data.csv"]
    code, out, err = run(argv, files)
    assert err == "", err
    payload = json.loads(out)
    found = [(f["row"], f["column"], f["check"], f["message"]) for f in payload["findings"]]
    assert code == (1 if found else 0)
    return found


class ShapeTests(unittest.TestCase):
    def test_good_alabama(self) -> None:
        self.assertEqual(check(["01,001,01001,01001020100"]), [])

    def test_good_puerto_rico(self) -> None:
        self.assertEqual(check(["72,001,72001,72001956700"]), [])

    def test_state_zero_lost(self) -> None:
        self.assertEqual(
            check(["1,001,01001,01001020100"]),
            [(2, "state", "zero-lost", '"1" has 1 digit, not 2; with leading zeros it is "01"')],
        )

    def test_county5_zero_lost(self) -> None:
        self.assertEqual(
            check(["01,001,1001,01001020100"]),
            [(2, "county5", "zero-lost", '"1001" has 4 digits, not 5; with leading zeros it is "01001"')],
        )

    def test_tract_zero_lost(self) -> None:
        self.assertEqual(
            check(["01,001,01001,1001020100"]),
            [(2, "tract11", "zero-lost", '"1001020100" has 10 digits, not 11; with leading zeros it is "01001020100"')],
        )

    def test_float_suffix(self) -> None:
        self.assertEqual(
            check(["48,201,48201.0,48201000100"]),
            [(2, "county5", "float-suffix", '"48201.0" ends in a float suffix; as a code it is "48201"')],
        )

    def test_float_suffix_short(self) -> None:
        self.assertEqual(
            check(["01,001,1001.0,01001020100"]),
            [(2, "county5", "float-suffix", '"1001.0" ends in a float suffix; as a code it is "01001"')],
        )

    def test_float_suffix_long(self) -> None:
        self.assertEqual(
            check(["48,201,482011.0,48201000100"]),
            [(2, "county5", "float-suffix", '"482011.0" ends in a float suffix and has 6 digits, not 5')],
        )

    def test_non_digit(self) -> None:
        self.assertEqual(
            check(["48,201,48-201,48201000100"]),
            [(2, "county5", "non-digit", '"48-201" has characters other than 0 to 9')],
        )

    def test_scientific(self) -> None:
        self.assertEqual(
            check(["48,201,4.8201E+4,48201000100"]),
            [(2, "county5", "non-digit", '"4.8201E+4" has characters other than 0 to 9')],
        )

    def test_width(self) -> None:
        self.assertEqual(
            check(["48,201,048201,48201000100"]),
            [(2, "county5", "width", '"048201" has 6 digits, not 5')],
        )

    def test_empty_row(self) -> None:
        self.assertEqual(
            check([",,,"]),
            [
                (2, "state", "empty", "no value"),
                (2, "county3", "empty", "no value"),
                (2, "county5", "empty", "no value"),
                (2, "tract11", "empty", "no value"),
            ],
        )

    def test_short_row(self) -> None:
        self.assertEqual(
            check(["01,001"]),
            [(2, "county5", "empty", "no value"), (2, "tract11", "empty", "no value")],
        )

    def test_zcta_shape(self) -> None:
        self.assertEqual(
            check(["2101", "02101", "99999"], header="zip", cols=["--col", "zip=zcta5"]),
            [(2, "zip", "zero-lost", '"2101" has 4 digits, not 5; with leading zeros it is "02101"')],
        )

    def test_check_cell_table(self) -> None:
        cases = [
            ("01", "state", None),
            ("", "state", "empty"),
            ("1.0", "state", "float-suffix"),
            ("01.00", "state", "float-suffix"),
            ("1.5", "state", "non-digit"),
            (" 01", "state", "non-digit"),
            ("01 ", "state", "non-digit"),
            ("\u0660\u0661", "state", "non-digit"),
            ("+1", "state", "non-digit"),
            ("-1", "state", "non-digit"),
            (".0", "state", "non-digit"),
            ("1.", "state", "non-digit"),
            ("001", "county3", None),
            ("7", "county3", "zero-lost"),
            ("000100", "tract6", None),
            ("482010001001", "bg12", None),
            ("482010001001000", "block15", None),
            ("48201000100100A", "block15", "non-digit"),
            ("4820100010010", "bg12", "width"),
        ]
        for value, kind, expected in cases:
            got = check_cell(value, kind)
            self.assertEqual(got[0] if got else None, expected, (value, kind))

    def test_long_value_is_cut(self) -> None:
        got = check_cell("x" * 50, "state")
        self.assertEqual(got, ("non-digit", '"' + "x" * 40 + '"... has characters other than 0 to 9'))

    def test_kinds_table(self) -> None:
        self.assertEqual(
            WIDTHS,
            {"state": 2, "county3": 3, "county5": 5, "tract6": 6, "tract11": 11, "bg12": 12, "block15": 15, "zcta5": 5},
        )


class CodeTests(unittest.TestCase):
    def test_unknown_state(self) -> None:
        self.assertEqual(
            check(["99,001,99001,99001020100"]),
            [
                (2, "state", "unknown-state", 'state "99" is not in c2025.txt'),
                (2, "county5", "unknown-county", 'county "99001" is not in c2025.txt'),
            ],
        )

    def test_unknown_county(self) -> None:
        self.assertEqual(
            check(["48,999,48999,48999000100"]),
            [(2, "county5", "unknown-county", 'county "48999" is not in c2025.txt')],
        )

    def test_vintage_drift(self) -> None:
        self.assertEqual(
            check(["09,001,09001,09001010101"], also=True),
            [(2, "county5", "vintage-drift", 'county "09001" (Fairfield County) is not in c2025.txt but is in c2020.txt')],
        )

    def test_unknown_without_also(self) -> None:
        self.assertEqual(
            check(["09,001,09001,09001010101"]),
            [(2, "county5", "unknown-county", 'county "09001" is not in c2025.txt')],
        )

    def test_new_region_ok(self) -> None:
        self.assertEqual(check(["09,110,09110,09110010101"], also=True), [])

    def test_composite_county(self) -> None:
        cols = ["--col", "st=state", "--col", "co=county3", "--col", "tr=tract11"]
        self.assertEqual(
            check(["48,999,48999000100", "48,201,48113000100", "48,9,48201000100"], header="st,co,tr", cols=cols),
            [
                (2, "co", "unknown-county", 'county "48999" is not in c2025.txt'),
                (3, "tr", "parts-mismatch", '"48113000100" starts with "48113", but the county is "48201" (from st + co)'),
                (4, "co", "zero-lost", '"9" has 1 digit, not 3; with leading zeros it is "009"'),
            ],
        )

    def test_tract_only(self) -> None:
        self.assertEqual(
            check(["09001010101", "01001020100"], header="tract", cols=["--col", "tract=tract11"]),
            [(2, "tract", "unknown-county", 'county "09001" is not in c2025.txt')],
        )

    def test_county_from_bg12(self) -> None:
        cols = ["--col", "bl=block15", "--col", "bg=bg12"]
        self.assertEqual(
            check(["482010001001000,482010001001", "099990001001000,099990001001", "099990001001000,1"], header="bl,bg", cols=cols),
            [
                (3, "bg", "unknown-county", 'county "09999" is not in c2025.txt'),
                (4, "bg", "zero-lost", '"1" has 1 digit, not 12; with leading zeros it is "000000000001"'),
            ],
        )


class PartsTests(unittest.TestCase):
    def test_parts_tract_county(self) -> None:
        self.assertEqual(
            check(["48,201,48201,48113000100"]),
            [(2, "tract11", "parts-mismatch", '"48113000100" starts with "48113", but the county is "48201" (from county5)')],
        )

    def test_parts_state_county5(self) -> None:
        self.assertEqual(
            check(["48,201,01001,01001020100"]),
            [
                (2, "county5", "parts-mismatch", '"01001" ends with "001", but county3 is "201"'),
                (2, "county5", "parts-mismatch", '"01001" starts with "01", but the state is "48" (from state)'),
            ],
        )

    def test_parts_skip_bad_cell(self) -> None:
        self.assertEqual(
            check(["01,001,1001,48201000100"]),
            [
                (2, "county5", "zero-lost", '"1001" has 4 digits, not 5; with leading zeros it is "01001"'),
                (2, "tract11", "parts-mismatch", '"48201000100" starts with "48", but the state is "01" (from state)'),
            ],
        )

    def test_tract6_derived(self) -> None:
        cols = ["--col", "s=state", "--col", "c=county3", "--col", "t=tract6", "--col", "b=bg12"]
        self.assertEqual(
            check(["48,201,000100,482010001001", "48,201,000100,482010002001"], header="s,c,t,b", cols=cols),
            [(3, "b", "parts-mismatch", '"482010002001" starts with "48201000200", but the tract is "48201000100" (from s + c + t)')],
        )

    def test_tract6_vs_tract11(self) -> None:
        cols = ["--col", "c=county5", "--col", "t6=tract6", "--col", "t11=tract11"]
        self.assertEqual(
            check(["48201,000100,48201000100", "48201,000100,48201000200"], header="c,t6,t11", cols=cols),
            [(3, "t11", "parts-mismatch", '"48201000200" ends with "000200", but t6 is "000100"')],
        )

    def test_block_chain(self) -> None:
        cols = ["--col", "c=county5", "--col", "bg=bg12", "--col", "bl=block15"]
        self.assertEqual(
            check(
                ["48201,482010001001,482010001001000", "48201,482010001001,482010001002000", "48201,4820100010010,482020001001000"],
                header="c,bg,bl",
                cols=cols,
            ),
            [
                (3, "bl", "parts-mismatch", '"482010001002000" starts with "482010001002", but the block group is "482010001001" (from bg)'),
                (4, "bg", "width", '"4820100010010" has 13 digits, not 12'),
                (4, "bl", "parts-mismatch", '"482020001001000" starts with "48202", but the county is "48201" (from c)'),
            ],
        )


class ListTests(unittest.TestCase):
    def test_list_reference_layout(self) -> None:
        parsed = parse_list("c2020.txt", reference_text())
        self.assertEqual(parsed.layout, "reference")
        self.assertEqual(len(parsed.counties), 12)
        self.assertEqual(parsed.counties["09001"].name, "Fairfield County")
        self.assertEqual(sorted(parsed.states), ["01", "09", "48", "60", "72"])

    def test_list_gazetteer_layout(self) -> None:
        parsed = parse_list("c2025.txt", gazetteer_text())
        self.assertEqual(parsed.layout, "gazetteer")
        self.assertEqual(len(parsed.counties), 12)
        self.assertEqual(parsed.counties["09110"].name, "Capitol Planning Region")
        self.assertEqual(parsed.states["72"], "PR")

    def test_list_crlf_bom_blank(self) -> None:
        files = {"l.txt": ("\ufeff" + gazetteer_text().replace("\n", "\r\n") + "\r\n").encode(), "d.csv": b"c\n01001\n"}
        self.assertEqual(run(["--counties", "l.txt", "--col", "c=county5", "d.csv"], files)[0], 0)

    def test_list_errors(self) -> None:
        cases = [
            ("", "empty county list"),
            ("GEOID|NAME\n01001|x\n", "unknown county list header"),
            (GAZ_HEADER + "\n", "no county rows"),
            (GAZ_HEADER + "\nAL|01001|x\n", "line 2: 3 fields, header has 11"),
            (GAZ_HEADER + "\nAL|1001|x|x|x|0|0|0|0|0|0\n", "line 2: bad GEOID"),
            (REF_HEADER + "\nAL|1|001|x|x|H1|A\n", "line 2: bad STATEFP or COUNTYFP"),
            (REF_HEADER + "\nAL|01|001|x|x|H1|A\nAL|01|001|x|x|H1|A\n", "line 3: county 01001 repeated"),
            (REF_HEADER + "\nAL|01|001|x|A\x0cB|H1|A\n", "line 2: control character"),
            (REF_HEADER + "\nAL|01|001|x|A\x1bB|H1|A\n", "line 2: control character"),
        ]
        for text, message in cases:
            with self.assertRaises(ListError) as caught:
                parse_list("l.txt", text)
            self.assertTrue(str(caught.exception).startswith(message), (text, str(caught.exception)))

    def test_drift_text(self) -> None:
        code, out, err = run(["--drift-report", "--counties", "c2020.txt", "--also", "c2025.txt"], lists())
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out,
            "only in c2020.txt (9 counties):\n"
            "  CT 09: 09001 09003 09005 09007 09009 09011 09013 09015\n"
            "  AS 60: 60010\n"
            "only in c2025.txt (9 counties):\n"
            "  CT 09: 09110 09120 09130 09140 09150 09160 09170 09180 09190\n",
        )

    def test_drift_json(self) -> None:
        code, out, err = run(["--drift-report", "--json", "--counties", "c2025.txt", "--also", "c2025.txt"], lists())
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            json.loads(out),
            {"first": "c2025.txt", "second": "c2025.txt", "only_in_first": [], "only_in_second": []},
        )
        code, out, _ = run(["--drift-report", "--json", "--counties", "c2020.txt", "--also", "c2025.txt"], lists())
        payload = json.loads(out)
        self.assertEqual(payload["only_in_first"][-1], {"code": "60010", "name": "Eastern District", "usps": "AS"})
        self.assertEqual(len(payload["only_in_second"]), 9)


class CliTests(unittest.TestCase):
    def test_text_output(self) -> None:
        files = lists()
        files["d.csv"] = b"state,county5\n01,01001\n48,48201.0\n"
        code, out, err = run(["--counties", "c2025.txt", "--col", "state=state", "--col", "county5=county5", "d.csv"], files)
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(
            out,
            'd.csv:3 county5 float-suffix error: "48201.0" ends in a float suffix; as a code it is "48201"\n'
            "d.csv: 2 row(s), 1 finding(s)\n"
            "not checked: " + NOT_CHECKED + "\n",
        )

    def test_text_output_clean(self) -> None:
        files = lists()
        files["d.csv"] = b"county5\n01001\n"
        code, out, _ = run(["--counties", "c2025.txt", "--col", "county5=county5", "d.csv"], files)
        self.assertEqual(code, 0)
        self.assertEqual(out, "d.csv: 1 row(s), 0 finding(s)\nnot checked: " + NOT_CHECKED + "\n")

    def test_json_output(self) -> None:
        files = lists()
        files["d.csv"] = b"county5\n1001\n"
        code, out, _ = run(["--json", "--counties", "c2025.txt", "--col", "county5=county5", "d.csv"], files)
        self.assertEqual(code, 1)
        self.assertEqual(
            json.loads(out),
            {
                "file": "d.csv",
                "rows": 1,
                "findings": [
                    {
                        "row": 2,
                        "column": "county5",
                        "check": "zero-lost",
                        "severity": "error",
                        "message": '"1001" has 4 digits, not 5; with leading zeros it is "01001"',
                    }
                ],
                "not_checked": NOT_CHECKED,
            },
        )
        self.assertTrue(out.startswith('{\n  "file": "d.csv",\n'))

    def test_row_numbers_and_blank_lines(self) -> None:
        files = lists()
        files["d.csv"] = b'county5,note\n\n01001,"two\nlines"\n1001,x\r\n'
        code, out, _ = run(["--json", "--counties", "c2025.txt", "--col", "county5=county5", "d.csv"], files)
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["rows"], 2)
        self.assertEqual([f["row"] for f in payload["findings"]], [5])

    def test_bom_header(self) -> None:
        files = lists()
        files["d.csv"] = "\ufeffcounty5\n01001\n".encode()
        self.assertEqual(run(["--counties", "c2025.txt", "--col", "county5=county5", "d.csv"], files)[0], 0)

    def test_exit_codes(self) -> None:
        files = lists()
        files["ok.csv"] = b"c\n01001\n"
        files["bad.csv"] = b"c\n1001\n"
        argv = ["--counties", "c2025.txt", "--col", "c=county5"]
        self.assertEqual(run(argv + ["ok.csv"], files)[0], 0)
        self.assertEqual(run(argv + ["bad.csv"], files)[0], 1)
        self.assertEqual(run(argv + ["missing.csv"], files)[0], 2)

    def test_cannot_read(self) -> None:
        files = lists()
        for argv, name in (
            (["--counties", "nope.txt", "--col", "c=county5", "d.csv"], "nope.txt"),
            (["--counties", "c2025.txt", "--also", "nope.txt", "--col", "c=county5", "d.csv"], "nope.txt"),
            (["--counties", "c2025.txt", "--col", "c=county5", "d.csv"], "d.csv"),
        ):
            code, out, err = run(argv, files)
            self.assertEqual((code, out, err), (2, "", name + ": input error: cannot read file\n"))

    def test_too_large(self) -> None:
        files = lists()
        files["d.csv"] = b"c\n" + b"0" * (LIMIT - 1)
        code, out, err = run(["--counties", "c2025.txt", "--col", "c=county5", "d.csv"], files)
        self.assertEqual((code, out, err), (2, "", "d.csv: input error: larger than 67108864 bytes\n"))

    def test_not_utf8(self) -> None:
        files = lists()
        files["d.csv"] = b"c\n\xff01001\n"
        code, out, err = run(["--counties", "c2025.txt", "--col", "c=county5", "d.csv"], files)
        self.assertEqual((code, out, err), (2, "", "d.csv: input error: not UTF-8 text\n"))

    def test_list_input_error(self) -> None:
        files = lists()
        files["bad.txt"] = b"GEOID|NAME\n"
        files["d.csv"] = b"c\n01001\n"
        code, out, err = run(["--counties", "bad.txt", "--col", "c=county5", "d.csv"], files)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("bad.txt: input error: unknown county list header"))

    def test_data_errors(self) -> None:
        cases = [
            (b"", "no header row"),
            (b"\nc\n01001\n", "no header row"),
            (b"x\n01001\n", 'no column "c" in the header'),
            (b"c,c\n01001,01001\n", 'column "c" appears 2 times in the header'),
            (b'c\n"01001"x\n', "CSV error near line 2"),
            (b"c\n01\x00001\n", "NUL character on line 2"),
        ]
        for data, message in cases:
            files = lists()
            files["d.csv"] = data
            code, out, err = run(["--counties", "c2025.txt", "--col", "c=county5", "d.csv"], files)
            self.assertEqual((code, out, err), (2, "", "d.csv: input error: " + message + "\n"), data)

    def test_check_csv_direct(self) -> None:
        counties = parse_list("c2025.txt", gazetteer_text())
        result = check_csv("c\n01001\n72001\n", {"county5": "c"}, counties, None)
        self.assertEqual((result.rows, result.findings), (2, []))
        with self.assertRaises(DataError):
            check_csv("", {"county5": "c"}, counties, None)

    def test_usage_errors(self) -> None:
        cases = [
            [],
            ["--col", "c=county5", "d.csv"],
            ["--counties"],
            ["--counties", "c2025.txt", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c=county5"],
            ["--counties", "c2025.txt", "--col", "c=county5", "a.csv", "b.csv"],
            ["--counties", "c2025.txt", "--counties", "c2020.txt", "--col", "c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--also", "a", "--also", "b", "--col", "c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c", "d.csv"],
            ["--counties", "c2025.txt", "--col", "=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c=county", "d.csv"],
            ["--counties", "c2025.txt", "--col", "a=county5", "--col", "b=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "a=county5", "--col", "a=state", "d.csv"],
            ["--counties", "c2025.txt", "--json", "--json", "--col", "c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c=county5", "-x", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c=county5", "--", "d.csv"],
            ["--drift-report", "--counties", "c2025.txt"],
            ["--drift-report", "--counties", "c2025.txt", "--also", "c2020.txt", "d.csv"],
            ["--drift-report", "--counties", "c2025.txt", "--also", "c2020.txt", "--col", "c=county5"],
            ["--drift-report", "--drift-report", "--counties", "c2025.txt", "--also", "c2020.txt"],
            ["--counties", "--json", "--col", "c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "-c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c\nx=county5", "d.csv"],
            ["--counties", "c\n2025.txt", "--col", "c=county5", "d.csv"],
            ["--counties", "c2025.txt", "--col", "c=county5", "d\x7f.csv"],
            ["--counties", "c2025.txt", "--col", "c=county5", "d\udcff.csv"],
        ]
        for argv in cases:
            code, out, err = run(argv, lists())
            self.assertEqual((code, out), (2, ""), argv)
            self.assertTrue(err.startswith("usage: python3 -B -m geoid_check"), argv)
            self.assertIn("\nerror: ", err, argv)

    def test_read_file(self) -> None:
        here = os.path.dirname(os.path.abspath(__file__))
        self.assertTrue(read_file(os.path.join(here, "..", "README.md")).startswith(b"# geoid-check\n"))
        with self.assertRaises(OSError):
            read_file(os.path.join(here, "no-such-file.csv"))

    def test_col_name_with_equals(self) -> None:
        files = lists()
        files["d.csv"] = b"a=b\n01001\n"
        self.assertEqual(run(["--counties", "c2025.txt", "--col", "a=b=county5", "d.csv"], files)[0], 0)


EXPECTED_TESTS = {
    "ShapeTests": [
        "test_good_alabama", "test_good_puerto_rico", "test_state_zero_lost", "test_county5_zero_lost",
        "test_tract_zero_lost", "test_float_suffix", "test_float_suffix_short", "test_float_suffix_long",
        "test_non_digit", "test_scientific", "test_width", "test_empty_row", "test_short_row",
        "test_zcta_shape", "test_check_cell_table", "test_long_value_is_cut", "test_kinds_table",
    ],
    "CodeTests": [
        "test_unknown_state", "test_unknown_county", "test_vintage_drift", "test_unknown_without_also",
        "test_new_region_ok", "test_composite_county", "test_tract_only", "test_county_from_bg12",
    ],
    "PartsTests": [
        "test_parts_tract_county", "test_parts_state_county5", "test_parts_skip_bad_cell",
        "test_tract6_derived", "test_tract6_vs_tract11", "test_block_chain",
    ],
    "ListTests": [
        "test_list_reference_layout", "test_list_gazetteer_layout", "test_list_crlf_bom_blank",
        "test_list_errors", "test_drift_text", "test_drift_json",
    ],
    "CliTests": [
        "test_text_output", "test_text_output_clean", "test_json_output", "test_row_numbers_and_blank_lines",
        "test_bom_header", "test_exit_codes", "test_cannot_read", "test_too_large", "test_not_utf8",
        "test_list_input_error", "test_data_errors", "test_check_csv_direct", "test_usage_errors",
        "test_read_file", "test_col_name_with_equals",
    ],
    "CompletenessTests": ["test_case_list_is_complete"],
}


class CompletenessTests(unittest.TestCase):
    def test_case_list_is_complete(self) -> None:
        for cls in (ShapeTests, CodeTests, PartsTests, ListTests, CliTests, CompletenessTests):
            names = sorted(name for name in vars(cls) if name.startswith("test_"))
            self.assertEqual(names, sorted(EXPECTED_TESTS[cls.__name__]), cls.__name__)


if __name__ == "__main__":
    unittest.main()
