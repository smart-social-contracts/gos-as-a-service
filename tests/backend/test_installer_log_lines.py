"""The installer's log lines name canisters, steps and jobs, never the person who asked for the realm.

Runs of the installer's real main.py on a simulated IC (``installer_sim``), with the founder's principal in a form a
real one has, so its first characters cannot appear in a log line by chance.
"""

import json
import os
import sys

from ic_python_logging import clear_logs, get_logs

import installer_sim
from installer_sim import simulate

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from bootstrap import step_args_for_log  # noqa: E402

# The simulation names each founder ``<FOUNDER>-<n>``, which must fit the 64 characters a principal field holds.
FOUNDER = "kpbof-gom7k-b4gsj-sfmka-fvbac"


def _messages():
    return [entry["message"] for entry in get_logs()]


def _naming_the_founder(messages):
    return [m for m in messages if FOUNDER[:8] in m]


def test_a_deployment_logs_its_steps_without_the_founder(installer, monkeypatch):
    monkeypatch.setattr(installer_sim, "FOUNDER", FOUNDER)
    clear_logs()

    sim = simulate(installer, realms=1)

    (job_id,) = sim.history
    assert sim.history[job_id][-1][1] == "completed"
    messages = _messages()
    assert [m for m in messages if "role_assign admin to the founder" in m]
    assert [
        m for m in messages if '"network": "local"' in m
    ]  # the step arguments are still logged
    assert _naming_the_founder(messages) == []


def test_deleting_a_job_does_not_log_its_owner(installer, monkeypatch):
    monkeypatch.setattr(installer_sim, "FOUNDER", FOUNDER)
    sim = simulate(installer, realms=1)
    (job,) = installer.DeploymentJob.instances()
    job.status = "failed"
    sim.caller_id = job.caller_principal
    clear_logs()

    assert "Ok" in installer.delete_deployment_job(job.name)

    messages = _messages()
    assert messages == ["deleted by its owner"]
    assert _naming_the_founder(messages) == []


def test_step_arguments_for_a_log_line_leave_the_founder_out():
    args = {
        "backend_canister_id": "be",
        "founder": FOUNDER,
        "creator_principal": FOUNDER,
        "network": "local",
    }
    assert step_args_for_log(args) == {"backend_canister_id": "be", "network": "local"}
    assert FOUNDER not in json.dumps(step_args_for_log(args))


class _Caller:
    """The ``ic`` the log query sees: one caller, a controller or not."""

    def __init__(self, controller: bool):
        self.controller = controller

    def caller(self):
        return "some-caller"

    def is_controller(self, _principal):
        return self.controller


def test_the_log_query_answers_a_controller(installer, monkeypatch):
    clear_logs()
    installer._log.info("a line for operators")
    monkeypatch.setattr(installer, "ic", _Caller(controller=True))

    entries = installer.get_canister_logs(None, None, None, None)

    assert [entry["message"] for entry in entries] == ["a line for operators"]


def test_the_log_query_gives_anyone_else_an_empty_list(installer, monkeypatch):
    clear_logs()
    installer._log.info("a line for operators")
    monkeypatch.setattr(installer, "ic", _Caller(controller=False))

    assert installer.get_canister_logs(None, None, None, None) == []
