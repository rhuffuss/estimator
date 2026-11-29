"""Deterministic arithmetic over the model output."""

import string

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.context.examples import ESTIMATION_EXAMPLES, RATE_CARD_EUR, Role, format_eur
from app.services.postprocessing import reconcile_totals

WRONG_TOTALS = """\
## Estimación: Web de reservas

### Desglose de tareas

| # | Tarea | Rol | Horas | Coste (EUR) |
|---|---|---|---:|---:|
| 1 | Diseño de pantallas | Diseño UX/UI | 40 | 2.000 |
| 2 | API de reservas | Backend | 32 | 1.760 |
| 3 | Panel de gestión | Frontend | 24 | 1.320 |

### Resumen

- **Total horas:** 120 h
- **Coste total:** 6.300 EUR
- **Equipo recomendado:** 1 backend, 1 frontend y 1 diseñador (parcial)
- **Duración estimada:** 4-5 semanas
"""


def test_wrong_totals_are_recomputed_from_the_rows() -> None:
    result = reconcile_totals(WRONG_TOTALS)

    assert result.corrected
    assert "- **Total horas:** 96 h" in result.markdown
    assert "- **Coste total:** 5.080 EUR" in result.markdown


def test_wrong_row_cost_is_recomputed_from_the_rate_card() -> None:
    text = WRONG_TOTALS.replace("| 32 | 1.760 |", "| 32 | 1.600 |")

    result = reconcile_totals(text)

    assert "| 2 | API de reservas | Backend | 32 | 1.760 |" in result.markdown
    assert "- **Coste total:** 5.080 EUR" in result.markdown


def test_consistent_estimations_are_left_untouched() -> None:
    for example in ESTIMATION_EXAMPLES:
        markdown = example.estimation_markdown()
        result = reconcile_totals(markdown)
        assert not result.corrected
        assert result.markdown == markdown


def test_text_without_a_breakdown_is_left_untouched() -> None:
    refusal = "La transcripción no describe un proyecto de software estimable."
    assert reconcile_totals(refusal).markdown == refusal


def test_unknown_role_aborts_the_correction() -> None:
    text = WRONG_TOTALS.replace("| Frontend |", "| Data Science |")
    result = reconcile_totals(text)
    assert not result.corrected
    assert result.markdown == text


def test_decimal_hours_and_suffixes_are_supported() -> None:
    text = WRONG_TOTALS.replace("| 24 | 1.320 |", "| 2,5 h | 0 |")

    result = reconcile_totals(text)

    assert "| 3 | Panel de gestión | Frontend | 2,5 | 138 |" in result.markdown
    assert "- **Total horas:** 74,5 h" in result.markdown
    assert "- **Coste total:** 3.898 EUR" in result.markdown


def test_hours_with_thousands_separator_are_supported() -> None:
    text = WRONG_TOTALS.replace("| 32 | 1.760 |", "| 1.000 | 0 |")

    result = reconcile_totals(text)

    assert "| 2 | API de reservas | Backend | 1.000 | 55.000 |" in result.markdown
    assert "- **Total horas:** 1.064 h" in result.markdown


def test_a_comma_is_always_the_decimal_mark() -> None:
    """Spanish formatting: "1,125" is one hour and an eighth, never one thousand."""
    text = WRONG_TOTALS.replace("| 24 | 1.320 |", "| 1,125 | 0 |")

    result = reconcile_totals(text)

    assert "| 3 | Panel de gestión | Frontend | 1,125 | 62 |" in result.markdown


@pytest.mark.parametrize("hours", ["unas 30", "9" * 400, "1.000.000"])
def test_untrustworthy_hours_abort_the_correction(hours: str) -> None:
    text = WRONG_TOTALS.replace("| 32 | 1.760 |", f"| {hours} | 1.760 |")
    result = reconcile_totals(text)
    assert not result.corrected
    assert result.markdown == text


# -- Properties (Hypothesis): hold for any breakdown the model could produce ------------------

ROLES = list(RATE_CARD_EUR)
Row = tuple[str, Role, int, int]

task_names = (
    st.text(alphabet=string.ascii_letters + " áéíóúñ/-()", min_size=1, max_size=40)
    .map(str.strip)
    .filter(bool)
)
task_rows = st.lists(
    st.tuples(
        task_names,
        st.sampled_from(ROLES),
        st.integers(min_value=1, max_value=99_999),  # includes values written as "1.200"
        st.integers(min_value=0, max_value=10_000_000),  # whatever cost the model wrote
    ),
    min_size=1,
    max_size=20,
)
stated_totals = st.integers(min_value=0, max_value=100_000_000)


def render(rows: list[Row], stated_hours: int, stated_cost: int) -> str:
    lines = "\n".join(
        f"| {i} | {task} | {role} | {format_eur(hours)} | {format_eur(cost)} |"
        for i, (task, role, hours, cost) in enumerate(rows, start=1)
    )
    return (
        "## Estimación: P\n\n### Desglose de tareas\n\n"
        "| # | Tarea | Rol | Horas | Coste (EUR) |\n|---|---|---|---:|---:|\n"
        f"{lines}\n\n### Resumen\n\n"
        f"- **Total horas:** {format_eur(stated_hours)} h\n"
        f"- **Coste total:** {format_eur(stated_cost)} EUR\n"
    )


@given(rows=task_rows, stated_hours=stated_totals, stated_cost=stated_totals)
def test_totals_always_match_the_rate_card(
    rows: list[Row], stated_hours: int, stated_cost: int
) -> None:
    result = reconcile_totals(render(rows, stated_hours, stated_cost))

    expected_hours = sum(hours for _, _, hours, _ in rows)
    expected_cost = sum(hours * RATE_CARD_EUR[role] for _, role, hours, _ in rows)
    assert f"- **Total horas:** {format_eur(expected_hours)} h" in result.markdown
    assert f"- **Coste total:** {format_eur(expected_cost)} EUR" in result.markdown
    for i, (task, role, hours, _) in enumerate(rows, start=1):
        cost = format_eur(hours * RATE_CARD_EUR[role])
        assert f"| {i} | {task} | {role} | {format_eur(hours)} | {cost} |" in result.markdown


@given(rows=task_rows, stated_hours=stated_totals, stated_cost=stated_totals)
def test_reconciliation_is_idempotent(rows: list[Row], stated_hours: int, stated_cost: int) -> None:
    once = reconcile_totals(render(rows, stated_hours, stated_cost))
    twice = reconcile_totals(once.markdown)
    assert twice.markdown == once.markdown
    assert not twice.corrected


# Rows that look like a breakdown but carry noise the parser must survive: odd numbers,
# unknown roles, huge digit strings, empty cells...
noisy_cell = st.one_of(
    st.from_regex(r"\A[0-9.,]{1,30}\Z"),
    st.sampled_from([*ROLES, "Data Science", "", " ", "h", "9" * 400]),
    st.text(alphabet=string.printable.replace("|", "").replace("\n", ""), max_size=20),
)
noisy_rows = st.lists(
    st.tuples(
        st.integers(min_value=0, max_value=99), noisy_cell, noisy_cell, noisy_cell, noisy_cell
    ),
    max_size=10,
)


@given(rows=noisy_rows, filler=st.text())
def test_noisy_breakdowns_never_crash_and_report_changes_truthfully(
    rows: list[tuple[int, str, str, str, str]], filler: str
) -> None:
    table = "\n".join(f"| {n} | {a} | {b} | {c} | {d} |" for n, a, b, c, d in rows)
    text = f"{filler}\n{table}\n- **Total horas:** 1 h\n- **Coste total:** 1 EUR\n"

    result = reconcile_totals(text)

    assert result.corrected == (result.markdown != text)
    if result.corrected:
        assert reconcile_totals(result.markdown).markdown == result.markdown
