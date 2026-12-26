"""access_table_installer.md: every public method of the installer, called as every kind of caller, answers as the table
says.

The installer is the real main.py on the simulated IC of installer_sim.py. One run of the simulation leaves two jobs:
realm 0 deployed (its owner is founder 0) and realm 1 failed at its infrastructure step (founder 1). That state is kept
and put back before each cell. The method is called with arguments that work for an allowed caller, and its calls to
Casals, the registry, the realm and the management canister are answered as they would be. "refused" means a
permission error, or the empty list get_canister_logs gives, and nothing stored changed; any other error fails the cell.
"""

import json
import re
from pathlib import Path

import pytest
from ic_python_db import Database

import access_tables as tables
import installer_sim
from api import credits

ROOT = Path(__file__).resolve().parents[2]
TABLE = Path(__file__).with_name("access_table_installer.md")
DID = ROOT / "src" / "realm_installer" / "realm_installer.did"
MAIN = ROOT / "src" / "realm_installer" / "main.py"

FOUNDER_0, FOUNDER_1 = f"{installer_sim.FOUNDER}-0", f"{installer_sim.FOUNDER}-1"
CALLERS = {
    "anonymous": "2vxsx-fae",
    "stranger": "stranger-principal",
    "registry": installer_sim.REGISTRY_ID,
    "casals": installer_sim.CASALS_ID,
    "controller": "controller-principal",
}
# The rows about the failed job; every other row names the deployed one.
ON_THE_FAILED_JOB = {"delete_deployment_job", "retry_deployment"}

COLUMNS, ROWS, QUESTIONS = tables.read_table(TABLE)
PERMISSION = re.compile(
    r"unauthorized|only the job owner|controller only|only controllers", re.I
)


def _principal(column, row):
    owner, other = (
        (FOUNDER_1, FOUNDER_0) if row in ON_THE_FAILED_JOB else (FOUNDER_0, FOUNDER_1)
    )
    return {"owner": owner, "other owner": other}.get(column) or CALLERS[column]


# -- driving the installer ---------------------------------------------------------------------------------------------


def _answer(sim, request):
    """What the installer's calls get back: the simulated world's answer (Casals, the registry, the realm and the
    management canister), and the whole tree when Casals is asked for it."""
    if request.method == "orchestra_get" and "stand" not in json.loads(request.args[0]):
        return {"Ok": json.dumps({"ok": True, "canisters": [], "stands": []})}
    return sim._answer(request)


def _act_as(installer, column, row):
    sim = installer_sim.SimulatedIC(installer)
    sim.caller_id = _principal(column, row)
    sim.is_controller = lambda _principal: column == "controller"
    installer.ic = sim
    return sim


def _outcome(reply):
    if isinstance(reply, list):  # get_canister_logs: the lines, or nothing
        return "allowed" if reply else "refused"
    if isinstance(reply, dict) and "status_code" in reply:
        return (
            "allowed"
            if reply["status_code"] in (200, 204)
            else f"HTTP {reply['status_code']}"
        )
    if isinstance(reply, str):
        reply = json.loads(reply)
    if isinstance(reply, dict):
        failed = reply.get("success") is False or reply.get("ok") is False
        error = (
            reply.get("Err")
            if "Err" in reply
            else (reply.get("error") if failed else None)
        )
        if error:
            text = error.get("message", "") if isinstance(error, dict) else str(error)
            return "refused" if PERMISSION.search(text) else "failed"
    return "allowed"


# -- the state every cell starts from ----------------------------------------------------------------------------------


def _snapshot():
    return dict(Database.get_instance()._db_storage.data), dict(credits._history.data)


def _restore(state):
    data, history = state
    storage = Database.get_instance()._db_storage.data
    storage.clear()
    storage.update(data)
    credits._history.data.clear()
    credits._history.data.update(history)
    Database.get_instance().clear_registry()


@pytest.fixture(scope="module")
def baseline():
    installer = installer_sim.load_installer()
    saved = _snapshot(), installer.ic
    installer_sim.empty_databases(installer)

    def realm_1_fails(call):
        steps = call.method == "run" and call.args[0] == "setup_step"
        if steps and "realm-1-" in call.target and '"infrastructure"' in call.args[1]:
            return "the file registry did not answer"
        return None

    installer_sim.simulate(installer, realms=2, realm_refuses=realm_1_fails)
    jobs = {job.caller_principal: job for job in installer.DeploymentJob.instances()}
    assert (
        jobs[FOUNDER_0].status == "completed" and jobs[FOUNDER_1].status == "failed"
    ), jobs
    names = {"completed": jobs[FOUNDER_0].name, "failed": jobs[FOUNDER_1].name}
    yield installer, names, _snapshot()
    installer_sim.empty_databases(installer)
    _restore(saved[0])
    installer.ic = saved[1]
    installer_sim.real_principals()


@pytest.fixture
def world(baseline):
    installer, names, state = baseline
    _restore(state)
    return installer, names


# -- per row: what must be there first, and the call that works for an allowed caller ---------------------------------


def _pending(installer, names, **manifest):
    """The failed job back at "pending", as a job is before Casals provisions it."""
    job = installer.DeploymentJob["name", names["failed"]]
    job.status = "pending"
    job.manifest_json = json.dumps(
        {**json.loads(job.manifest_json or "{}"), **manifest}
    )
    names["pending"] = job.name


SETUP = {
    "take_pre_upgrade_snapshot": lambda i, n: _pending(i, n, skip_snapshot=True),
    "cancel_deployment": _pending,
    "report_deployment_failure": _pending,
    "provision_via_casals": _pending,
    "report_canister_ready": _pending,
    "report_frontend_verified": _pending,
}

HTTP_VERSION = {"method": "GET", "url": "/version", "headers": [], "body": b""}
NEW_MANIFEST = {
    "network": "local",
    "realm": {"name": "realm 9"},
    "casals": {"section": "Deployments"},
    "registry_canister_id": installer_sim.REGISTRY_ID,
    "file_registry_canister_id": installer_sim.FILE_REGISTRY_ID,
    "requesting_principal": "founder-principal-9",
    "founder": "founder-principal-9",
}
REALM_CANISTERS = {"backend_canister_id": "realm-backend", "frontend_canister_id": "realm-frontend"}
# A dictionary goes in as JSON; "<completed>", "<failed>" and "<pending>" stand for the name of that job.
CALLS = {
    "backfill_job_refs_batch": (),
    "status": (),
    "http_request": (HTTP_VERSION,),
    "http_request_update": (HTTP_VERSION,),
    "health": (),
    "enqueue_deployment": (NEW_MANIFEST,),
    "take_pre_upgrade_snapshot": ({"job_id": "<pending>", "backend_canister_id": "realm-backend"},),
    "get_pending_deployments": (),
    "get_deployment_job_status": ("<completed>",),
    "get_deploy_task_status": ("<completed>",),
    "get_deployment_manifest": ("<completed>",),
    "list_deployment_jobs": (None, None),
    "cancel_deployment": ("<pending>",),
    "finalize_deployment": ("<completed>",),
    "delete_deployment_job": ("<failed>",),
    "list_abandoned_stands": (),
    "destroy_realm_job": ("<completed>",),
    "report_deployment_failure": ({"job_id": "<pending>", "error": "the stand did not build"},),
    "configure": ({"provision_via_casals": True},),
    "get_installer_config": (),
    "set_casals_config": ({"casals_section": "Deployments"},),
    "get_casals_config": (),
    "retry_deployment": ("<failed>",),
    "provision_via_casals": ("<pending>",),
    "report_canister_ready": ({"job_id": "<pending>", **REALM_CANISTERS},),
    "report_frontend_verified": ({"job_id": "<pending>", "assets_hash": "", "frontend_wasm_hash": ""},),
    "get_canister_logs": (None, None, None, None),
}


def _argument(value, names):
    if value is None or value is HTTP_VERSION:
        return value
    text = value if isinstance(value, str) else json.dumps(value)
    for status, name in names.items():
        text = text.replace(f"<{status}>", name)
    return text


@tables.every_cell(COLUMNS, ROWS)
def test_the_method_answers_the_caller_as_the_table_says(world, row, column):
    installer, names = world
    names = dict(names)
    if row in SETUP:
        SETUP[row](installer, names)
    before = _snapshot()

    sim = _act_as(installer, column, row)
    args = [_argument(value, names) for value in CALLS[row]]
    reply = tables.drive(getattr(installer, tables.method_of(row))(*args), lambda call: _answer(sim, call))

    outcome = _outcome(reply)
    assert outcome == tables.expected(ROWS[row][column]), f"{row} as {column}: {reply}"
    if outcome != "allowed":
        assert _snapshot() == before, f"{row} as {column} was refused but changed what is stored"


def test_every_public_method_has_a_row_and_every_row_a_method():
    tables.check_methods(ROWS, CALLS, DID, MAIN)


def test_every_row_has_a_cell_for_every_caller_and_every_open_cell_a_question():
    assert COLUMNS == ["anonymous", "stranger", "owner", "other owner", "registry", "casals", "controller"]
    tables.check_cells(COLUMNS, ROWS, QUESTIONS)
