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
from uuid import uuid4

BACKEND = pathlib.Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
MYPY_STEP = "Run mypy"


def _mypy_config() -> dict[str, object]:
    with (BACKEND / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["mypy"]


def _mypy_run_commands() -> list[str]:
    workflow = REPO_ROOT / ".github" / "workflows" / "backend-ci.yml"
    lines = workflow.read_text().splitlines()
    commands: list[str] = []
    for index, line in enumerate(lines):
        if line.strip() != f"- name: {MYPY_STEP}":
            continue
        for follow in lines[index + 1 :]:
            stripped = follow.strip()
            if stripped.startswith("- name:"):
                break
            if stripped.startswith("run:"):
                commands.append(stripped.removeprefix("run:").strip())
                break
    return commands


def test_mypy_config_includes_the_test_tree() -> None:
    files = _mypy_config()["files"]
    assert isinstance(files, list)
    assert "app" in files
    assert "tests" in files


def test_mypy_config_checks_untyped_bodies() -> None:
    # Untyped fixtures and helpers are where stale doubles hide.
    assert _mypy_config().get("check_untyped_defs") is True


def test_ci_invokes_mypy_without_a_path_argument() -> None:
    commands = _mypy_run_commands()
    assert commands == ["mypy"], (
        "The mypy step must run bare `mypy`: a path argument overrides "
        f"[tool.mypy] files and skips the test tree (found {commands!r})"
    )


def _mypy_command() -> list[str]:
    executable = shutil.which("mypy")
    if executable:
        return [executable]
    return [sys.executable, "-m", "mypy"]


def test_gate_bites_on_a_mistyped_test_double() -> None:
    """The scripted injection probe from #174: a mistyped double must fail CI."""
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
