#!/usr/bin/env python3
"""List the registry's slugs whose frontend canister the installer never deployed,
and the canisters that deployment jobs of more than one requester claim.

    REGISTRY_BACKEND=<id> REALM_INSTALLER=<id> python3 scripts/audit_slugs.py --network ic --identity <controller>

Read-only: both canisters are read through `__shell__`, which answers only a
controller, so --identity is required and must be a controller of both
canisters. The code it runs only reads rows and prints them. The portal iframes a slug's
`frontend_canister_id` and delegates the visitor's login to it, so every slug
must point at the realm and frontend a deployment job created (audit C1). Slugs
listed here need a look: a hijack, or an older realm whose job record is gone.
A canister recorded under two requesters means one job was pointed at the
other's realm. A realm upgrading itself files jobs as its own backend; those
are not counted as a second requester.
Exit status 1 when anything is listed.

Environment: REGISTRY_BACKEND, REALM_INSTALLER, canister ids from `casals export`.
"""

import argparse
import json
import os
import subprocess
import sys

# Rows per `__shell__` call; each row is printed with only the fields the audit reads.
PAGE_SIZE = 200
SLUG_FIELDS = ("slug", "realm_id", "frontend_canister_id", "claimed_by")
JOB_FIELDS = ("backend_canister_id", "frontend_canister_id", "caller_principal")

# Runs inside the canister: prints up to `count` rows from id `from_id` on, each as [id, {field: value}].
PAGE_CODE = """import json
from ic_python_db import Database
db = Database.get_instance()
rows = db.load_page({type_name!r}, {from_id}, {count})
print(json.dumps({{"rows": [[i, {{k: d.get(k) for k in {fields!r}}}] for i, d in rows]}}))
"""


def shell(canister: str, code: str, network: str, identity: str) -> dict:
    """Run *code* in the canister's `__shell__`; returns what it printed, decoded as JSON."""
    candid_text = code.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    cmd = ["icp", "canister", "call", canister, "__shell__", f'("{candid_text}")']
    cmd += ["--json", "-n", network, "--identity", identity]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise SystemExit(f"__shell__ on {canister} failed: {result.stderr.strip()[-400:]}")
    reply = json.loads(result.stdout)
    while isinstance(reply, str):
        try:
            reply = json.loads(reply)
        except json.JSONDecodeError:
            raise SystemExit(f"__shell__ on {canister} printed: {reply.strip()[-400:]}")
    return reply


def entities(canister: str, type_name: str, fields: tuple, network: str, identity: str) -> list:
    """Every stored entity of *type_name*, with only *fields*."""
    found = []
    from_id = 1
    while True:
        code = PAGE_CODE.format(type_name=type_name, from_id=from_id, count=PAGE_SIZE, fields=list(fields))
        page = shell(canister, code, network, identity)
        found += [row for _, row in page["rows"]]
        if len(page["rows"]) < PAGE_SIZE:
            return found
        from_id = int(page["rows"][-1][0]) + 1


def unverified_slugs(slugs: list, jobs: list) -> list:
    """The slugs whose realm and frontend no single deployment job recorded together."""
    deployed = {(job.get("backend_canister_id"), job.get("frontend_canister_id")) for job in jobs}
    return [s for s in slugs if (s.get("realm_id"), s.get("frontend_canister_id")) not in deployed]


def shared_canisters(jobs: list) -> dict:
    """``canister id -> requesters`` for every canister recorded by jobs of more than one requester."""
    # A realm upgrading itself calls as its own backend; credit that to whoever deployed it.
    # A canister that only ever requested itself has no deployer and stays its own requester.
    # With several non-self deployers the last job listed wins.
    deployer = {
        job.get("backend_canister_id"): job.get("caller_principal")
        for job in jobs
        if job.get("caller_principal") != job.get("backend_canister_id")
    }
    requesters: dict = {}
    for job in jobs:
        caller = job.get("caller_principal")
        if caller == job.get("backend_canister_id"):
            caller = deployer.get(caller, caller)
        for canister in (job.get("backend_canister_id"), job.get("frontend_canister_id")):
            if canister:
                requesters.setdefault(canister, set()).add(caller)
    return {c: sorted(r) for c, r in requesters.items() if len(r) > 1}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--network", default="ic", help="icp network (default ic)")
    parser.add_argument("--identity", required=True, help="icp identity of a controller of both canisters")
    args = parser.parse_args()
    missing = [name for name in ("REGISTRY_BACKEND", "REALM_INSTALLER") if not os.environ.get(name)]
    if missing:
        sys.exit(f"set {', '.join(missing)} (ids from `casals export`)")

    slugs = entities(os.environ["REGISTRY_BACKEND"], "SlugRecord", SLUG_FIELDS, args.network, args.identity)
    jobs = entities(os.environ["REALM_INSTALLER"], "DeploymentJob", JOB_FIELDS, args.network, args.identity)
    suspicious = unverified_slugs(slugs, jobs)
    shared = shared_canisters(jobs)

    print(f"{len(slugs)} slugs, {len(jobs)} deployment jobs, {len(suspicious)} slugs to check")
    for s in suspicious:
        print(f"  {s['slug']}: frontend {s['frontend_canister_id']} (realm {s['realm_id']}, claimed by {s['claimed_by']})")
    print(f"{len(shared)} canisters recorded by more than one requester")
    for canister, callers in shared.items():
        print(f"  {canister}: {', '.join(callers)}")
    return 1 if suspicious or shared else 0


if __name__ == "__main__":
    sys.exit(main())
