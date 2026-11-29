"""The quality tooling is part of the test suite.

1. The whole project type-checks under the strict Pyrefly policy of pyproject.toml.
2. That policy keeps rejecting untyped code and ignores suppression comments.
3. The quality policy itself (Pyrefly, Ruff, coverage, pytest) is snapshotted: loosening any
   of it shows up as a diff that has to be reviewed and approved on purpose.
"""

import shutil
import subprocess
import sysconfig
from pathlib import Path

import pytest
from inline_snapshot import external_file

from tests.paths import PROJECT_DIR

PYPROJECT = PROJECT_DIR / "pyproject.toml"


def run_pyrefly(*args: str) -> subprocess.CompletedProcess[str]:
    # The pyrefly installed next to the interpreter running the tests (pinned in uv.lock).
    executable = shutil.which("pyrefly", path=sysconfig.get_path("scripts"))
    assert executable is not None, "pyrefly is a dev dependency: run `uv sync`"
    command = [executable, "check", "--output-format", "min-text", "--summary=none", *args]
    # Fixed executable and arguments built by the test itself: no untrusted input.
    return subprocess.run(  # noqa: S603
        command, cwd=PROJECT_DIR, capture_output=True, text=True, check=False
    )


def test_the_whole_project_type_checks_under_the_strict_policy() -> None:
    result = run_pyrefly()
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("source", "error_kind"),
    [
        ("def f(x) -> int:\n    return 1\n", "implicit-any-parameter"),
        ("def f(x: int):\n    return x\n", "unannotated-return"),
        ("from typing import Any\n\ndef f(x: Any) -> int:\n    return 1\n", "explicit-any"),
        ("def f(x: list) -> int:\n    return 1\n", "implicit-any-type-argument"),
        ('value: int = "text"\n', "bad-assignment"),
        ('value: int = "text"  # type: ignore\n', "bad-assignment"),
        ('value: int = "text"  # pyrefly: ignore\n', "bad-assignment"),
        ("from typing import cast\n\ny: int = 1\nx: int = cast(int, y)\n", "redundant-cast"),
        ('import logging\n\nlevel = logging.getLevelName("INFO")\n', "deprecated"),
    ],
    ids=[
        "param-annotation",
        "return-annotation",
        "explicit-any",
        "bare-generic",
        "wrong-type",
        "type-ignore-comment",
        "pyrefly-ignore-comment",
        "redundant-cast",
        "deprecated-call",
    ],
)
def test_the_strict_policy_rejects_untyped_code(
    tmp_path: Path, source: str, error_kind: str
) -> None:
    module = tmp_path / "untyped.py"
    module.write_text(source)

    result = run_pyrefly("--config", str(PYPROJECT), str(module))

    assert result.returncode != 0
    assert f"[{error_kind}]" in result.stdout


def test_the_quality_policy_is_not_loosened() -> None:
    """Approve intended changes with: pytest --inline-snapshot=fix (and review the diff)."""
    pyproject = PYPROJECT.read_text()
    policy = pyproject[pyproject.index("[tool.ruff]") : pyproject.index("[dependency-groups]")]
    assert policy == external_file("snapshots/quality_policy.toml", format=".txt")
