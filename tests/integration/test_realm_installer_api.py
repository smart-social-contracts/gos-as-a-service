#!/usr/bin/env python3
"""Integration tests for ``realm_installer`` candid surface.

Exercises core query endpoints on a live replica.  The old on-chain
``deploy_realm`` / ``get_deploy_status`` / ``list_deploys`` API has been
removed; the queue + ``report_canister_ready`` flow is the supported
path for full realm deploys.

If ``realm_installer`` is not deployed (or icp does not answer), the suite
fails with exit code 1: a suite that skips itself would report a pass.
"""

import os
import re
import subprocess
import sys
import traceback

DID = os.path.join(os.path.dirname(__file__), "..", "..", "src", "realm_installer", "realm_installer.did")


def _icp_canister_id(canister: str) -> str:
    """Return the canister id, or the empty string if not deployed."""
    try:
        cp = subprocess.run(
            ["icp", "canister", "status", canister, "--id-only"],
            capture_output=True, text=True, timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    return (cp.stdout or "").strip() if cp.returncode == 0 else ""


def _icp_call(method: str, arg: str, *, query: bool = False, timeout: int = 60):
    """Call realm_installer; the reply is Candid text, its fields named from the .did."""
    cmd = ["icp", "canister", "call", "realm_installer", method, arg, "--candid", DID]
    if query:
        cmd.append("--query")
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return cp.stdout.strip(), cp.returncode, (cp.stderr or "").strip()


def _unwrap(out: str) -> str:
    """Strip the ``("…",)`` candid wrapper around a single text reply."""
    raw = out.strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1].strip()
    if raw.endswith(","):
        raw = raw[:-1].strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    return (
        raw.replace("\\\\", "\\")
        .replace('\\"', '"')
        .replace("\\n", "\n")
        .replace("\\r", "\r")
        .replace("\\t", "\t")
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_candid_surface_has_core_methods():
    """Sanity check: candid exposes queue + health (not removed deploy_realm)."""
    print("  - test_candid_surface_has_core_methods...", end=" ")
    out, code, err = _icp_call("__get_candid_interface_tmp_hack", "()", query=True)
    assert code == 0, f"candid query failed: {err}"
    body = _unwrap(out)
    for needed in ("enqueue_deployment", "report_canister_ready", "destroy_realm_job", "health"):
        assert needed in body, f"missing endpoint in candid: {needed}"
    assert "deploy_realm" not in body, "deploy_realm should be removed from candid"
    print("✓")


def test_health_returns_ok():
    """``health`` returns ok: true."""
    print("  - test_health_returns_ok...", end=" ")
    out, code, err = _icp_call("health", "()", query=True)
    assert code == 0, f"health failed: {err}"
    assert re.search(r"\bok = true\b", out), out
    print("✓")


def test_list_deployment_jobs_returns_structured_payload():
    """``list_deployment_jobs`` returns a Candid ``Ok`` payload with ``jobs``."""
    print("  - test_list_deployment_jobs_returns_structured_payload...", end=" ")
    out, code, err = _icp_call("list_deployment_jobs", "(null, null)", query=True)
    assert code == 0, f"list_deployment_jobs failed: {err}"
    assert re.search(r"variant \{\s*Ok = record \{", out), f"expected variant Ok, got: {out}"
    assert "jobs = vec {" in out, f"jobs field missing/invalid: {out}"
    count = re.search(r"count = (\d+)", out)
    assert count, f"count field missing: {out}"
    print(f"✓ (jobs={count.group(1)})")


def test_http_version_endpoint_serves_build_provenance():
    """GET /version over the IC HTTP interface (gos-as-a-service#39).

    ``http_request`` must ask the gateway to upgrade; ``http_request_update``
    serves the JSON body. Local-replica deploys are unstamped, so only the
    static ``canister`` field is asserted.
    """
    print("  - test_http_version_endpoint_serves_build_provenance...", end=" ")
    req = '(record { method = "GET"; url = "/version"; headers = vec {}; body = blob "" })'

    out, code, err = _icp_call("http_request", req, query=True)
    assert code == 0, f"http_request failed: {err}"
    assert "upgrade = opt true" in out, f"expected upgrade=true, got: {out}"

    out, code, err = _icp_call("http_request_update", req)
    assert code == 0, f"http_request_update failed: {err}"
    assert "status_code = 200" in out, f"expected 200, got: {out}"
    assert "realm_installer" in out, f"expected canister name in body, got: {out}"

    out, code, err = _icp_call(
        "http_request_update",
        '(record { method = "GET"; url = "/nope"; headers = vec {}; body = blob "" })',
    )
    assert code == 0, f"http_request_update 404 check failed: {err}"
    assert "status_code = 404" in out, f"expected 404, got: {out}"
    print("✓")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    print("Testing realm_installer API surface:")

    if not _icp_canister_id("realm_installer"):
        # A suite that skips itself reports a pass. The lookup is also empty when icp
        # times out or cannot find the project, so "not deployed" must fail, not skip.
        print("❌ realm_installer is not deployed, or icp did not answer: nothing was tested")
        sys.exit(1)

    tests = [
        test_candid_surface_has_core_methods,
        test_health_returns_ok,
        test_list_deployment_jobs_returns_structured_payload,
        test_http_version_endpoint_serves_build_provenance,
    ]

    failed = 0
    for t in tests:
        try:
            t()
        except Exception as e:
            print("✗")
            print(f"    Error: {e}")
            print("    Traceback:")
            traceback.print_exc()
            failed += 1

    print()
    if failed == 0:
        print("✅ All tests passed!")
        sys.exit(0)
    else:
        print(f"❌ {failed} test(s) failed")
        sys.exit(1)
