"""Settings no deployment of this repo may carry, in its sheets (``casals*.json``), its build settings and the
canisters' own code (``src/**/*.py``: what a canister sends another, such as a realm's trust policy).

- a setting that grants publishing rights by itself (``auto_grant…`` on, as the file registry's
  ``auto_grant_publishers`` was);
- ``browse`` in a canister's ``__basilisk_features__``: it reads the whole database for anyone;
- ``require_marketplace_approval`` off: a realm then installs any code;
- an access code anyone can read: a ``sha256:`` slot whose code is written in the same sheet, a string shaped like the
  codes ``casals code new`` mints, or an ``access_code`` that is not a checksum;
- the cycle monitor's open registration (``registration_enabled`` on).

Values inside a JSON string (a config row's arguments) are read too. An exception needs its reason in the same file,
next to the value: in JSON a key ``"$exception_<key>": "<reason>"`` in the same object, elsewhere a comment
``# exception: <reason>`` on the same line.
"""

import ast
import hashlib
import json
import re
from pathlib import Path

CODE_SHAPE = re.compile(
    r"^[A-Z0-9]{5}(-[A-Z0-9]{5}){3}$"
)  # what `casals code new` prints
TOKEN = re.compile(r"[A-Za-z0-9_.-]+")
COMMENT_EXCEPTION = re.compile(r"#\s*exception:\s*\S")


def _truthy(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _falsy(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("false", "0", "no", "off")
    return value is False or value == 0


def _objects(value, path="$"):
    """Every JSON object in ``value``, with its path, JSON written inside strings included."""
    if isinstance(value, str) and value.strip()[:1] in ("{", "["):
        try:
            value = json.loads(value)
        except ValueError:
            return
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            yield from _objects(item, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from _objects(item, f"{path}[{i}]")


def _strings(value):
    """Every string in ``value``, keys included, JSON written inside strings included."""
    if isinstance(value, str):
        yield value
        if value.strip()[:1] in ("{", "["):
            try:
                yield from _strings(json.loads(value))
            except ValueError:
                pass
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _excepted(obj: dict, key: str) -> bool:
    return bool(str(obj.get(f"$exception_{key}") or "").strip())


def sheet_findings(name: str, sheet) -> list:
    findings = []
    for path, obj in _objects(sheet):
        for key, value in obj.items():
            if key.startswith("$") or _excepted(obj, key):
                continue
            lowered = key.lower()
            where = f"{name} {path}.{key}"
            if "auto_grant" in lowered and _truthy(value):
                findings.append(f"{where}: grants publishing rights by itself")
            if lowered == "require_marketplace_approval" and _falsy(value):
                findings.append(f"{where}: marketplace approval switched off")
            if lowered == "registration_enabled" and _truthy(value):
                findings.append(f"{where}: the monitor's registration is open")
            if (
                "access_code" in lowered
                and isinstance(value, str)
                and value
                and not (value.startswith("sha256:") or value == "$new_access_code")
            ):
                findings.append(f"{where}: an access code in plaintext")
            if isinstance(value, str) and CODE_SHAPE.match(value.strip()):
                findings.append(f"{where}: a string shaped like an access code")
    findings += _readable_slot_codes(name, sheet)
    return findings


def _readable_slot_codes(name, sheet) -> list:
    """The ``sha256:`` slots whose code is written somewhere in the same sheet (a comment, a value)."""
    slots = {}
    for path, obj in _objects(sheet):
        for key, value in obj.items():
            if (
                isinstance(value, str)
                and value.startswith("sha256:")
                and not _excepted(obj, key)
            ):
                slots[value.split(":", 1)[1].lower()] = f"{path}.{key}"
    if not slots:
        return []
    found = []
    for text in _strings(sheet):
        for candidate in {text.strip(), *TOKEN.findall(text)}:
            digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
            if digest in slots:
                found.append(
                    f"{name} {slots[digest]}: its access code is written in the sheet"
                )
    return sorted(set(found))


def features_findings(path: Path, root: Path) -> list:
    """``browse`` among a canister's ``__basilisk_features__``."""
    text = path.read_text()
    findings = []
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) == "__basilisk_features__" for t in node.targets
        ):
            line = text.splitlines()[node.lineno - 1]
            if "browse" in ast.literal_eval(
                node.value
            ) and not COMMENT_EXCEPTION.search(line):
                findings.append(
                    f"{path.relative_to(root)}:{node.lineno}: basilisk's browse is built in"
                )
    return findings


def text_findings(path: Path, root: Path) -> list:
    """Line by line, for workflows and other text settings: the same switches written as YAML or env."""
    rules = (
        (
            re.compile(r"auto_grant\w*\W+(true|1|yes|on)\b", re.I),
            "grants publishing rights by itself",
        ),
        (
            re.compile(r"require_marketplace_approval\W+(false|0|no|off)\b", re.I),
            "marketplace approval switched off",
        ),
        (
            re.compile(r"registration_enabled\W+(true|1|yes|on)\b", re.I),
            "the monitor's registration is open",
        ),
    )
    findings = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if COMMENT_EXCEPTION.search(line):
            continue
        for rule, what in rules:
            if rule.search(line):
                findings.append(f"{path.relative_to(root)}:{number}: {what}")
    return findings


def repo_findings(root: Path) -> list:
    findings = []
    for path in sorted(root.glob("casals*.json")):
        findings += sheet_findings(path.name, json.loads(path.read_text()))
    for path in sorted((root / "src").rglob("*.py")):
        if (
            "node_modules" not in path.parts
            and "__basilisk_features__" in path.read_text()
        ):
            findings += features_findings(path, root)
    for path in [
        *sorted((root / ".github" / "workflows").glob("*.yml")),
        root / "icp.yaml",
    ]:
        findings += text_findings(path, root)
    for path in sorted((root / "src").rglob("*.py")):
        if "node_modules" not in path.parts:
            findings += text_findings(path, root)
    return findings
