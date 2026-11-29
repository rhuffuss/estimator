"""Deterministic post-processing of the model output.

LLMs are unreliable at arithmetic: live tests showed both default models getting row sums
wrong even when every row cost was right. The model provides the judgement (tasks, roles and
hours); the code does the maths. Row costs and totals are recomputed from the rate card and
written back into the Markdown. If the breakdown table cannot be parsed with confidence, the
text is returned untouched.
"""

import math
import re
from dataclasses import dataclass

from app.context.examples import RATE_CARD_EUR, format_eur, is_role

# A breakdown row: | num | task | role | hours | cost |  (cells never span lines).
_ROW = re.compile(
    r"^\|[ \t]*(?P<num>\d+)[ \t]*\|[ \t]*(?P<task>[^|\n]+?)[ \t]*\|[ \t]*(?P<role>[^|\n]+?)[ \t]*"
    r"\|[ \t]*(?P<hours>[^|\n]+?)[ \t]*\|[ \t]*(?P<cost>[^|\n]*?)[ \t]*\|[ \t]*$",
    re.MULTILINE,
)
_TOTAL_HOURS = re.compile(r"(\*\*Total horas:\*\*\s*)[\d.,]+")
_TOTAL_COST = re.compile(r"(\*\*Coste total:\*\*\s*)[\d.,]+")
# Spanish formatting (as written by format_eur): "." groups thousands, "," is the decimal mark.
_THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+")
_DECIMAL = re.compile(r"\d+(?:[.,]\d+)?")
_MAX_HOURS = 1_000_000


@dataclass(frozen=True, slots=True)
class ReconciledEstimation:
    """Result of the post-processing: the final Markdown and whether it was changed."""

    markdown: str
    corrected: bool


@dataclass(frozen=True, slots=True)
class _Row:
    match: re.Match[str]
    hours: float
    cost: int


def _parse_hours(text: str) -> float | None:
    text = text.strip().removesuffix("h").strip()
    if _THOUSANDS.fullmatch(text):
        value = float(text.replace(".", ""))
    elif _DECIMAL.fullmatch(text):
        value = float(text.replace(",", "."))
    else:
        return None
    # Absurd magnitudes (e.g. hundreds of digits overflow to inf) are not trustworthy input.
    return value if math.isfinite(value) and value < _MAX_HOURS else None


def _format_hours(hours: float) -> str:
    if hours.is_integer():
        return format_eur(int(hours))
    return f"{hours:.10g}".replace(".", ",")  # exact, never rounded: costs use these hours


def _parse_rows(markdown: str) -> list[_Row] | None:
    """Parse every breakdown row, or return None if any of them is not trustworthy."""
    rows: list[_Row] = []
    for match in _ROW.finditer(markdown):
        hours = _parse_hours(match["hours"])
        role = match["role"]
        if hours is None or not is_role(role):
            return None
        rows.append(_Row(match=match, hours=hours, cost=round(hours * RATE_CARD_EUR[role])))
    return rows


def reconcile_totals(markdown: str) -> ReconciledEstimation:
    """Recompute row costs and totals of the task breakdown; leave anything unparsable as is."""
    rows = _parse_rows(markdown)
    if not rows:
        return ReconciledEstimation(markdown=markdown, corrected=False)

    result = markdown
    for row in reversed(rows):  # right to left keeps match offsets valid
        m = row.match
        line = (
            f"| {m['num']} | {m['task']} | {m['role']} | "
            f"{_format_hours(row.hours)} | {format_eur(row.cost)} |"
        )
        result = result[: m.start()] + line + result[m.end() :]

    total_hours = _format_hours(sum(row.hours for row in rows))
    total_cost = format_eur(sum(row.cost for row in rows))
    result = _TOTAL_HOURS.sub(lambda m: m.group(1) + total_hours, result, count=1)
    result = _TOTAL_COST.sub(lambda m: m.group(1) + total_cost, result, count=1)
    return ReconciledEstimation(markdown=result, corrected=result != markdown)
