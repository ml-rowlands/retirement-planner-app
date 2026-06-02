"""RMD (Required Minimum Distribution) calculations per SECURE 2.0."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

_CONFIG_DIR = Path(__file__).parent / "config"


@lru_cache(maxsize=1)
def _load_rmd_table() -> dict[int, float]:
    path = _CONFIG_DIR / "rmd_table.yaml"
    with open(path) as f:
        data = yaml.safe_load(f)
    return {int(k): float(v) for k, v in data["uniform_lifetime_table"].items()}


def rmd_start_age(birth_year: int) -> int:
    """
    RMD start age per SECURE 2.0:
    - Born 1950 or earlier: 72 (pre-SECURE 2.0; RMD already started)
    - Born 1951–1959: 73
    - Born 1960 or later: 75
    """
    if birth_year <= 1950:
        return 72
    elif birth_year <= 1959:
        return 73
    else:
        return 75


def uniform_lifetime_factor(age: int) -> float:
    """Return the IRS Uniform Lifetime Table factor for the given age."""
    table = _load_rmd_table()
    if age < min(table):
        return table[min(table)]
    if age > max(table):
        return table[max(table)]
    return table[age]


def compute_rmd(prior_year_end_balance: float, age: int, birth_year: int) -> float:
    """
    Compute the annual RMD amount.

    Args:
        prior_year_end_balance: 12/31 balance of the prior year
        age: account owner's age in the current year
        birth_year: owner's birth year (used to determine start age)

    Returns:
        RMD amount (0 if RMD not yet required or balance is 0)
    """
    start_age = rmd_start_age(birth_year)
    if age < start_age:
        return 0.0
    if prior_year_end_balance <= 0:
        return 0.0
    factor = uniform_lifetime_factor(age)
    return prior_year_end_balance / factor
