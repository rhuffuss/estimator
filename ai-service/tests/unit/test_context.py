"""The CAG context: reference estimations and the static system prompt."""

import re

from inline_snapshot import external_file

from app.context.examples import ESTIMATION_EXAMPLES, RATE_CARD_EUR, format_eur
from app.services.llm_service import build_system_prompt, build_user_message


def test_there_are_at_least_two_reference_estimations() -> None:
    assert len(ESTIMATION_EXAMPLES) >= 2


def test_every_example_has_a_summary_and_a_priced_breakdown() -> None:
    for example in ESTIMATION_EXAMPLES:
        assert example.meeting_summary.strip()
        assert example.tasks
        for task in example.tasks:
            assert task.hours > 0
            assert task.role in RATE_CARD_EUR, f"unknown role {task.role!r}"


def test_rendered_estimations_are_arithmetically_consistent() -> None:
    row = re.compile(r"^\| \d+ \| .+ \| (?P<hours>\d+) \| (?P<cost>[\d.]+) \|$", re.MULTILINE)
    for example in ESTIMATION_EXAMPLES:
        markdown = example.estimation_markdown()
        rows = list(row.finditer(markdown))
        assert len(rows) == len(example.tasks)
        hours = sum(int(m["hours"]) for m in rows)
        cost = sum(int(m["cost"].replace(".", "")) for m in rows)
        assert f"**Total horas:** {hours} h" in markdown
        assert f"**Coste total:** {format_eur(cost)} EUR" in markdown


def test_format_eur_uses_spanish_thousands_separator() -> None:
    assert format_eur(18440) == "18.440"
    assert format_eur(960) == "960"


def test_system_prompt_injects_every_reference_estimation() -> None:
    prompt = build_system_prompt()
    for example in ESTIMATION_EXAMPLES:
        assert example.meeting_summary in prompt
        assert example.estimation_markdown() in prompt
    assert prompt.count("<reference_estimation ") == len(ESTIMATION_EXAMPLES)


def test_system_prompt_section_order() -> None:
    """Instructions first, reference data in the middle, rules last (closest to the user)."""
    prompt = build_system_prompt()
    positions = [
        prompt.index("consultor senior"),
        prompt.index("### Desglose de tareas"),
        prompt.index("Tarifas por rol"),
        prompt.index("<reference_estimations>\n<reference_estimation "),
        prompt.index("Reglas:"),
    ]
    assert positions == sorted(positions)


def test_user_message_carries_the_transcription_as_delimited_data() -> None:
    message = build_user_message("hola mundo")
    assert "<transcription>\nhola mundo\n</transcription>" in message


def test_user_message_restates_the_task_after_the_transcription() -> None:
    message = build_user_message("hola mundo")
    assert message.rindex("Estima el proyecto") > message.index("</transcription>")


def test_system_prompt_matches_the_reviewed_snapshot() -> None:
    """Any change to the prompt shows up as a diff of snapshots/system_prompt.md to review.

    Regenerate after an intended change with: pytest --inline-snapshot=fix
    """
    assert build_system_prompt() == external_file("snapshots/system_prompt.md", format=".txt")
