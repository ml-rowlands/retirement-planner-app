"""Withdrawal and spending strategies."""
from __future__ import annotations

from typing import Optional

import numpy as np


def fixed_real_spending(
    base_spending: float,
    cumulative_inflation: float,
    phase_multiplier: float = 1.0,
) -> float:
    """Constant inflation-adjusted spending."""
    return base_spending * cumulative_inflation * phase_multiplier


def guardrails_spending(
    base_spending: float,
    cumulative_inflation: float,
    current_portfolio: float,
    initial_portfolio: float,
    last_spending: float,
    withdrawal_rate: float = 0.04,
    upper_guard: float = 1.20,
    lower_guard: float = 0.80,
    raise_pct: float = 0.10,
    cut_pct: float = 0.10,
    phase_multiplier: float = 1.0,
) -> float:
    """
    Guyton-Klinger guardrails: cut spending after bad years, raise after good.
    The "current withdrawal rate" = spending / portfolio triggers adjustments.
    """
    if current_portfolio <= 0:
        return 0.0
    inflation_adjusted = base_spending * cumulative_inflation * phase_multiplier
    current_rate = last_spending / current_portfolio if current_portfolio > 0 else 0
    initial_rate = withdrawal_rate

    if current_rate > initial_rate * upper_guard:
        # Portfolio underperforming — cut spending
        new_spending = last_spending * (1 - cut_pct)
    elif current_rate < initial_rate * lower_guard:
        # Portfolio outperforming — raise spending (but cap at inflation target)
        new_spending = min(last_spending * (1 + raise_pct), inflation_adjusted * 1.10)
    else:
        new_spending = inflation_adjusted
    return max(new_spending, 0.0)


def vpw_spending(
    portfolio_value: float,
    age: int,
    max_age: int = 100,
) -> float:
    """
    Variable Percentage Withdrawal: age-based percentage of current balance.
    Percentage = 1 / (max_age - age + 1), roughly annuity-like.
    """
    if portfolio_value <= 0:
        return 0.0
    years_remaining = max(1, max_age - age + 1)
    rate = 1.0 / years_remaining
    return portfolio_value * rate


def spending_phase_multiplier(
    age: int,
    phases: Optional[dict],
) -> float:
    """
    Return the spending multiplier for the given age based on go-go/slow-go/no-go phases.
    phases format: {"go_go": {"end_age": 75, "multiplier": 1.0},
                    "slow_go": {"end_age": 85, "multiplier": 0.8},
                    "no_go": {"multiplier": 0.6}}
    """
    if not phases:
        return 1.0
    go_go = phases.get("go_go", {})
    slow_go = phases.get("slow_go", {})
    no_go = phases.get("no_go", {})

    go_go_end = go_go.get("end_age", 75)
    slow_go_end = slow_go.get("end_age", 85)

    if age <= go_go_end:
        return go_go.get("multiplier", 1.0)
    elif age <= slow_go_end:
        return slow_go.get("multiplier", 0.8)
    else:
        return no_go.get("multiplier", 0.6)


def roth_conversion_amount(
    ordinary_income: float,
    traditional_balance: float,
    filing_status_key: str,
    ceiling_bracket: float,
    year: int = 2026,
) -> float:
    """
    Compute Roth conversion to fill up to ceiling_bracket.
    Returns amount to convert (limited by traditional balance).
    """
    from tax.federal import _load_year_config, _filing_key
    from models import FilingStatus

    if traditional_balance <= 0 or ceiling_bracket is None:
        return 0.0

    cfg = _load_year_config(year)
    fs = FilingStatus(filing_status_key)
    key = _filing_key(fs)
    brackets = cfg["brackets"][key]

    # Find the top of the ceiling bracket
    bracket_top = None
    for i, (rate, lower) in enumerate(brackets):
        if rate == ceiling_bracket:
            if i + 1 < len(brackets):
                bracket_top = brackets[i + 1][1]
            else:
                bracket_top = float("inf")
            break

    if bracket_top is None:
        return 0.0

    # Room left in the bracket = bracket_top - current_ordinary_income
    room = max(0.0, bracket_top - ordinary_income)
    return min(room, traditional_balance)
