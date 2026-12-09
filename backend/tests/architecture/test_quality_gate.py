"""Guards for the backend type-check gate.

#142 added the test tree to ``[tool.mypy] files`` so a test double that drifts
from its port fails the gate. A path argument on the mypy command line silently
overrides ``files``, which is how the gate regressed before #174: CI ran
``mypy app`` and never checked ``tests``. These static checks fail where the
configuration is wrong, not months later when a stale double slips through.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tomllib
from typing import Any
from uuid import uuid4

import yaml

BACKEND = pathlib.Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "backend-ci.yml"

# Invocation forms that still run bare ``mypy`` over ``[tool.mypy] files``.
BARE_MYPY = {"mypy", "python -m mypy"}


def _mypy_config() -> dict[str, object]:
    with (BACKEND / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["mypy"]


def _run_commands(workflow_text: str) -> list[str]:
    """Every shell command line the workflow's steps would execute."""
    document: Any = yaml.safe_load(workflow_text)
    commands: list[str] = []
    for job in document.get("jobs", {}).values():
        for step in job.get("steps", []):
            run = step.get("run")
            if isinstance(run, str):
                commands.extend(line.strip() for line in run.splitlines() if line.strip())
    return commands


def _mypy_commands(workflow_text: str) -> list[str]:
    return [command for command in _run_commands(workflow_text) if "mypy" in command]


def _assert_bare_mypy(commands: list[str]) -> None:
    assert commands, "the workflow must invoke mypy"
    for command in commands:
        assert command in BARE_MYPY, (
            "The mypy step must run bare `mypy` (or `python -m mypy`): a path "
            "argument overrides [tool.mypy] files and skips the test tree "
            f"(found {command!r})"
        )


def test_mypy_config_includes_the_test_tree() -> None:
    files = _mypy_config()["files"]
    assert isinstance(files, list)
    assert "app" in files
    assert "tests" in files


def test_mypy_config_checks_untyped_bodies() -> None:
    # Untyped fixtures and helpers are where stale doubles hide.
    assert _mypy_config().get("check_untyped_defs") is True


def _workflow_with_run(run: str) -> str:
    """A minimal workflow whose single step runs ``run``."""
    return yaml.safe_dump(
        {
            "jobs": {
                "backend": {
                    "steps": [
                        {"name": "Check out repository", "uses": "actions/checkout@v4"},
                        {"name": "Type check", "run": run},
                    ]
                }
            }
        }
    )


def test_ci_invokes_mypy_without_a_path_argument() -> None:
    _assert_bare_mypy(_mypy_commands(WORKFLOW.read_text()))


def test_guard_tolerates_equivalent_bare_mypy_forms() -> None:
    # Renamed step, `python -m mypy`, and a YAML block scalar must all pass.
    for run in ("mypy", "python -m mypy", "mypy\n"):
        _assert_bare_mypy(_mypy_commands(_workflow_with_run(run)))


def test_guard_rejects_a_path_argument() -> None:
    for run in ("mypy app", "python -m mypy app", "mypy app tests"):
        commands = _mypy_commands(_workflow_with_run(run))
        assert commands, run
        try:
            _assert_bare_mypy(commands)
        except AssertionError:
            continue
        raise AssertionError(f"guard accepted a path argument: {run!r}")


def _mypy_command() -> list[str]:
    executable = shutil.which("mypy")
    if executable:
        return [executable]
    return [sys.executable, "-m", "mypy"]


def _sweep_stale_probes() -> None:
    """Remove probe directories a killed run could leave behind (#180).

    A SIGKILL bypasses the probe's ``finally`` cleanup; a leftover type-erroring
    ``probe.py`` would then fail every later bare ``mypy`` until removed by hand.
    """
    for path in (BACKEND / "tests").glob("_gate_probe_*"):
        shutil.rmtree(path, ignore_errors=True)


def test_stale_gate_probe_is_swept() -> None:
    stale = BACKEND / "tests" / f"_gate_probe_{uuid4().hex}"
    stale.mkdir()
    (stale / "probe.py").write_text("def stale() -> int:\n    return 'x'\n")
    _sweep_stale_probes()
    assert not stale.exists()


def test_gate_bites_on_a_mistyped_test_double() -> None:
    """The scripted injection probe from #174: a mistyped double must fail CI."""
    _sweep_stale_probes()
    probe_dir = BACKEND / "tests" / f"_gate_probe_{uuid4().hex}"
    probe_dir.mkdir()
    try:
        (probe_dir / "probe.py").write_text(
            "def stale_double_probe() -> int:\n    return 'not an int'\n"
        )
        result = subprocess.run(
            _mypy_command(),
            cwd=BACKEND,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    finally:
        shutil.rmtree(probe_dir, ignore_errors=True)

    output = result.stdout + result.stderr
    assert result.returncode != 0, (
        "bare `mypy` accepted a mistyped test double, so the gate is inert:\n"
        + output
    )
    assert "_gate_probe_" in output
