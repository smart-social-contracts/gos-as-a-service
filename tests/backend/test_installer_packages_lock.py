"""A deployment with a list of packages installs exactly what the list names, by checksum.

The registry names the list (``packages_lock``: the GOS version and the SHA-256 it published with it). The installer
reads ``release/<version>/packages.lock.json`` from the file registry, uses it only when its bytes have that SHA-256,
and installs every package at the version the list names, naming the list's digest as ``checksum``. It never asks the
file registry for a latest version. A package, or a codex's dependency, that the list does not name fails its step
with a message naming it, and the realm is never asked to install it. The realm must check the checksum and run the
list's GOS version.

Runs of the installer's real main.py on a simulated IC (``installer_sim``), and of the list reader alone.
"""

import hashlib
import json

import pytest

from installer_sim import FILE_REGISTRY_ID, simulate
from realm_installer import packages_lock

GOS = "0.8.3"
DIGEST = {
    name: "sha256:" + hashlib.sha256(name.encode()).hexdigest()
    for name in ("codex-a", "ext-a", "ext-dep", "ext-b")
}


def lock_bytes(packages=None, **fields):
    packages = (
        packages
        if packages is not None
        else [
            {
                "id": "codex-a",
                "kind": "codex",
                "version": "1.0.0",
                "digest": DIGEST["codex-a"],
            },
            {
                "id": "ext-a",
                "kind": "extension",
                "version": "2.0.0",
                "digest": DIGEST["ext-a"],
            },
            {
                "id": "ext-dep",
                "kind": "extension",
                "version": "0.3.0",
                "digest": DIGEST["ext-dep"],
            },
        ]
    )
    return json.dumps(
        {
            "format": packages_lock.FORMAT,
            "gos_version": GOS,
            "packages": packages,
            **fields,
        }
    ).encode()


def ref_for(data, version=GOS):
    return {"gos_version": version, "sha256": hashlib.sha256(data).hexdigest()}


ORDER = {
    "codex": {"package": "codex-a", "version": "1.0.0"},
    "extensions": [{"id": "ext-a"}],
}


def run(
    installer,
    *,
    data=None,
    published=None,
    order=ORDER,
    deps=(),
    realm_refuses=None,
    prepare=None,
    kick_passes=True,
    run_s=900,
    **world,
):
    """One deployment of ``order`` whose registry names the list ``published`` (by default, the one the file
    registry holds); ``data`` is what the file registry holds at the list's place."""
    data = lock_bytes() if data is None else data
    published = ref_for(data) if published is None else published

    def before(sim):
        sim.files[packages_lock.location(GOS)] = data
        sim.manifests[("codex-a", "1.0.0")] = {
            "id": "codex-a",
            "version": "1.0.0",
            "dependencies": list(deps),
        }
        for key, value in world.items():
            setattr(sim, key, value)
        if prepare:
            prepare(sim)

    return simulate(
        installer,
        realms=1,
        realm_fields=order,
        realm_refuses=realm_refuses,
        manifest_fields={packages_lock.MANIFEST_KEY: published},
        before=before,
        kick_passes=kick_passes,
        run_s=run_s,
    )


def installs(sim, since=0):
    return [
        (call.args[0], json.loads(call.args[1]))
        for call in sim.calls[since:]
        if call.method == "run"
        and call.args[0] in ("extension_install", "codex_install")
    ]


def package_steps(installer, job):
    task = installer.DeployTask["name", job.ext_deploy_task_id]
    return {s.label: s for s in task.steps if s.kind in ("extension", "codex")}


def asked_for_latest(sim):
    return [
        c
        for c in sim.calls
        if c.target == FILE_REGISTRY_ID and c.method == "latest_version"
    ]


# -- the list reader ----------------------------------------------------------------------------------------------------


def test_the_list_is_read_when_its_bytes_have_the_published_sha256():
    data = lock_bytes()
    packages = packages_lock.read(data, ref_for(data))
    assert packages["ext-a"] == {
        "kind": "extension",
        "version": "2.0.0",
        "digest": DIGEST["ext-a"],
    }


def test_a_list_whose_bytes_do_not_have_the_published_sha256_is_refused():
    data = lock_bytes()
    with pytest.raises(
        packages_lock.ListError, match="not the .* published for GOS 0.8.3"
    ):
        packages_lock.read(data, ref_for(data + b" "))


def test_keys_the_format_does_not_define_are_ignored():
    data = lock_bytes(
        packages=[
            {
                "id": "ext-a",
                "kind": "extension",
                "version": "2.0.0",
                "digest": DIGEST["ext-a"],
                "source": "anything",
            }
        ],
        built_by="a tool",
    )
    assert set(packages_lock.read(data, ref_for(data))) == {"ext-a"}


@pytest.mark.parametrize(
    "data, message",
    [
        (lock_bytes(format="realms-gos/packages-lock 2"), "format"),
        (lock_bytes(gos_version="0.8.2"), "the list of GOS '0.8.2'"),
        (
            lock_bytes(
                packages=[
                    {
                        "id": "ext-a",
                        "kind": "extension",
                        "version": "2.0.0",
                        "digest": DIGEST["ext-a"],
                    }
                ]
                * 2
            ),
            "twice",
        ),
        (
            lock_bytes(
                packages=[
                    {
                        "id": "ext-a",
                        "kind": "theme",
                        "version": "2.0.0",
                        "digest": DIGEST["ext-a"],
                    }
                ]
            ),
            "kind",
        ),
        (
            lock_bytes(
                packages=[
                    {
                        "id": "ext-a",
                        "kind": "extension",
                        "version": "2.0.0",
                        "digest": "sha256:00",
                    }
                ]
            ),
            "digest",
        ),
        (
            lock_bytes(
                packages=[
                    {"id": "ext-a", "kind": "extension", "digest": DIGEST["ext-a"]}
                ]
            ),
            "version",
        ),
        (b"[1, 2]", "not a JSON object"),
        (b"\xff", "not JSON"),
    ],
)
def test_a_list_this_installer_cannot_read_is_refused(data, message):
    with pytest.raises(packages_lock.ListError, match=message):
        packages_lock.read(data, ref_for(data))


@pytest.mark.parametrize(
    "status, problem",
    [
        ({"version": "v0.8.3", "installs_by_checksum": True}, ""),
        ({"version": "0.8.3", "installs_by_checksum": True}, ""),
        ({"version": "v0.8.3"}, "does not check a package's checksum"),
        (
            {"version": "v0.8.2", "installs_by_checksum": True},
            "runs Realms GOS v0.8.2, not the 0.8.3",
        ),
    ],
)
def test_the_realm_must_check_checksums_and_run_the_lists_version(status, problem):
    found = packages_lock.realm_problem(status, GOS)
    assert (problem in found) if problem else found == ""


# -- deployments --------------------------------------------------------------------------------------------------------


def test_every_package_installs_at_the_lists_version_naming_its_digest(installer):
    sim = run(installer, deps=["ext-dep"])

    assert installs(sim) == [
        (
            "extension_install",
            {"extension": "ext-a", "version": "2.0.0", "checksum": DIGEST["ext-a"]},
        ),
        (
            "extension_install",
            {"extension": "ext-dep", "version": "0.3.0", "checksum": DIGEST["ext-dep"]},
        ),
        (
            "codex_install",
            {"codex": "codex-a", "version": "1.0.0", "checksum": DIGEST["codex-a"]},
        ),
    ]
    assert asked_for_latest(sim) == []
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"


def test_the_list_is_read_in_chunks(installer):
    sim = run(installer, chunk_bytes=64)

    reads = [c for c in sim.calls if c.method == "get_file_chunk_icc"]
    assert len(reads) > 3
    assert [name for name, _ in installs(sim)] == ["extension_install", "codex_install"]


def test_a_list_whose_bytes_do_not_match_the_published_sha256_is_refused_when_requested(
    installer,
):
    published = ref_for(lock_bytes())
    sim = run(
        installer,
        data=lock_bytes(
            packages=[
                {
                    "id": "codex-a",
                    "kind": "codex",
                    "version": "0.9.0",
                    "digest": DIGEST["codex-a"],
                },
                {
                    "id": "ext-a",
                    "kind": "extension",
                    "version": "2.0.0",
                    "digest": DIGEST["ext-a"],
                },
            ]
        ),
        published=published,
    )

    refusal = refused_when_requested(installer, sim, published["sha256"])
    assert "nothing was installed" in refusal


def test_a_list_the_file_registry_does_not_hold_is_refused_when_requested(installer):
    sim = run(installer, prepare=lambda sim: sim.files.clear())

    refused_when_requested(
        installer,
        sim,
        "the file registry did not send release/0.8.3/packages.lock.json",
    )


def installer_sim_reset(installer):
    import installer_sim

    installer_sim.empty_databases(installer)


def stand_creates(sim):
    return [c for c in sim.calls if c.method == "stand_create"]


def refused_when_requested(installer, sim, message):
    """The request was refused with ``message``: no job was stored, no canister created, no credit held."""
    assert [m for m in sim.refused if message in m], sim.refused
    assert list(installer.DeploymentJob.instances()) == []
    assert stand_creates(sim) == []
    assert installs(sim) == []
    assert sim.settlements == {}
    return sim.refused[0]


def test_a_package_not_in_the_list_is_refused_when_requested(installer):
    order = {
        **ORDER,
        "extensions": [{"id": "ext-a"}, {"id": "ext-b", "version": "1.0.0"}],
    }
    sim = run(installer, order=order)

    refusal = refused_when_requested(
        installer, sim, "ext-b is not in the list of packages of GOS 0.8.3"
    )
    assert refusal.startswith(
        "founding installs failed (1 failed): ext-b: ext-b is not in the list"
    )


def test_a_dependency_not_in_the_list_is_refused_when_requested(installer):
    sim = run(installer, deps=["ext-dep", "ext-b"])

    refused_when_requested(
        installer, sim, "ext-b: ext-b is not in the list of packages of GOS 0.8.3"
    )
    assert asked_for_latest(sim) == []


def test_a_codex_not_in_the_list_is_refused_and_its_dependencies_are_not_looked_up(
    installer,
):
    order = {"codex": {"package": "codex-z", "version": "1.0.0"}, "extensions": []}
    sim = run(installer, order=order)

    refused_when_requested(
        installer, sim, "codex-z: codex-z is not in the list of packages of GOS 0.8.3"
    )
    assert not [c for c in sim.calls if c.method == "get_extension_manifest"]


def test_an_order_for_another_version_than_the_list_names_is_refused(installer):
    order = {**ORDER, "extensions": [{"id": "ext-a", "version": "1.9.0"}]}
    sim = run(installer, order=order)

    refused_when_requested(
        installer,
        sim,
        "ext-a 1.9.0 is not in the list of packages of GOS 0.8.3, which names ext-a 2.0.0",
    )


def test_a_dependency_the_codex_gains_after_the_stand_was_declared_fails_its_step(
    installer,
):
    def gain_a_dependency(sim):
        sim.at(
            20,
            lambda: sim.manifests.__setitem__(
                ("codex-a", "1.0.0"),
                {"id": "codex-a", "version": "1.0.0", "dependencies": ["ext-b"]},
            ),
        )

    sim = run(installer, prepare=gain_a_dependency)

    assert len(sim.stands) == 1
    (job,) = installer.DeploymentJob.instances()
    step = package_steps(installer, job)["ext-b"]
    assert (
        step.status == "failed"
        and "ext-b is not in the list of packages of GOS 0.8.3" in step.error
    )
    assert "ext-b" not in [args.get("extension") for _, args in installs(sim)]
    assert job.status == "failed"
    assert (
        "founding installs failed" in job.error
        and "ext-b: ext-b is not in the list" in job.error
    )


def test_a_digest_the_order_names_itself_is_never_sent(installer):
    order = {
        **ORDER,
        "extensions": [
            {"id": "ext-a", "checksum": "sha256:" + "0" * 64, "not_listed": ""}
        ],
    }
    sim = run(installer, order=order)

    assert (
        "extension_install",
        {"extension": "ext-a", "version": "2.0.0", "checksum": DIGEST["ext-a"]},
    ) in (installs(sim))


def test_a_realm_that_refuses_the_digest_fails_the_step(installer):
    refusal = f"ext/ext-a/2.0.0 is sha256:{'1' * 64}, not the {DIGEST['ext-a']} the call names: nothing was installed"
    sim = run(
        installer,
        realm_refuses=lambda call: refusal
        if call.args[0] == "extension_install"
        else None,
    )

    (job,) = installer.DeploymentJob.instances()
    step = package_steps(installer, job)["ext-a"]
    assert step.status == "failed"
    assert refusal in step.error
    assert installs(sim)[0] == (
        "extension_install",
        {"extension": "ext-a", "version": "2.0.0", "checksum": DIGEST["ext-a"]},
    )


@pytest.mark.parametrize(
    "world, message",
    [
        ({"realm_checks_checksums": False}, "does not check a package's checksum"),
        ({"realm_version": "v0.8.2"}, "runs Realms GOS v0.8.2, not the 0.8.3"),
    ],
)
def test_a_realm_that_cannot_take_the_lists_packages_installs_none(
    installer, world, message
):
    sim = run(installer, **world)

    assert installs(sim) == []
    (job,) = installer.DeploymentJob.instances()
    for step in package_steps(installer, job).values():
        assert step.status == "failed" and message in step.error


def test_a_step_retried_after_a_failure_half_way_names_the_same_version_and_digest(
    installer,
):
    failures = {"codex_install": 1}

    def refuse_once(call):
        if call.method == "run" and failures.get(call.args[0]):
            failures[call.args[0]] -= 1
            return "Rejection code 2: the realm's subnet is busy"  # retried by the step runner
        return None

    sim = run(installer, realm_refuses=refuse_once)

    codex_calls = [args for name, args in installs(sim) if name == "codex_install"]
    assert (
        codex_calls
        == [{"codex": "codex-a", "version": "1.0.0", "checksum": DIGEST["codex-a"]}] * 2
    )
    assert asked_for_latest(sim) == []
    (job,) = installer.DeploymentJob.instances()
    assert job.status == "completed"


def test_a_job_retried_after_a_failed_package_step_installs_it_by_the_same_digest(
    installer,
):
    refusing = {"on": True}

    def refuse(call):
        if refusing["on"] and call.method == "run" and call.args[0] == "codex_install":
            return "the file registry did not answer"
        return None

    sim = run(installer, realm_refuses=refuse)
    (job,) = installer.DeploymentJob.instances()
    assert package_steps(installer, job)["codex-a"].status == "failed"

    refusing["on"] = False
    sim.caller_id = job.caller_principal
    before = len(sim.calls)
    sim.run(installer.retry_deployment(job.name))
    sim.run_until(sim.t + 600)

    assert (
        "codex_install",
        {"codex": "codex-a", "version": "1.0.0", "checksum": DIGEST["codex-a"]},
    ) in (installs(sim, before))
    assert all(args.get("checksum") for _, args in installs(sim, before))
    assert asked_for_latest(sim) == []
