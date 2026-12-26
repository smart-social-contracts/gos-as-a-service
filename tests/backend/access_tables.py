"""Reading the access tables (``access_table_*.md``) and the methods they must cover.

A table is a Markdown table: one row per public method (a second case of a method is ``name [case]``), one column per
kind of caller, and a last ``notes`` column. A cell is ``allowed``, ``refused`` or ``open Qn: code allows|refuses|fails``
(``fails``: an error that is not about permission); every ``Qn`` must be listed under the table as ``- **Qn.**``.
"""

import ast
import re
from pathlib import Path

import pytest

OPEN = re.compile(r"^open (Q\d+): code (allows|refuses|fails)$")
# Methods basilisk adds to a canister: they have a row, but main.py does not define them.
BUILT_INS = {"__shell__", "__get_candid_interface_tmp_hack"}


def read_table(path: Path):
    """``(columns, {row: {column: cell}}, questions)``."""
    text = path.read_text()
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    columns = header[1:-1]
    rows = {}
    for line in lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        assert cells[0] not in rows, f"two rows named {cells[0]}"
        rows[cells[0]] = dict(zip(columns, cells[1:-1]))
    questions = set(re.findall(r"^- \*\*(Q\d+)\.\*\*", text, re.M))
    return columns, rows, questions


def method_of(row: str) -> str:
    return row.split(" [", 1)[0]


def expected(cell: str) -> str:
    """What the code answers today: the cell itself, or for an open cell what the code does."""
    if cell in ("allowed", "refused"):
        return cell
    found = OPEN.match(cell)
    assert found, f"unknown cell {cell!r}"
    return {"allows": "allowed", "refuses": "refused", "fails": "failed"}[
        found.group(2)
    ]


def check_cells(columns, rows, questions):
    for row, cells in rows.items():
        assert list(cells) == columns, row
        for cell in cells.values():
            found = OPEN.match(cell)
            assert cell in ("allowed", "refused") or (
                found and found.group(1) in questions
            ), (row, cell)


def did_methods(did: Path) -> set:
    service = re.split(r"^service\b", did.read_text(), maxsplit=1, flags=re.M)[
        1
    ]  # past the service types
    return set(re.findall(r'^\s*"?([A-Za-z_][A-Za-z0-9_]*)"?\s*:\s*\(', service, re.M))


def decorated_methods(main: Path) -> set:
    """The functions main.py exposes with ``@query`` or ``@update``."""
    tree = ast.parse(main.read_text())
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and any(
            getattr(d, "id", None) in ("query", "update") for d in node.decorator_list
        )
    }


def _called_rows(rows) -> list:
    return [row for row in rows if method_of(row) not in BUILT_INS]


def every_cell(columns, rows):
    """Parametrize a test over ``row,column``: every method the tests can call, as every kind of caller."""
    cells = [(row, column) for row in _called_rows(rows) for column in columns]
    return pytest.mark.parametrize("row,column", cells, ids=[f"{r}-{c}" for r, c in cells])


def check_methods(rows, calls, did: Path, main: Path):
    """The table, the .did and main.py name the same methods, and the test has a call for each row."""
    methods, named = did_methods(did), {method_of(row) for row in rows}
    assert methods - named == set(), "methods without a row"
    assert named - methods == set(), "rows without a method"
    assert decorated_methods(main) | (methods & BUILT_INS) == methods, "main.py and the .did name different methods"
    assert set(calls) == set(_called_rows(rows))


def drive(result, answer):
    """The reply of a method; an async one is driven through its calls, each answered by ``answer(call)``."""
    if not hasattr(result, "send"):
        return result
    reply = None
    try:
        while True:
            reply = answer(result.send(reply))
    except StopIteration as stop:
        return stop.value
