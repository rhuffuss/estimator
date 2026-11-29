"""Guards the project layout required by the exercise and the repository hygiene rules."""

import tomllib

import pytest

from app import __version__
from app.config import Settings
from tests.paths import PROJECT_DIR, REPO_ROOT, SAMPLE_TRANSCRIPTS_DIR
from tests.unit.conftest import TEST_ENV

REQUIRED_FILES = [
    "app/__init__.py",
    "app/main.py",
    "app/config.py",
    "app/routers/__init__.py",
    "app/routers/estimations.py",
    "app/services/__init__.py",
    "app/services/llm_service.py",
    "app/schemas/__init__.py",
    "app/schemas/estimation.py",
    "app/context/__init__.py",
    "app/context/examples.py",
    ".env.example",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
]


@pytest.mark.parametrize("relative_path", REQUIRED_FILES)
def test_required_file_exists(relative_path: str) -> None:
    assert (PROJECT_DIR / relative_path).is_file(), f"missing {relative_path}"


def test_readme_and_sample_transcriptions_are_in_the_repo() -> None:
    assert (REPO_ROOT / "README.md").is_file()
    transcripts = list(SAMPLE_TRANSCRIPTS_DIR.glob("*.txt"))
    assert transcripts, "at least one sample meeting transcription is required"


def test_env_example_documents_every_variable_without_secrets() -> None:
    entries = dict(
        line.split("=", 1)
        for line in (PROJECT_DIR / ".env.example").read_text().splitlines()
        if line and not line.startswith("#")
    )
    # Exactly the settings the service reads: none undocumented, none obsolete.
    assert set(entries) == set(Settings.model_fields)
    assert entries["OPENAI_API_KEY"] == ""
    assert entries["ANTHROPIC_API_KEY"] == ""
    # Empty model -> provider default, so switching LLM_PROVIDER alone keeps a valid model.
    assert entries["LLM_MODEL"] == ""


def test_dotenv_is_git_ignored() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in ignored


def test_version_is_consistent() -> None:
    pyproject = tomllib.loads((PROJECT_DIR / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == __version__


def test_unit_tests_pin_every_setting() -> None:
    """A new setting must be added to TEST_ENV, or tests would silently use its default."""
    assert set(TEST_ENV) == set(Settings.model_fields)
