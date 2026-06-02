"""State income tax — pluggable config-driven model."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml

from models import FilingStatus

_CONFIG_DIR = Path(__file__).parent / "config"


@lru_cache(maxsize=1)
def _load_state_config() -> dict:
    path = _CONFIG_DIR / "states.yaml"
    with open(path) as f:
        return yaml.safe_load(f)


def _apply_brackets(income: float, brackets: list[list]) -> float:
    if income <= 0:
        return 0.0
    tax = 0.0
    for i, (rate, lower) in enumerate(brackets):
        upper = brackets[i + 1][1] if i + 1 < len(brackets) else float("inf")
        taxable_in_bracket = min(income, upper) - lower
        if taxable_in_bracket <= 0:
            break
        tax += rate * taxable_in_bracket
    return tax


def state_income_tax(
    state: str,
    filing_status: FilingStatus,
    ordinary_income: float,     # wages, pensions, IRA distributions, etc.
    ss_benefits: float,
    pension_income: float,
    retirement_distributions: float,  # Traditional IRA / 401k withdrawals
    capital_gains: float,
    effective_rate_override: Optional[float] = None,
) -> float:
    """
    Compute state income tax.

    If effective_rate_override is provided (and state not found or state == "custom"),
    applies that flat rate to ordinary income.
    """
    if effective_rate_override is not None:
        return effective_rate_override * ordinary_income

    cfg = _load_state_config()
    state_upper = state.upper()
    state_cfg = cfg.get(state_upper)

    if state_cfg is None or state_upper == "NONE":
        return 0.0

    if state_cfg.get("no_income_tax", False):
        return 0.0

    # Build taxable income per state rules
    taxable = ordinary_income

    if not state_cfg.get("taxes_social_security", True):
        taxable -= ss_benefits

    if not state_cfg.get("taxes_pension_income", True):
        taxable -= pension_income

    if not state_cfg.get("taxes_retirement_distributions", True):
        taxable -= retirement_distributions

    # Retirement income exclusion
    exclusion = state_cfg.get("retirement_income_exclusion", 0)
    if exclusion > 0:
        retirement_total = pension_income + retirement_distributions + ss_benefits
        taxable -= min(retirement_total, exclusion)

    # Standard deduction
    deduction = state_cfg.get("standard_deduction", 0)
    if filing_status == FilingStatus.MARRIED_JOINT:
        deduction *= 2
    taxable = max(0.0, taxable - deduction)

    # Apply brackets or flat rate
    if "flat_rate" in state_cfg:
        return float(state_cfg["flat_rate"]) * taxable
    elif "brackets" in state_cfg:
        return _apply_brackets(taxable, state_cfg["brackets"])
    return 0.0
