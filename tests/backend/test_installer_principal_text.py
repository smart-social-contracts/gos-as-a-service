"""A principal the installer writes into Candid text is in its canonical text form, or refused: when the founder is
checked before the build, and where the text is written (enter_setup's creator, grant_permission's grantee).

The registry sets the founder to the caller, which is always canonical; these hold for a manifest a controller sends.
"""

import json
import os
import sys

import pytest

_SRC = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "src", "realm_installer")
)
sys.path.insert(0, _SRC)

from asset_permissions import grant_permission_candid  # noqa: E402
from bootstrap import (  # noqa: E402
    build_enter_setup_candid,
    founder_error,
    problem_before_build,
)

USER = "2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe"
CANISTER = "pxip5-cyaaa-aaaae-ag3dq-cai"
NOT_CANONICAL = [
    USER.upper(),  # parses, but reads back in lower case
    USER.replace("-", ""),  # parses, but reads back with dashes
    "2vxsx-fad",  # a checksum that does not match
    f'{CANISTER}"; permission = variant {{ ManagePermissions }}; x = principal "aaaaa-aa',
    f" {CANISTER}x",
    "not a principal",
]


def test_only_a_principals_canonical_text_reads_back_the_same():
    from principal_text import is_canonical_principal

    for principal in (USER, CANISTER, "aaaaa-aa", "2vxsx-fae"):
        assert is_canonical_principal(principal), principal
    for text in NOT_CANONICAL + ["", None, 7]:
        assert not is_canonical_principal(text), text


def test_the_check_needs_no_principal_type_base32_or_binascii(monkeypatch):
    """The canister's Principal reads back any text unchanged, and its Python has no base32 decoding and no complete
    binascii: the check holds with all three like that."""
    import base64
    import binascii
    import importlib

    import basilisk
    import principal_text

    class EchoingPrincipal:
        def __init__(self, text):
            self.text = text

        @classmethod
        def from_str(cls, text):
            return cls(text)

        def to_str(self):
            return self.text

    def missing(*args, **kwargs):
        raise AttributeError("not in the canister's Python")

    monkeypatch.setattr(basilisk, "Principal", EchoingPrincipal)
    monkeypatch.setattr(base64, "b32decode", missing)
    monkeypatch.setattr(base64, "b32encode", missing)
    monkeypatch.setattr(binascii, "crc32", missing)
    module = importlib.reload(principal_text)
    try:
        for principal in (USER, CANISTER, "aaaaa-aa", "2vxsx-fae"):
            assert module.is_canonical_principal(principal), principal
        for text in NOT_CANONICAL + [
            "founder-principal-0",
            USER + "-",
            "-" + USER,
            USER.replace("-", "--", 1),
        ]:
            assert not module.is_canonical_principal(text), text
    finally:
        monkeypatch.undo()
        importlib.reload(principal_text)


def test_the_checksum_is_the_ieee_crc32():
    import binascii

    from principal_text import _crc32

    for data in (b"", b"a", b"123456789", bytes(range(256))):
        assert _crc32(data) == binascii.crc32(data) & 0xFFFFFFFF
    assert _crc32(b"123456789") == 0xCBF43926


@pytest.mark.parametrize("text", NOT_CANONICAL)
def test_a_principal_not_in_its_text_form_is_never_written_into_candid(text):
    with pytest.raises(ValueError):
        build_enter_setup_candid(text, CANISTER, "staging")
    with pytest.raises(ValueError):
        grant_permission_candid(text)
    assert "not a principal in its text form" in founder_error(text)


def test_a_founder_not_in_its_text_form_is_refused_before_the_build():
    manifest = {"realm": {"name": "Quiet Cove"}, "founder": USER.upper()}

    problem = problem_before_build(manifest, json.dumps(manifest))

    assert (
        problem == "the founder is not a principal in its text form: nothing was built"
    )
    manifest["founder"] = USER
    assert problem_before_build(manifest, json.dumps(manifest)) == ""
