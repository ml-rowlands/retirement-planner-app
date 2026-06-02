"""Federal income tax: ordinary income brackets, LTCG, standard deduction."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

from models import FilingStatus

_CONFIG_DIR = Path(__file__).parent / "config"


@lru_cache(maxsize=8)
def _load_year_config(year: int) -> dict:
    path = _CONFIG_DIR / f"{year}.yaml"
    if not path.exists():
        # Fall back to most recent available year
        available = sorted(_CONFIG_DIR.glob("[0-9][0-9][0-9][0-9].yaml"), reverse=True)
        if not available:
            raise FileNotFoundError("No tax year config found")
        path = available[0]
    with open(path) as f:
        return yaml.safe_load(f)


def _filing_key(filing_status: FilingStatus) -> str:
    return filing_status.value


def standard_deduction_amount(
    filing_status: FilingStatus,
    year: int,
    ages_65_plus: list[int],  # count or list of ages; counts how many are 65+
) -> float:
    """Return total standard deduction including age 65+ additions."""
    cfg = _load_year_config(year)
    key = _filing_key(filing_status)
    base = cfg["standard_deduction"][key]

    # Additional deduction for 65+
    n_65 = sum(1 for a in ages_65_plus if a >= 65)
    add_cfg = cfg["additional_standard_deduction_65"]
    if filing_status == FilingStatus.MARRIED_JOINT:
        base += n_65 * add_cfg["married_joint"]
    else:
        base += n_65 * add_cfg["single"]

    return float(base)


def obbba_senior_deduction(
    filing_status: FilingStatus,
    year: int,
    ages_65_plus: list[int],
    magi: float,
) -> float:
    """OBBBA temporary senior deduction (2025–2028), with phaseout."""
    cfg = _load_year_config(year)
    obbba = cfg.get("obbba_senior_deduction", {})
    if not obbba:
        return 0.0
    valid_years = obbba.get("valid_years", [])
    if year not in valid_years:
        return 0.0

    n_qualifying = sum(1 for a in ages_65_plus if a >= obbba["age_minimum"])
    if n_qualifying == 0:
        return 0.0

    amount = n_qualifying * obbba["amount_per_taxpayer"]

    # Phaseout
    if filing_status == FilingStatus.MARRIED_JOINT:
        threshold = obbba["phaseout_threshold_mfj"]
    else:
        threshold = obbba["phaseout_threshold_single"]

    excess = max(0.0, magi - threshold)
    reduction = obbba["phaseout_rate"] * excess
    return max(0.0, amount - reduction)


def _apply_brackets(income: float, brackets: list[list]) -> float:
    """Compute tax using a list of [rate, income_above] bracket pairs."""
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


def federal_ordinary_tax(
    taxable_ordinary_income: float,
    filing_status: FilingStatus,
    year: int = 2026,
) -> float:
    """Compute federal ordinary income tax using progressive brackets."""
    if taxable_ordinary_income <= 0:
        return 0.0
    cfg = _load_year_config(year)
    key = _filing_key(filing_status)
    brackets = cfg["brackets"][key]
    return _apply_brackets(taxable_ordinary_income, brackets)


def marginal_rate(
    taxable_ordinary_income: float,
    filing_status: FilingStatus,
    year: int = 2026,
) -> float:
    """Return the marginal federal bracket rate for the given income."""
    if taxable_ordinary_income <= 0:
        return 0.0
    cfg = _load_year_config(year)
    key = _filing_key(filing_status)
    brackets = cfg["brackets"][key]
    rate = brackets[0][0]
    for i, (r, lower) in enumerate(brackets):
        if taxable_ordinary_income > lower:
            rate = r
    return rate


def ltcg_tax(
    long_term_gains: float,
    taxable_ordinary_income: float,
    filing_status: FilingStatus,
    year: int = 2026,
) -> float:
    """Compute LTCG tax. Gains stack on top of ordinary taxable income."""
    if long_term_gains <= 0:
        return 0.0
    cfg = _load_year_config(year)
    key = _filing_key(filing_status)
    ltcg_brackets = cfg["ltcg_brackets"][key]

    # Gains sit on top of ordinary income; determine rate by total taxable income
    total_income = taxable_ordinary_income + long_term_gains
    tax = 0.0
    for i, (rate, lower) in enumerate(ltcg_brackets):
        upper = ltcg_brackets[i + 1][1] if i + 1 < len(ltcg_brackets) else float("inf")
        # Only the portion of gains that falls in this bracket
        gain_lower = max(taxable_ordinary_income, lower)
        gain_upper = min(total_income, upper)
        if gain_upper > gain_lower:
            tax += rate * (gain_upper - gain_lower)
    return tax
