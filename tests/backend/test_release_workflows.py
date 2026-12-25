"""The release is built with a read-only token, from pinned inputs only.

The job that may write builds nothing and publishes the files the build job made; every action is named by its
commit, every tool by its version, and Casals by a tag whose commit the build checks. As Casals'
tests/unit/test_release_assets.py holds Casals to it.
"""

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def steps_by_name(name: str) -> dict:
    return {
        s["name"]: s
        for job in workflow(name)["jobs"].values()
        for s in job.get("steps", [])
        if "name" in s
    }


def test_the_job_that_may_write_builds_nothing_and_publishes_what_the_build_made():
    """The build runs with a read-only token; the job that drafts the release only takes its files."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        assert doc.get("permissions") == {
            "contents": "read"
        }, f"{path.name}: the default token is not read-only"
        for job_name, job in doc["jobs"].items():
            if (
                "write" in (job.get("permissions") or {}).get("contents", "")
                and "steps" in job
            ):
                assert not any(
                    "run" in s for s in job["steps"]
                ), f"{path.name} {job_name} runs commands with a write token"
                assert all(
                    re.search(r"@[0-9a-f]{40}$", s["uses"]) for s in job["steps"]
                ), job_name
    jobs = workflow("release.yml")["jobs"]
    assert (
        jobs["build"]["permissions"] == {"contents": "read"}
        and jobs["release"]["needs"] == "build"
    )
    made = jobs["build"]["steps"][-1]["with"]["path"].split()
    attached = steps_by_name("release.yml")["Create GitHub Release"]["with"]["files"]
    assert sorted(made) == sorted(attached.split())


def test_every_action_and_tool_in_the_workflows_names_its_version():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text()
        for uses in re.findall(r"uses:\s*(\S+)", text):
            assert uses.startswith("./") or re.search(
                r"@[0-9a-f]{40}$", uses
            ), f"{path.name}: {uses}"
        commands = [
            line.split("#")[0]
            for line in text.splitlines()
            if not line.strip().startswith(("#", "name:", "- name:"))
        ]
        for line in commands:
            for tool, rest in re.findall(
                r"(pip install|npm (?:i|install) -g) ([^&;|]+)", line
            ):
                for arg in rest.replace("\\", " ").split():
                    if tool.startswith("npm"):
                        assert "@" in arg.strip("\"'").lstrip(
                            "@"
                        ), f"{path.name}: npm {arg} names no version"
                    elif arg[0] not in "-$\"'/." and not arg.endswith(
                        (".txt", ".whl")
                    ):  # "." a checkout this workflow pins
                        assert (
                            "==" in arg
                        ), f"{path.name}: pip install {arg} names no version"
    for req in sorted(ROOT.glob("requirements*.txt")):
        for line in req.read_text().split("\n"):
            assert (
                not line or line.startswith("-r ") or "==" in line
            ), f"{req.name}: {line}"


def test_casals_is_cloned_at_a_tag_whose_commit_the_build_checks():
    step = steps_by_name("release.yml")["Build frontend"]
    assert re.fullmatch(r"v\d+\.\d+\.\d+", step["env"]["CASALS_TAG"])
    assert re.fullmatch(r"[0-9a-f]{40}", step["env"]["CASALS_COMMIT"])
    assert '--branch "$CASALS_TAG"' in step["run"]
    assert (
        '[ "$(git -C /tmp/casals rev-parse HEAD)" = "$CASALS_COMMIT" ]' in step["run"]
    )


def test_the_verify_workflow_is_the_orgs_at_a_commit():
    (job,) = workflow("release-verify.yml")["jobs"].values()
    assert re.search(r"/verify-release\.yml@[0-9a-f]{40}$", job["uses"])
