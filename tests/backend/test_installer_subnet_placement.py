"""Unit tests for realm_installer.stand_create_args."""

import pytest

from stand_create_args import build_stand_create_args, casals_placement_from_cfg, new_job_id

_EXPLICIT_SUBNET = "bkfrj-6k62g-dycql-7h53p-atvkj-zg4to-gaogh-netha-ptyij-ntsg4-rqe"
_STAND = {"section": "Deployments", "name": "my-realm", "description": "realm My Realm"}


@pytest.mark.parametrize("cfg,placement,sent", [
    ({}, ("", ""), {}),
    ({"subnet_type": " european "}, ("", "european"), {"subnet": "type:european"}),
    ({"subnet": f"  {_EXPLICIT_SUBNET}  "}, (_EXPLICIT_SUBNET, ""), {"subnet": _EXPLICIT_SUBNET}),
    # A named subnet wins over a type.
    ({"subnet": _EXPLICIT_SUBNET, "subnet_type": "european"}, (_EXPLICIT_SUBNET, "european"),
     {"subnet": _EXPLICIT_SUBNET}),
    ({"subnet": "  ", "subnet_type": "\t"}, ("", ""), {}),
])
def test_a_stand_is_created_where_the_manifest_places_it(cfg, placement, sent):
    subnet, subnet_type = casals_placement_from_cfg(cfg)
    assert (subnet, subnet_type) == placement
    args = build_stand_create_args("Deployments", "my-realm", "realm My Realm", subnet=subnet, subnet_type=subnet_type)
    assert args == {**_STAND, **sent}


def test_a_job_id_needs_128_random_bits():
    with pytest.raises(ValueError, match="128 random bits"):
        new_job_id(timestamp="20261031120000", realm_name="Casals", requester="aaaaa-aa", secret=bytes(15))
