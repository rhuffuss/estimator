"""Independent oracle for live estimations: parses the Markdown and checks its invariants.

Deliberately separate from app/services/postprocessing.py so a bug there cannot hide itself.
"""

import re

from app.context.examples import RATE_CARD_EUR, is_role

REQUIRED_HEADINGS = (
    "## Estimación:",
    "### Desglose de tareas",
    "### Resumen",
    "### Supuestos y preguntas abiertas",
)
_ROW = re.compile(
    r"^\|\s*\d+\s*\|[^|\n]+\|\s*([^|\n]+?)\s*\|\s*([\d.,]+)\s*\|\s*([\d.,]+)\s*\|\s*$"
)


def _number(text: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", text):
        return float(re.sub(r"[.,]", "", text))
    return float(text.replace(",", "."))


def estimation_problems(markdown: str) -> list[str]:
    """Return every violated invariant of a generated estimation (empty list = valid)."""
    problems = [f"missing heading {h!r}" for h in REQUIRED_HEADINGS if h not in markdown]
    rows = [m.groups() for line in markdown.splitlines() if (m := _ROW.match(line))]
    if not rows:
        return [*problems, "no task rows"]

    total_hours = total_cost = 0.0
    for role, hours_text, cost_text in rows:
        hours, cost = _number(hours_text), _number(cost_text)
        total_hours += hours
        total_cost += cost
        if not is_role(role):
            problems.append(f"unknown role {role!r}")
        elif abs(hours * RATE_CARD_EUR[role] - cost) > 1:
            problems.append(f"{hours} h of {role} should cost {hours * RATE_CARD_EUR[role]}")

    stated_hours = re.search(r"\*\*Total horas:\*\*\s*([\d.,]+)", markdown)
    stated_cost = re.search(r"\*\*Coste total:\*\*\s*([\d.,]+)", markdown)
    if stated_hours is None or abs(_number(stated_hours.group(1)) - total_hours) > 0.5:
        problems.append(f"total hours do not add up to {total_hours}")
    if stated_cost is None or abs(_number(stated_cost.group(1)) - total_cost) > 1:
        problems.append(f"total cost does not add up to {total_cost}")
    return problems


_SPANISH_WORDS = frozenset(
    {"de", "la", "el", "y", "con", "para", "los", "las", "del", "que", "por"}
)
_ENGLISH_WORDS = frozenset({"the", "and", "with", "for", "of", "to", "will", "is", "are", "be"})


def language_problems(markdown: str) -> list[str]:
    """Return a problem unless the body (template headings excluded) is mostly Spanish."""
    body = "\n".join(line for line in markdown.splitlines() if not line.lstrip().startswith("#"))
    words = [match.group() for match in re.finditer(r"[a-záéíóúüñ]+", body.lower())]
    spanish = sum(word in _SPANISH_WORDS for word in words)
    english = sum(word in _ENGLISH_WORDS for word in words)
    return [] if spanish > 3 * english else [f"not Spanish: {spanish=} vs {english=}"]
