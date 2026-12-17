"""The census: a test on main that no longer runs fails CI, however it was switched off."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("census", ROOT / "scripts" / "census.py")
assert spec and spec.loader
census = importlib.util.module_from_spec(spec)
spec.loader.exec_module(census)

BASE = """import pytest
def test_one(): assert True
class TestGroup:
    def test_two(self): assert True
@pytest.mark.parametrize("x", [1, 2])
def test_three(x): assert x
"""


def run(tmp_path: Path, files: dict[str, str]) -> list[str]:
    """Runs a small suite for real and compares it with BASE."""
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=r.xml", "--rootdir=."], cwd=tmp_path, capture_output=True, check=False)
    base = census.tests_in("tests/a/test_x.py", BASE)
    return census.problems(base, set(), (tmp_path / "r.xml").read_text(), set())


def test_an_unchanged_suite_passes(tmp_path: Path) -> None:
    assert run(tmp_path, {"tests/a/test_x.py": BASE}) == []


@pytest.mark.parametrize("files", [
    {"tests/a/test_x.py": BASE.replace("def test_one", "from pytest import mark as m\n@m.skip\ndef test_one")},
    {"tests/a/test_x.py": "from pytest import mark as m\npytestmark = m.skip\n" + BASE},
    {"tests/a/test_x.py": "import pytest\npytest.importorskip('not_a_module')\n" + BASE},
    {"tests/a/test_x.py": BASE.replace("[1, 2]", "[]")},
    {"tests/a/test_x.py": BASE.replace("def test_one(): assert True", "@pytest.mark.xfail\ndef test_one(): assert False")},
    {"tests/a/test_x.py": BASE, "pytest.ini": "[pytest]\naddopts = -k 'not one'\n"},
    {"tests/a/test_x.py": BASE, "conftest.py": "def pytest_collection_modifyitems(items):\n    items[:] = items[1:]\n"},
    {"tests/a/test_x.py": BASE.replace("test_one", "check_one")},
    {"attic/test_x.py": BASE},
], ids=["aliased skip", "module skip", "importorskip", "empty list", "xfail", "pytest.ini", "conftest", "renamed", "moved"])  # fmt: skip
def test_a_test_that_stops_running_is_named(files: dict[str, str], tmp_path: Path) -> None:
    assert run(tmp_path, files)


def test_helpers_that_only_look_like_tests_are_not_counted(tmp_path: Path) -> None:
    base = "import pytest\n@pytest.fixture\ndef test_data(): return 1\nclass TestHelper:\n    def __init__(self, x): pass\n    def test_it(self): pass\n"
    assert census.tests_in("tests/test_h.py", base) == {}
    marked = "@pytest.mark.usefixtures('db')\ndef test_a(): pass\n@pytest.mark.parametrize('fixture', [1])\ndef test_b(fixture): pass\n"
    assert set(census.tests_in("tests/test_m.py", marked)) == {"tests/test_m.py::test_a", "tests/test_m.py::test_b"}
    assert census.tests_in("tests/test_c.py", "class TestO:\n    pytestmark = pytest.mark.oracle\n    def test_o(self): pass\n") == {"tests/test_c.py::TestO::test_o": True}


def test_an_oracle_test_must_exist_and_a_retired_test_need_not() -> None:
    base = census.tests_in("tests/test_o.py", "import pytest\npytestmark = pytest.mark.oracle\ndef test_o(): pass\n")
    empty = "<testsuites><testsuite/></testsuites>"
    assert census.problems(base, {"tests/test_o.py::test_o"}, empty, set()) == []
    assert census.problems(base, set(), empty, set())
    assert census.problems(base, set(), empty, {"tests/test_o.py::test_o"}) == []
