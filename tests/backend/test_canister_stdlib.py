"""The first lines of the registry's main.py give the canister's Python what its standard library lacks.

They change nothing on a full Python, so these tests run them over modules without those parts, as the canister has
them, and compare the result with this Python's own.
"""

import builtins
import hashlib
import math
import sys
from pathlib import Path
from types import ModuleType

import pytest

MAIN = Path(__file__).resolve().parents[2] / "src" / "realm_registry_backend" / "main.py"
END = "# End WASI stdlib compatibility patches"


@pytest.fixture(scope="module")
def canister():
    """The canister's modules by name, after main.py's first lines ran over them."""
    names = ("sys", "builtins", "dataclasses", "traceback", "random", "hashlib", "math")
    modules = {name: ModuleType(name) for name in names}
    modules["sys"].modules = {"dataclasses": modules["dataclasses"]}
    modules["sys"].exc_info = sys.exc_info
    modules["dataclasses"].__file__ = "<frozen dataclasses>"
    first_lines = MAIN.read_text().split(END)[0]
    imports = {**vars(builtins), "__import__": lambda name, *_args: modules[name]}
    exec(compile(first_lines, str(MAIN.resolve()), "exec"), {"__builtins__": imports})
    modules["os"] = modules["sys"].modules["os"]
    return modules


def test_files_are_absent_and_paths_are_plain_text(canister):
    os = canister["os"]
    with pytest.raises(OSError, match="not available"):
        canister["builtins"].open("/etc/passwd")
    assert (os.sep, os.getcwd(), os.listdir(), dict(os.environ)) == ("/", "/", [], {})
    assert os.makedirs("/a", exist_ok=True) is None and os.remove("/a") is None
    path = os.path
    assert not path.exists("/a") and not path.isfile("/a") and not path.isdir("/a")
    assert path.join("a", "b", "c.py") == "a/b/c.py"
    assert (path.dirname("a/b/c.py"), path.basename("a/b/c.py"), path.dirname("c.py")) == ("a/b", "c.py", "")
    assert (path.splitext("a/c.py"), path.splitext(".hidden")) == (("a/c", ".py"), (".hidden", ""))
    for same in (path.abspath, path.expanduser, path.normpath, path.realpath):
        assert same("a/../b") == "a/../b"


@pytest.mark.parametrize("length", [0, 1, 55, 56, 63, 64, 65, 200])
def test_sha256_is_the_standard_one(canister, length):
    data = bytes(i % 251 for i in range(length))
    ours = canister["hashlib"].sha256(data)
    assert ours.digest() == hashlib.sha256(data).digest()
    copy = ours.copy()
    copy.update("and text ñ")
    assert copy.hexdigest() == hashlib.sha256(data + "and text ñ".encode()).hexdigest()
    assert ours.hexdigest() == hashlib.sha256(data).hexdigest()  # the copy left it alone
    assert canister["hashlib"].new("sha256", data).hexdigest() == ours.hexdigest()
    assert canister["hashlib"].new("md5", data) is None


def test_a_dataclass_takes_its_fields_defaults_and_base_fields(canister):
    dataclass = canister["dataclasses"].dataclass

    class Base:
        name: str

    @dataclass
    class Row(Base):
        size: int = 3
        tags: list = list

    row = Row("a", size=4)
    assert (row.name, row.size, row.tags) == ("a", 4, [])
    assert repr(row) == "Row(name='a', size=4, tags=[])"
    assert dataclass(frozen=True)(Row)("b").size == 3
    with pytest.raises(TypeError, match="missing: 'name'"):
        Row()


def test_a_traceback_names_the_error_and_where_it_was_raised(canister, capsys):
    traceback = canister["traceback"]
    assert traceback.format_exc() == ""
    try:
        raise ValueError("no such realm")
    except ValueError:
        text = traceback.format_exc()
        assert traceback.format_exception(None, None, None) == [text]
        traceback.print_exc()
    assert text.startswith("Traceback (most recent call last):\n") and text.endswith("\nValueError: no such realm")
    assert "in test_a_traceback_names_the_error_and_where_it_was_raised" in text
    assert capsys.readouterr().out == text + "\n"


def test_random_numbers_stay_in_range_and_differ(canister):
    random = canister["random"]
    drawn = [random.getrandbits(32) for _ in range(50)]
    assert len(set(drawn)) > 1 and all(0 <= n < 2**32 for n in drawn)
    assert {random.randint(3, 5) for _ in range(200)} == {3, 4, 5}


@pytest.mark.parametrize("x", [-2.5, -2.0, 0.0, 2.0, 2.5])
def test_rounding_is_the_standard_one(canister, x):
    ours = canister["math"]
    assert (ours.ceil(x), ours.floor(x), ours.fabs(x)) == (math.ceil(x), math.floor(x), math.fabs(x))
    assert ours.sqrt(6.25) == 2.5 and (ours.pi, ours.e) == (math.pi, math.e)
    assert ours.inf == math.inf and ours.nan != ours.nan
