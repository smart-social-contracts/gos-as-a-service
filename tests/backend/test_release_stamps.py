"""The release workflow stamps status.py so that status() reports the real versions (release.yml)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _stamped_status() -> str:
    """status.py after the release workflow's sed substitutions that name it, applied in the workflow's order."""
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    text = (ROOT / "src/realm_registry_backend/api/status.py").read_text()
    values = {"${TAG}": "v0.8.0-rc7", "${COMMIT}": "abc1234", "${NOW}": "2026-12-26 00:00:00",
              "${BUILT_AT_ISO}": "2026-12-26T00:00:00Z"}
    step = workflow.split("Stamp version/commit placeholders", 1)[1].split("\n      - name:", 1)[0]
    for script in re.findall(r'sed -i "([^"]+)"', step):
        for old, new in re.findall(r"s/([^/]+)/([^/]*)/g", script):
            for k, v in values.items():
                new = new.replace(k, v)
            text = text.replace(old, new)
    return text


def test_status_reports_the_library_versions_and_the_release():
    text = _stamped_status()
    assert '"ic-basilisk==0.14.2"' in text
    assert '"ic-python-db==0.12.0"' in text
    assert not re.search(r"[A-Z]_PLACEHOLDER", text)  # every stamp replaced
    assert "BASILISK_v0.8.0" not in text and "v0.8.0-rc7" in text
