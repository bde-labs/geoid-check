"""Smoke test for the packaged console script."""
import importlib
import inspect
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LIST_TEXT = "\n".join([
    "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG",
    "TX|48201|0500000US48201|01383886|Harris County|0|0|0|0|0|0",
    "",
])
CSV_TEXT = "state,county5\n48,48201\n"


def project_scripts(path):
    found = {}
    in_scripts = False
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            in_scripts = line == "[project.scripts]"
            continue
        if not in_scripts or not line or line.startswith("#"):
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        found[name.strip()] = value
    return found


def load_entry(target):
    module_name, func_name = target.split(":")
    module = importlib.import_module(module_name)
    return getattr(module, func_name)


def invoke(func, argv):
    out = io.StringIO()
    err = io.StringIO()
    saved = sys.argv
    sys.argv = list(argv)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = func()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.argv = saved
    return code, out.getvalue(), err.getvalue()


def load_checked(command, target):
    scripts = project_scripts(ROOT / "pyproject.toml")
    if scripts != {command: target}:
        raise AssertionError(scripts)
    func = load_entry(target)
    required = [
        item for item in inspect.signature(func).parameters.values()
        if item.default is inspect.Parameter.empty
        and item.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    if required:
        raise AssertionError(required)
    return func


class ConsoleScriptTest(unittest.TestCase):
    def test_packaged_command_runs_sample(self):
        func = load_checked("geoid-check", "geoid_check.cli:main_cli")
        with tempfile.TemporaryDirectory() as tmp:
            counties = Path(tmp) / "counties.txt"
            data = Path(tmp) / "places.csv"
            counties.write_text(LIST_TEXT, encoding="utf-8")
            data.write_text(CSV_TEXT, encoding="utf-8")
            code, out, err = invoke(func, [
                "geoid-check",
                "--counties", str(counties),
                "--col", "state=state",
                "--col", "county5=county5",
                str(data),
            ])
        self.assertEqual(err, "")
        self.assertEqual(code, 0)
        self.assertIn("1 row(s), 0 finding(s)", out)
        bad, _out, err = invoke(func, ["geoid-check", "--bogus"])
        self.assertEqual(bad, 2)
        self.assertIn('unknown option "--bogus"', err)


if __name__ == "__main__":
    unittest.main()
