"""Deterministic post-processing of the model output.

LLMs are unreliable at arithmetic: live tests showed both default models getting row sums
wrong even when every row cost was right. The model provides the judgement (tasks, roles and
hours); the code does the maths. Row costs and totals are recomputed from the rate card and
written back into the Markdown. If the breakdown table cannot be parsed with confidence, the
text is returned untouched.
"""

import re
from dataclasses import dataclass

from app.context.examples import RATE_CARD_EUR, format_eur

# A breakdown row: | num | task | role | hours | cost |  (cells never span lines).
_ROW = re.compile(
    r"^\|[ \t]*(?P<num>\d+)[ \t]*\|[ \t]*(?P<task>[^|\n]+?)[ \t]*\|[ \t]*(?P<role>[^|\n]+?)[ \t]*"
    r"\|[ \t]*(?P<hours>[^|\n]+?)[ \t]*\|[ \t]*(?P<cost>[^|\n]*?)[ \t]*\|[ \t]*$",
    re.MULTILINE,
)
_TOTAL_HOURS = re.compile(r"(\*\*Total horas:\*\*\s*)[\d.,]+")
_TOTAL_COST = re.compile(r"(\*\*Coste total:\*\*\s*)[\d.,]+")
_THOUSANDS = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_DECIMAL = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass(frozen=True, slots=True)
class ReconciledEstimation:
    markdown: str
    corrected: bool


def _parse_hours(text: str) -> float | None:
    text = text.strip().removesuffix("h").strip()
    if _THOUSANDS.fullmatch(text):
        return float(re.sub(r"[.,]", "", text))
    if _DECIMAL.fullmatch(text):
        return float(text.replace(",", "."))
    return None


def _format_hours(hours: float) -> str:
    return str(int(hours)) if hours.is_integer() else f"{hours:g}".replace(".", ",")


def reconcile_totals(markdown: str) -> ReconciledEstimation:
    """Recompute row costs and totals of the task breakdown; leave anything unparsable as is."""
    rows = list(_ROW.finditer(markdown))
    if not rows:
        return ReconciledEstimation(markdown, corrected=False)

    parsed: list[tuple[re.Match[str], float, int]] = []
    for row in rows:
        hours = _parse_hours(row["hours"])
        rate = RATE_CARD_EUR.get(row["role"])
        if hours is None or rate is None:
            return ReconciledEstimation(markdown, corrected=False)
        parsed.append((row, hours, round(hours * rate)))

    result = markdown
    for row, hours, cost in reversed(parsed):  # right to left keeps match offsets valid
        line = (
            f"| {row['num']} | {row['task']} | {row['role']} | "
            f"{_format_hours(hours)} | {format_eur(cost)} |"
        )
        result = result[: row.start()] + line + result[row.end() :]

    total_hours = _format_hours(sum(hours for _, hours, _ in parsed))
    total_cost = format_eur(sum(cost for _, _, cost in parsed))
    result = _TOTAL_HOURS.sub(lambda m: m.group(1) + total_hours, result, count=1)
    result = _TOTAL_COST.sub(lambda m: m.group(1) + total_cost, result, count=1)
    return ReconciledEstimation(result, corrected=result != markdown)
