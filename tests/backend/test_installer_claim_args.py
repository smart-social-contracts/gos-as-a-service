"""Unit tests for realm_installer.claim_args."""


import pytest

from claim_args import build_claim_slug_args

GOS = {
    "implementation": "realms-gos",
    "version": "0.4.0",
    "ggg_conformance": "1.0",
    "loader_profile": "realms-iframe-v1",
}


@pytest.mark.parametrize("manifest,portal_and_gos", [
    ({"federation": {"slug": "my-realm"}}, '"", ""'),  # a legacy manifest: five arguments
    ({"federation": {"slug": "my-realm", "portal_url": "https://test.gos.earth/r/my-realm"}},
     '"https://test.gos.earth", ""'),
    ({"federation": {"portal_url": "test.gos.earth"}}, '"test.gos.earth", ""'),
    ({"federation": {"portal_url": "https://test.gos.earth/r/my-realm"}, "gos": GOS},
     '"https://test.gos.earth", "", opt "realms-gos", opt "0.4.0", opt "1.0", opt "realms-iframe-v1"'),
    ({"gos": {"implementation": "realms-gos"}}, '"", "", opt "realms-gos", null, null, null'),
    ({"gos": {"implementation": 'say "hello\\world"'}}, '"", "", opt "say \\"hello\\\\world\\"", null, null, null'),
])
def test_a_claim_names_the_slug_its_canisters_the_portal_and_the_gos(manifest, portal_and_gos):
    result = build_claim_slug_args("my-realm", "fe-id", "be-id", manifest)
    assert result == f'("my-realm", "fe-id", "be-id", {portal_and_gos})'
