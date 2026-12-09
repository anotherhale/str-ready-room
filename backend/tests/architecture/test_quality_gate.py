"""Guards for the backend type-check gate.

#142 added the test tree to ``[tool.mypy] files`` so a test double that drifts
from its port fails the gate. A path argument on the mypy command line silently
overrides ``files``, which is how the gate regressed before #174: CI ran
``mypy app`` and never checked ``tests``. These static checks fail where the
configuration is wrong, not months later when a stale double slips through.
"""
from __future__ import annotations

import os
import pathlib
import shlex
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
BARE_MYPY = {"mypy", "python -m mypy", "python3 -m mypy"}


def _mypy_config() -> dict[str, object]:
    with (BACKEND / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["mypy"]


def _shell_lines(run: str) -> list[str]:
    """Command lines in a ``run:`` block, with comments dropped and continuations joined."""
    logical: list[str] = []
    pending = ""
    for raw in run.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            continue
        if line.endswith("\\"):
            pending += line[:-1].rstrip() + " "
            continue
        logical.append((pending + line).strip())
        pending = ""
    if pending:
        logical.append(pending.strip())
    return [line for line in logical if line]


def _run_commands(workflow_text: str) -> list[str]:
    """Every shell command line the workflow's steps would execute."""
    document: Any = yaml.safe_load(workflow_text)
    commands: list[str] = []
    for job in document.get("jobs", {}).values():
        for step in job.get("steps", []):
            run = step.get("run")
            if isinstance(run, str):
                commands.extend(_shell_lines(run))
    return commands


def _is_mypy_invocation(command: str) -> bool:
    """True when the command executes mypy, not merely mentions it."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return "mypy" in command.split()
    if not tokens:
        return False
    executable = pathlib.PurePosixPath(tokens[0]).name
    if executable == "mypy":
        return True
    if executable.startswith("python"):
        return any(token == "-m" and tokens[index + 1] == "mypy" for index, token in enumerate(tokens[:-1]))
    return False


def _mypy_commands(workflow_text: str) -> list[str]:
    return [command for command in _run_commands(workflow_text) if _is_mypy_invocation(command)]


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


_LITERAL_BLOCK_SCALAR = """\
jobs:
  backend:
    steps:
      - name: Type check
        run: |
          mypy
"""

_COMMENTED_BLOCK_SCALAR = """\
jobs:
  backend:
    steps:
      - name: Type check
        run: |
          # check the whole tree: never `mypy app`
          mypy
"""

_CONTINUED_COMMAND = """\
jobs:
  backend:
    steps:
      - name: Type check
        run: |
          python -m \\
            mypy
"""


def test_guard_reads_a_literal_block_scalar() -> None:
    _assert_bare_mypy(_mypy_commands(_LITERAL_BLOCK_SCALAR))


def test_guard_ignores_a_comment_that_mentions_mypy() -> None:
    # A `#` line in a block scalar is not a command (#188).
    _assert_bare_mypy(_mypy_commands(_COMMENTED_BLOCK_SCALAR))


def test_guard_joins_a_line_continuation() -> None:
    assert _run_commands(_CONTINUED_COMMAND) == ["python -m mypy"]
    _assert_bare_mypy(_mypy_commands(_CONTINUED_COMMAND))


def test_guard_ignores_a_mention_that_is_not_an_invocation() -> None:
    assert _mypy_commands(_workflow_with_run("grep -r mypy .")) == []


def _mypy_command() -> list[str]:
    executable = shutil.which("mypy")
    if executable:
        return [executable]
    return [sys.executable, "-m", "mypy"]


def _probe_dir(pid: int | None = None) -> pathlib.Path:
    """A probe directory owned by ``pid`` (default: this process)."""
    owner = os.getpid() if pid is None else pid
    return BACKEND / "tests" / f"_gate_probe_{owner}_{uuid4().hex}"


def _pid_is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _probe_owner(path: pathlib.Path) -> int | None:
    """Owner pid encoded in a probe name, or ``None`` for a legacy probe."""
    parts = path.name.split("_")
    if len(parts) < 5:
        return None
    try:
        return int(parts[3])
    except ValueError:
        return None


def _sweep_stale_probes() -> None:
    """Remove probe directories a killed run could leave behind (#180).

    A SIGKILL bypasses the probe's ``finally`` cleanup; a leftover type-erroring
    ``probe.py`` would then fail every later bare ``mypy`` until removed by hand.
    Only probes whose owning process is gone are removed, so a concurrent pytest
    process keeps its in-flight probe.
    """
    for path in (BACKEND / "tests").glob("_gate_probe_*"):
        owner = _probe_owner(path)
        if owner is not None and _pid_is_alive(owner):
            continue
        shutil.rmtree(path, ignore_errors=True)


def _dead_pid() -> int:
    for candidate in range(100_000, 100_100):
        try:
            os.kill(candidate, 0)
        except ProcessLookupError:
            return candidate
        except PermissionError:
            continue
    raise AssertionError("could not find an unused pid")


def test_stale_gate_probe_is_swept() -> None:
    stale = _probe_dir(_dead_pid())
    stale.mkdir()
    try:
        (stale / "probe.py").write_text("def stale() -> int:\n    return 'x'\n")
        _sweep_stale_probes()
        assert not stale.exists()
    finally:
        shutil.rmtree(stale, ignore_errors=True)


def test_live_gate_probe_is_not_swept() -> None:
    live = _probe_dir()
    live.mkdir()
    try:
        (live / "probe.py").write_text("def stale() -> int:\n    return 'x'\n")
        _sweep_stale_probes()
        assert live.exists()
    finally:
        shutil.rmtree(live, ignore_errors=True)


def test_gate_bites_on_a_mistyped_test_double() -> None:
    """The scripted injection probe from #174: a mistyped double must fail CI."""
    _sweep_stale_probes()
    probe_dir = _probe_dir()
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
