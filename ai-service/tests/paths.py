"""Filesystem locations shared by the test suites."""

from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parent
SAMPLE_TRANSCRIPTS_DIR = REPO_ROOT / "examples" / "transcripts"
