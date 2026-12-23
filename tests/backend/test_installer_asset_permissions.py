"""Tests for the frontend Commit-permission step.

The installer is not a controller of a realm's asset canister and holds no
ManagePermissions there (the platform provisioner and the governance multisig
are the controllers). It therefore verifies the grant Casals makes and reports
a precise failure when nobody made it — it never claims to have made it, and it
never turns an authorization refusal into something a retry could fix.
"""

import os
import sys

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src/realm_installer"))

from asset_permissions import (  # noqa: E402
    PINNED_PREFIXES,
    grant_frontend_access_outcome,
    pin_folders_outcome,
    pinned_prefixes,
    grant_permission_candid,
    is_permission_denied,
    list_permitted_candid,
    missing_commit_grant_error,
    principal_in_candid_vec,
)

BACKEND = "pxip5-cyaaa-aaaae-ag3dq-cai"
FRONTEND = "o2glt-nqaaa-aaaae-ag3ea-cai"

# The live rejection from job_20260828152332_870e.
DENIAL = (
    "Rejection code 4, Caller does not have ManagePermissions permission "
    "and is not a controller"
)


def test_list_permitted_candid_asks_for_commit_holders():
    assert list_permitted_candid() == "(record { permission = variant { Commit } })"


def test_grant_permission_candid_names_the_backend():
    arg = grant_permission_candid(BACKEND)
    assert f'principal "{BACKEND}"' in arg
    assert "variant { Commit }" in arg


def test_permitted_list_is_read_from_the_decoded_response():
    decoded = f'(vec {{ principal "aaaaa-aa"; principal "{BACKEND}" }})'
    assert principal_in_candid_vec(decoded, BACKEND) is True
    assert principal_in_candid_vec(decoded, FRONTEND) is False
    assert principal_in_candid_vec("", BACKEND) is False
    assert principal_in_candid_vec(decoded, "") is False


def test_manage_permissions_rejection_is_recognised_as_a_refusal():
    assert is_permission_denied(DENIAL) is True
    assert is_permission_denied("Rejection code 2, Couldn't send message") is False
    assert is_permission_denied("") is False


def test_grant_already_made_by_casals_needs_no_installer_grant():
    status, note, error = grant_frontend_access_outcome(permitted_before=True)
    assert status == "completed"
    assert "platform provisioner" in note
    assert error == ""


def test_successful_installer_grant_completes_the_step():
    status, note, error = grant_frontend_access_outcome(
        permitted_before=False, grant_error="",
    )
    assert (status, error) == ("completed", "")
    assert "installer" in note


def test_refusal_with_the_permission_already_present_completes():
    """Casals granted Commit between the probe and the grant attempt."""
    status, _note, error = grant_frontend_access_outcome(
        permitted_before=False, grant_error=DENIAL, permitted_after=True,
    )
    assert (status, error) == ("completed", "")


def test_refusal_without_the_permission_fails_with_the_real_reason():
    status, _note, error = grant_frontend_access_outcome(
        permitted_before=False,
        grant_error=DENIAL,
        permitted_after=False,
        backend_id=BACKEND,
        frontend_id=FRONTEND,
    )
    assert status == "failed"
    assert BACKEND in error and FRONTEND in error
    assert "ManagePermissions" in error
    assert "Casals must grant" in error
    assert "Retrying this deployment cannot change the outcome" in error


def test_transient_grant_failure_is_reported_as_itself():
    status, _note, error = grant_frontend_access_outcome(
        permitted_before=False,
        grant_error="Rejection code 2, Couldn't send message",
        permitted_after=False,
    )
    assert status == "failed"
    assert error.startswith("grant_permission failed:")
    assert "Casals must grant" not in error


def test_missing_grant_error_carries_the_rejection():
    error = missing_commit_grant_error(BACKEND, FRONTEND, DENIAL)
    assert DENIAL in error


# ---- The realm's own folders on its frontend: /ext/ (extension bundles) and /custom/ (branding images). A website
# deploy replaces every file its bundle does not hold; the frontend keeps what is pinned. Staging's realm made through
# the portal on 20 Dec 2026 had none pinned (list_pinned_directories was vec {}) while serving 24 extensions.


def test_the_folders_pinned_are_the_ones_the_realm_writes():
    assert PINNED_PREFIXES == ("/ext/", "/custom/")


def test_the_pinned_list_is_read_from_the_decoded_reply():
    assert pinned_prefixes('(vec { "/ext/"; "/custom/" })') == ["/ext/", "/custom/"]
    assert pinned_prefixes("(vec {})") == []
    assert pinned_prefixes("") == []


def test_both_folders_listed_is_pinned_whatever_the_realm_answered():
    assert pin_folders_outcome("", ["/ext/", "/custom/"]) == (True, "")
    # Pinned by another route (the realms CLI's mundus pins them too): as safe.
    assert pin_folders_outcome("unknown operation 'frontend_pin'", ["/custom/", "/ext/", "/x/"]) == (True, "")


def test_a_realm_release_without_the_operation_is_named_in_the_warning():
    pinned, warning = pin_folders_outcome("unknown operation 'frontend_pin'", [])
    assert pinned is False
    assert "no frontend_pin operation" in warning and "/ext/" in warning and "/custom/" in warning


def test_a_frontend_that_cannot_pin_is_named_in_the_warning():
    pinned, warning = pin_folders_outcome("the frontend f did not pin /ext/, /custom/: canister has no method", [])
    assert pinned is False and "could not pin" in warning and "canister has no method" in warning


def test_a_folder_missing_from_the_list_is_named():
    pinned, warning = pin_folders_outcome("", ["/custom/"])
    assert pinned is False and warning.startswith("/ext/ not pinned") and "does not list" in warning
