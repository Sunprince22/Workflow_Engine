"""Simple work on rows of data."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from ..expressions import COMPARE, compare
from ..worker import task


def number(row: dict, column: str) -> Decimal:
    try:
        value = Decimal(str(row[column]).strip())
    except InvalidOperation:
        value = Decimal("nan")
    if not value.is_finite():
        raise ValueError(f"'{row[column]}' in column {column} is not a number")
    return value


@task("data.filter")
def filter_rows(data, ctx):
    """Input: rows, column, is, value. Keeps the rows that match. Compares as numbers when value is a number."""
    column, how, value = data["column"], data["is"], data["value"]
    if how not in COMPARE:
        raise ValueError(f"'is' must be one of {', '.join(COMPARE)}")
    as_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    wanted = Decimal(str(value)) if as_number else value
    rows = [r for r in data["rows"] if compare(number(r, column) if as_number else r[column], how, wanted)]
    return {"rows": rows, "count": len(rows)}


@task("data.totals")
def totals(data, ctx):
    """Input: rows, group_by, add_up. Adds up one column for each group. Uses exact decimals, so money adds up correctly."""
    sums: dict[str, Decimal] = {}
    for row in data["rows"]:
        group = row[data["group_by"]]
        sums[group] = sums.get(group, Decimal(0)) + number(row, data["add_up"])
    return {"totals": {k: str(v) for k, v in sorted(sums.items())}, "total": str(sum(sums.values(), Decimal(0)))}
