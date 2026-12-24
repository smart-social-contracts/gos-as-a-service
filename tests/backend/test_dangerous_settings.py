"""No sheet and no build setting of this repo carries a setting from dangerous_settings.py, unless a reason stands
next to it. The checks themselves are shown on small sheets and files made here."""

import hashlib
import json
from pathlib import Path

import dangerous_settings as check

ROOT = Path(__file__).resolve().parents[2]


def test_the_repo_carries_no_dangerous_setting():
    assert check.repo_findings(ROOT) == []


def _findings(sheet):
    return check.sheet_findings("casals.x.json", sheet)


def _config_row(args: dict):
    """A sheet's config row, whose arguments are JSON written in a string, as the conductor sends them."""
    return {
        "sections": [
            {
                "stands": [
                    {
                        "canisters": [
                            {
                                "config": [
                                    {"method": "set_config", "args": json.dumps(args)}
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }


def test_automatic_publishing_rights_are_refused_also_inside_a_config_row():
    assert _findings(_config_row({"auto_grant_publishers": True}))
    assert _findings({"auto_grant_branding": "true"})
    assert _findings(_config_row({"auto_grant_publishers": False})) == []


def test_marketplace_approval_switched_off_is_refused():
    assert _findings({"test_flags": {"require_marketplace_approval": False}})
    assert _findings({"require_marketplace_approval": True}) == []


def test_an_open_monitor_registration_is_refused():
    assert _findings({"monitor": {"registration_enabled": True}})
    assert _findings({"monitor": {"registration_enabled": False}}) == []


def test_an_access_code_anyone_can_read_is_refused():
    code = "plain-words"
    slot = "sha256:" + hashlib.sha256(code.encode()).hexdigest()
    beside = {
        "principals": {"$comment": f"access-code {code} for the admin", "admin": slot}
    }
    assert any("written in the sheet" in f for f in _findings(beside))
    assert _findings({"principals": {"$comment": "unclaimed", "admin": slot}}) == []
    assert _findings({"principals": {"admin": "$new_access_code"}}) == []
    assert _findings({"access_code": "letmein"})
    assert _findings({"note": "K7MQ2-XTR4V-9BCDF-HJ3NP"})


def test_an_exception_needs_its_reason_next_to_the_value():
    assert (
        _findings(
            {
                "require_marketplace_approval": False,
                "$exception_require_marketplace_approval": "a local test realm",
            }
        )
        == []
    )
    assert _findings(
        {
            "require_marketplace_approval": False,
            "$exception_require_marketplace_approval": " ",
        }
    )


def test_browse_in_a_canisters_features_is_refused(tmp_path):
    main = tmp_path / "main.py"
    main.write_text('__basilisk_features__ = ["shell", "browse"]\n')
    assert check.features_findings(main, tmp_path)
    main.write_text(
        '__basilisk_features__ = ["shell", "browse"]  # exception: a local test canister\n'
    )
    assert check.features_findings(main, tmp_path) == []
    main.write_text('__basilisk_features__ = ["shell"]\n')
    assert check.features_findings(main, tmp_path) == []


def test_the_same_switches_in_a_workflow_are_refused(tmp_path):
    workflow = tmp_path / "deploy.yml"
    workflow.write_text(
        "env:\n  REGISTRATION_ENABLED: true\n  AUTO_GRANT_PUBLISHERS: 'false'\n"
    )
    assert check.text_findings(workflow, tmp_path) == [
        "deploy.yml:2: the monitor's registration is open"
    ]


def test_a_canister_that_sends_marketplace_approval_off_is_refused(tmp_path):
    source = tmp_path / "src" / "realm_installer" / "bootstrap.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        'STEP = {"step": "trust_policy", "require_marketplace_approval": False}\n'
    )
    (tmp_path / "icp.yaml").write_text("")
    assert check.repo_findings(tmp_path) == [
        "src/realm_installer/bootstrap.py:1: marketplace approval switched off"
    ]
