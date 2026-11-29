"""Deterministic arithmetic over the model output."""

from app.context.examples import ESTIMATION_EXAMPLES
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
