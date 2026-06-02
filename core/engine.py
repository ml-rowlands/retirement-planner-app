"""Monte Carlo simulation engine. No Streamlit imports allowed here."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from models import (
    Account,
    AccountType,
    Assumptions,
    FilingStatus,
    Household,
    IncomeStream,
    IncomeType,
    SimulationResult,
    TaxTreatment,
)
from tax.federal import (
    federal_ordinary_tax,
    ltcg_tax,
    obbba_senior_deduction,
    standard_deduction_amount,
)
from tax.rmd import compute_rmd, rmd_start_age, uniform_lifetime_factor
from tax.ss import taxable_ss_benefits
from tax.state import state_income_tax

_DATA_DIR = Path(__file__).parent / "data"
_HIST_RETURNS: Optional[pd.DataFrame] = None


def _load_historical() -> pd.DataFrame:
    global _HIST_RETURNS
    if _HIST_RETURNS is None:
        _HIST_RETURNS = pd.read_csv(_DATA_DIR / "historical_returns.csv")
    return _HIST_RETURNS


# ---------------------------------------------------------------------------
# Return generation
# ---------------------------------------------------------------------------

def _generate_parametric(
    n_years: int,
    n_paths: int,
    assumptions: Assumptions,
    rng: np.random.Generator,
) -> np.ndarray:
    """Draw correlated annual returns from multivariate normal. Shape: (n_years, n_paths, 4)."""
    means = [
        assumptions.stock_return_mean,
        assumptions.bond_return_mean,
        assumptions.cash_return_mean,
        assumptions.inflation_mean,
    ]
    vols = [
        assumptions.stock_return_vol,
        assumptions.bond_return_vol,
        assumptions.cash_return_vol,
        assumptions.inflation_vol,
    ]
    corr = assumptions.stock_bond_corr
    # Simple 4x4 correlation matrix (stocks/bonds correlated; cash/inflation mildly correlated)
    rho = np.array([
        [1.0,  corr, 0.05, -0.10],
        [corr, 1.0,  0.20,  0.05],
        [0.05, 0.20, 1.0,   0.30],
        [-0.10, 0.05, 0.30, 1.0],
    ])
    cov = np.outer(vols, vols) * rho
    draws = rng.multivariate_normal(means, cov, size=(n_years, n_paths))
    return draws  # (n_years, n_paths, 4)


def _generate_historical_bootstrap(
    n_years: int,
    n_paths: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Sample annual return vectors i.i.d. from historical data. Shape: (n_years, n_paths, 4)."""
    hist = _load_historical()[["stocks", "bonds", "tbills", "inflation"]].values
    n_hist = len(hist)
    idx = rng.integers(0, n_hist, size=(n_years, n_paths))
    return hist[idx]  # (n_years, n_paths, 4)


def _generate_block_bootstrap(
    n_years: int,
    n_paths: int,
    block_size: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Sample contiguous blocks from historical data. Shape: (n_years, n_paths, 4)."""
    hist = _load_historical()[["stocks", "bonds", "tbills", "inflation"]].values
    n_hist = len(hist)
    max_start = n_hist - block_size

    # Draw enough blocks to cover n_years
    n_blocks = (n_years + block_size - 1) // block_size
    # Shape: (n_blocks, n_paths)
    starts = rng.integers(0, max_start + 1, size=(n_blocks, n_paths))

    result = np.zeros((n_years, n_paths, 4))
    for b in range(n_blocks):
        y_start = b * block_size
        y_end = min(y_start + block_size, n_years)
        block_len = y_end - y_start
        for p in range(n_paths):
            start = starts[b, p]
            result[y_start:y_end, p, :] = hist[start : start + block_len]
    return result


def generate_returns(
    assumptions: Assumptions,
    n_years: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Generate return paths. Returns shape (n_years, n_paths, 4): stocks, bonds, cash, inflation."""
    n = assumptions.n_paths
    if assumptions.method == "parametric":
        return _generate_parametric(n_years, n, assumptions, rng)
    elif assumptions.method == "historical_bootstrap":
        return _generate_historical_bootstrap(n_years, n, rng)
    else:
        return _generate_block_bootstrap(n_years, n, assumptions.block_size, rng)


# ---------------------------------------------------------------------------
# Income helpers
# ---------------------------------------------------------------------------

def _person_age(person, year: int) -> int:
    return year - person.birth_year


def _income_active(stream: IncomeStream, person_birth_year: int, year: int, survivor: bool = False) -> bool:
    """Check if an income stream is active in a given year."""
    person_age = year - person_birth_year
    if stream.start_age is not None and person_age < stream.start_age:
        return False
    if stream.start_year is not None and year < stream.start_year:
        return False
    if stream.end_age is not None and person_age > stream.end_age:
        return False
    return True


def _get_income_amount(
    stream: IncomeStream,
    person_birth_year: int,
    year: int,
    base_year: int,
    inflation_path: float,
    survivor_only: bool = False,
) -> float:
    """Compute income amount for a stream in a given year (scalar — same across paths)."""
    if not _income_active(stream, person_birth_year, year):
        return 0.0

    years_active = year - max(
        base_year,
        (base_year + stream.start_age - (base_year - person_birth_year)) if stream.start_age else base_year,
    )
    amount = stream.annual_amount

    # Apply COLA
    start_year = stream.start_year or (person_birth_year + stream.start_age if stream.start_age else base_year)
    years_from_start = max(0, year - start_year)
    if stream.cola > 0:
        amount *= (1 + stream.cola) ** years_from_start
    if stream.inflation_adjusted:
        amount *= inflation_path

    if survivor_only and stream.survivor_fraction is not None:
        amount *= stream.survivor_fraction

    return amount


# ---------------------------------------------------------------------------
# Vectorized bracket tax (simplified, for speed)
# ---------------------------------------------------------------------------

def _vec_bracket_tax(income: np.ndarray, brackets: list) -> np.ndarray:
    """Apply progressive tax brackets to an array of incomes. Returns tax array."""
    tax = np.zeros_like(income, dtype=float)
    for i, (rate, lower) in enumerate(brackets):
        upper = float(brackets[i + 1][1]) if i + 1 < len(brackets) else np.inf
        in_bracket = np.clip(income, lower, upper) - lower
        tax += rate * np.maximum(0.0, in_bracket)
    return tax


def _compute_taxes_vectorized(
    ordinary_income: np.ndarray,  # (n_paths,)
    ltcg: np.ndarray,             # (n_paths,)
    ss_benefits: float,           # scalar (same per year)
    other_agi_for_ss: np.ndarray, # (n_paths,) — ordinary excl SS + ltcg
    tax_exempt_interest: float,
    filing_status: FilingStatus,
    state: str,
    person_ages: list[int],
    year: int,
    state_override: Optional[float],
) -> np.ndarray:
    """Compute total taxes (federal ordinary + LTCG + state) for each path."""
    from tax.federal import _load_year_config, _filing_key

    cfg = _load_year_config(year)
    key = _filing_key(filing_status)

    # Standard deduction (scalar)
    std_ded = standard_deduction_amount(filing_status, year, person_ages)
    obbba_ded = obbba_senior_deduction(
        filing_status, year, person_ages, float(np.median(other_agi_for_ss))
    )
    total_ded = std_ded + obbba_ded

    # Taxable SS for each path
    n = len(ordinary_income)
    taxable_ss = np.zeros(n)
    # Compute SS taxation for each path (it depends on AGI which varies)
    lower_ss, upper_ss = {
        FilingStatus.SINGLE: (25_000, 34_000),
        FilingStatus.HEAD_OF_HOUSEHOLD: (25_000, 34_000),
        FilingStatus.MARRIED_JOINT: (32_000, 44_000),
    }[filing_status]

    pi = other_agi_for_ss + tax_exempt_interest + 0.5 * ss_benefits
    # Tier 1 and tier 2 vectorized
    tier1_max = min(0.5 * (upper_ss - lower_ss), 0.5 * ss_benefits)
    # For pi <= lower: 0
    # For lower < pi <= upper: min(0.5*(pi-lower), 0.5*ss)
    # For pi > upper: tier1 + 0.85*(pi-upper), capped at 0.85*ss
    mask_mid = (pi > lower_ss) & (pi <= upper_ss)
    mask_high = pi > upper_ss
    taxable_ss = np.where(mask_mid, np.minimum(0.5 * (pi - lower_ss), 0.5 * ss_benefits), taxable_ss)
    tier2 = 0.85 * np.maximum(0.0, pi - upper_ss)
    taxable_ss = np.where(mask_high, np.minimum(tier1_max + tier2, 0.85 * ss_benefits), taxable_ss)

    # AGI = ordinary + taxable_ss
    agi = ordinary_income + taxable_ss

    # Taxable ordinary income after deductions
    ordinary_agi = agi - ltcg
    taxable_ordinary = np.maximum(0.0, ordinary_agi - total_ded)

    # Federal ordinary tax (vectorized)
    federal_ord = _vec_bracket_tax(taxable_ordinary, cfg["brackets"][key])

    # LTCG tax (stacked on top of ordinary)
    ltcg_brackets = cfg["ltcg_brackets"][key]
    total_inc = taxable_ordinary + ltcg
    ltcg_tax_arr = np.zeros(n)
    for i, (rate, lower) in enumerate(ltcg_brackets):
        if rate == 0.0:
            continue
        upper = float(ltcg_brackets[i + 1][1]) if i + 1 < len(ltcg_brackets) else np.inf
        gain_lower = np.maximum(taxable_ordinary, float(lower))
        gain_upper = np.minimum(total_inc, float(upper))
        ltcg_tax_arr += rate * np.maximum(0.0, gain_upper - gain_lower)

    # State tax (simplified effective rate)
    if state_override is not None:
        st_tax = state_override * agi
    else:
        # Approximate: compute once using median path
        median_agi = float(np.median(agi))
        st_rate_med = state_income_tax(
            state=state,
            filing_status=filing_status,
            ordinary_income=median_agi,
            ss_benefits=ss_benefits,
            pension_income=0.0,
            retirement_distributions=float(np.median(ordinary_income)),
            capital_gains=float(np.median(ltcg)),
        )
        eff_st = st_rate_med / median_agi if median_agi > 0 else 0.0
        st_tax = eff_st * agi

    return federal_ord + ltcg_tax_arr + st_tax


# ---------------------------------------------------------------------------
# Main simulation
# ---------------------------------------------------------------------------

def run_simulation(household: Household) -> SimulationResult:
    """
    Run Monte Carlo simulation for the household.
    Returns SimulationResult with percentile fan chart data and success metrics.
    """
    assumptions = household.assumptions
    n_paths = assumptions.n_paths
    current_year = date.today().year

    # Determine plan horizon
    max_life_year = max(
        p.birth_year + p.life_expectancy_age for p in household.persons
    )
    n_years = max_life_year - current_year + 1
    if n_years <= 0:
        n_years = 1

    years = list(range(current_year, current_year + n_years))

    # RNG
    if assumptions.random_seed is not None:
        rng = np.random.default_rng(assumptions.random_seed)
    else:
        rng = np.random.default_rng()

    # Generate all return paths upfront: shape (n_years, n_paths, 4)
    returns = generate_returns(assumptions, n_years, rng)

    # --- Set up account arrays ---
    accounts = household.accounts
    n_accounts = len(accounts)
    balances = np.zeros((n_accounts, n_paths))
    for i, acct in enumerate(accounts):
        balances[i, :] = acct.balance

    # Cost basis for taxable accounts (needed for cap gains)
    basis = np.zeros((n_accounts, n_paths))
    for i, acct in enumerate(accounts):
        if acct.cost_basis is not None:
            basis[i, :] = acct.cost_basis

    # Account allocations: shape (n_accounts, 3)
    alloc = np.array([[a.alloc_stocks, a.alloc_bonds, a.alloc_cash] for a in accounts])

    # Account type lookup
    acct_types = [a.type for a in accounts]
    acct_owners = [a.owner for a in accounts]

    # Custom assets
    custom_assets = household.custom_assets
    n_custom = len(custom_assets)
    custom_values = np.zeros((n_custom, n_paths))
    for i, ca in enumerate(custom_assets):
        custom_values[i, :] = ca.current_value
    custom_basis = np.array([ca.cost_basis or ca.current_value for ca in custom_assets])

    # --- Person lookup ---
    persons = {p.name: p for p in household.persons}

    # --- Survivor state ---
    # For 2-person households, track when one person dies (deterministic v1)
    survivor_year: Optional[int] = None
    survivor_name: Optional[str] = None
    if len(household.persons) == 2:
        p0, p1 = household.persons
        death_year_p0 = p0.birth_year + p0.life_expectancy_age
        death_year_p1 = p1.birth_year + p1.life_expectancy_age
        if death_year_p0 < death_year_p1:
            survivor_year = death_year_p0
            survivor_name = p1.name
        else:
            survivor_year = death_year_p1
            survivor_name = p0.name

    # --- Withdrawal order index lists ---
    withdrawal_order_types = assumptions.withdrawal_order
    acct_order_indices: list[list[int]] = []
    for wtype in withdrawal_order_types:
        indices = [i for i, t in enumerate(acct_types) if t == wtype]
        if indices:
            acct_order_indices.append(indices)

    # --- Output arrays ---
    portfolio_history = np.zeros((n_years, n_paths))
    taxes_history = np.zeros((n_years, n_paths))
    depleted = np.zeros(n_paths, dtype=bool)
    depletion_ages = np.full(n_paths, np.nan)

    # Income source tracking (median; dict of source -> list)
    income_sources = {
        "Social Security": [],
        "Pension / Annuity": [],
        "Part-time / Other": [],
        "Portfolio Withdrawals": [],
        "Custom Assets": [],
    }
    median_taxes_per_year = []

    # Cumulative inflation per path
    cum_inflation = np.ones(n_paths)

    # Spending tracker for guardrails
    last_spending = np.full(n_paths, assumptions.annual_spending)

    # Prior-year balances for RMD (per account per path)
    prior_balances = balances.copy()

    filing_status = household.filing_status

    for y, year in enumerate(years):
        r = returns[y]  # (n_paths, 4): stocks, bonds, cash, inflation
        inflation_y = r[:, 3]

        # Update cumulative inflation
        cum_inflation *= (1 + inflation_y)

        # --- 2. Grow accounts ---
        # Weighted return per account per path: (n_accounts, n_paths)
        acct_returns = alloc @ r[:, :3].T  # (n_accounts, n_paths)
        balances = balances * (1 + acct_returns)
        # Update cost basis for taxable accounts (basis doesn't grow)
        # (basis stays fixed; unrealized gains grow)

        # Grow custom assets
        for i, ca in enumerate(custom_assets):
            custom_values[i, :] *= (1 + ca.growth_rate)

        # --- 3. Non-portfolio income ---
        # Determine survivor state
        is_survivor_phase = survivor_year is not None and year > survivor_year
        current_filing = (
            FilingStatus.SINGLE if is_survivor_phase else filing_status
        )

        person_ages_this_year = [year - p.birth_year for p in household.persons]
        if is_survivor_phase and len(household.persons) == 2:
            surviving_person = persons[survivor_name]
            person_ages_this_year = [year - surviving_person.birth_year]

        # Income from streams
        ss_income = 0.0
        pension_income = 0.0
        other_income = 0.0
        ss_source_income: dict[str, float] = {}

        # Median inflation for scalar income calculations
        med_infl = float(np.median(cum_inflation))

        for stream in household.income_streams:
            owner = persons[stream.owner]
            # Skip if owner has died (in survivor phase and this person is the deceased)
            if is_survivor_phase and stream.owner != survivor_name:
                # Check survivor fraction
                if stream.survivor_fraction is not None:
                    pass  # use survivor fraction below
                else:
                    continue

            amount = _get_income_amount(
                stream,
                owner.birth_year,
                year,
                current_year,
                med_infl,
                survivor_only=is_survivor_phase and stream.owner != survivor_name,
            )

            if stream.type == IncomeType.SOCIAL_SECURITY:
                ss_income += amount
            elif stream.type in (IncomeType.PENSION, IncomeType.ANNUITY):
                pension_income += amount
            else:
                other_income += amount

        # Custom asset cashflows
        custom_cashflow = 0.0
        for i, ca in enumerate(custom_assets):
            if ca.annual_cashflow != 0:
                custom_cashflow += ca.annual_cashflow

        # --- 4. Spending need ---
        phase_mult = 1.0
        if assumptions.spending_phases:
            from core.strategies import spending_phase_multiplier
            avg_age = int(np.mean(person_ages_this_year)) if person_ages_this_year else 70
            phase_mult = spending_phase_multiplier(avg_age, assumptions.spending_phases)

        med_cum_infl = float(np.median(cum_inflation))

        if assumptions.withdrawal_strategy == "fixed_real":
            spending_target = assumptions.annual_spending * med_cum_infl * phase_mult
            spending = np.full(n_paths, spending_target)
        elif assumptions.withdrawal_strategy == "guardrails":
            from core.strategies import guardrails_spending
            total_portfolio = balances.sum(axis=0)
            spending = np.array([
                guardrails_spending(
                    assumptions.annual_spending,
                    float(cum_inflation[p]),
                    float(total_portfolio[p]),
                    sum(a.balance for a in accounts),
                    float(last_spending[p]),
                    phase_multiplier=phase_mult,
                )
                for p in range(n_paths)
            ])
        else:  # vpw
            from core.strategies import vpw_spending
            total_portfolio = balances.sum(axis=0)
            avg_age_v = int(np.mean(person_ages_this_year)) if person_ages_this_year else 70
            spending = np.array([
                vpw_spending(float(total_portfolio[p]), avg_age_v)
                for p in range(n_paths)
            ])
        last_spending = spending.copy()

        # --- One-time and fixed expenses ---
        extra_expenses = 0.0
        for exp in household.expenses:
            if exp.is_one_time:
                if exp.start_year == year:
                    extra_expenses += exp.annual_amount
            else:
                if (exp.start_year is None or year >= exp.start_year) and \
                   (exp.end_year is None or year <= exp.end_year):
                    amt = exp.annual_amount
                    if exp.inflation_adjusted:
                        amt *= med_cum_infl
                    extra_expenses += amt

        spending = spending + extra_expenses

        # --- 5. RMDs from Traditional accounts ---
        rmd_per_account = np.zeros((n_accounts, n_paths))
        total_rmd = np.zeros(n_paths)
        for i, acct in enumerate(accounts):
            if acct.type != AccountType.TRADITIONAL:
                continue
            owner = persons[acct.owner]
            age = year - owner.birth_year
            start_age = rmd_start_age(owner.birth_year)
            if age < start_age:
                continue
            factor = uniform_lifetime_factor(age)
            if factor <= 0:
                continue
            # RMD = prior_year_end_balance / factor
            rmd = np.maximum(0.0, prior_balances[i, :] / factor)
            # Cap at actual balance
            rmd = np.minimum(rmd, balances[i, :])
            rmd_per_account[i, :] = rmd
            balances[i, :] -= rmd
            total_rmd += rmd

        # --- 6 & 7. Withdrawals + Taxes (2-iteration fixed point) ---
        non_portfolio_income = ss_income + pension_income + other_income + custom_cashflow
        gross_withdrawal_needed = np.maximum(0.0, spending - non_portfolio_income - total_rmd)

        # Estimate taxes on non-portfolio income to add to withdrawal need
        # First-pass tax estimate
        for _iter in range(2):
            # Build ordinary income = non-portfolio + RMD + withdrawal
            ordinary_income = (
                non_portfolio_income
                + total_rmd
                + gross_withdrawal_needed  # approx traditional portion
            )
            # Estimate LTCG from taxable account portion of withdrawal
            ltcg_est = np.zeros(n_paths)
            for i, acct in enumerate(accounts):
                if acct.type == AccountType.TAXABLE:
                    bal = balances[i, :]
                    gain_frac = np.where(
                        bal > 0, np.maximum(0.0, (bal - basis[i, :])) / bal, 0.0
                    )
                    ltcg_est += gain_frac * gross_withdrawal_needed * 0.3  # rough allocation

            taxes = _compute_taxes_vectorized(
                ordinary_income=ordinary_income,
                ltcg=ltcg_est,
                ss_benefits=ss_income,
                other_agi_for_ss=ordinary_income - ss_income,
                tax_exempt_interest=0.0,
                filing_status=current_filing,
                state=assumptions.state,
                person_ages=person_ages_this_year,
                year=year,
                state_override=None,
            )
            # Add taxes to withdrawal need
            gross_withdrawal_needed = np.maximum(
                0.0, spending - non_portfolio_income - total_rmd + taxes
            )

        # --- Execute withdrawals from accounts per withdrawal order ---
        withdrawal_remaining = gross_withdrawal_needed.copy()
        total_trad_withdrawn = np.zeros(n_paths)
        total_roth_withdrawn = np.zeros(n_paths)
        total_taxable_withdrawn = np.zeros(n_paths)
        total_ltcg = np.zeros(n_paths)

        # Roth conversion (before discretionary withdrawals)
        roth_converted = np.zeros(n_paths)
        if assumptions.roth_conversion_strategy == "fill_to_bracket" and \
           assumptions.roth_conversion_ceiling_bracket is not None:
            from core.strategies import roth_conversion_amount
            # Find Traditional indices with balance
            trad_indices = [i for i, t in enumerate(acct_types) if t == AccountType.TRADITIONAL]
            roth_indices = [i for i, t in enumerate(acct_types) if t == AccountType.ROTH]
            if trad_indices and roth_indices:
                current_ordinary = np.full(n_paths, non_portfolio_income + total_rmd)
                for p in range(n_paths):
                    trad_bal = sum(balances[i, p] for i in trad_indices)
                    conv = roth_conversion_amount(
                        float(current_ordinary[p]),
                        trad_bal,
                        current_filing.value,
                        assumptions.roth_conversion_ceiling_bracket,
                        year,
                    )
                    roth_converted[p] = conv
                    # Move from first Traditional to first Roth
                    remaining_conv = conv
                    for ti in trad_indices:
                        take = min(remaining_conv, balances[ti, p])
                        balances[ti, p] -= take
                        remaining_conv -= take
                        if remaining_conv <= 0:
                            break
                    for ri in roth_indices:
                        balances[ri, p] += conv
                        break

        for acct_group in acct_order_indices:
            for i in acct_group:
                acct_type = acct_types[i]
                available = np.maximum(0.0, balances[i, :])
                take = np.minimum(withdrawal_remaining, available)

                balances[i, :] -= take
                withdrawal_remaining -= take

                if acct_type == AccountType.TRADITIONAL:
                    total_trad_withdrawn += take
                elif acct_type == AccountType.ROTH:
                    total_roth_withdrawn += take
                elif acct_type == AccountType.TAXABLE:
                    # Realize cap gains proportionally
                    bal_before = available
                    gain_frac = np.where(
                        bal_before > 0,
                        np.maximum(0.0, (bal_before - basis[i, :])) / bal_before,
                        0.0,
                    )
                    gains = gain_frac * take
                    total_ltcg += gains
                    # Reduce basis proportionally
                    basis_frac = np.where(bal_before > 0, basis[i, :] / bal_before, 1.0)
                    basis[i, :] -= basis_frac * take
                    basis[i, :] = np.maximum(0.0, basis[i, :])
                    total_taxable_withdrawn += take

        # Custom asset liquidation events
        for i, ca in enumerate(custom_assets):
            if ca.liquidation_year == year:
                proceeds = custom_values[i, :]
                gains = np.maximum(0.0, proceeds - custom_basis[i])
                total_ltcg += gains
                custom_values[i, :] = 0.0

        # --- Track depletion ---
        total_portfolio = balances.sum(axis=0)
        newly_depleted = (~depleted) & (total_portfolio <= 0) & (withdrawal_remaining > 0)
        if newly_depleted.any():
            avg_age_dep = int(np.mean(person_ages_this_year)) if person_ages_this_year else 70
            depletion_ages[newly_depleted] = float(avg_age_dep)
            depleted[newly_depleted] = True

        # Zero out balances for depleted paths
        balances = np.where(depleted[None, :], 0.0, balances)

        # --- Save prior balances for next year's RMD ---
        prior_balances = balances.copy()

        # --- Record outputs ---
        portfolio_history[y, :] = total_portfolio
        taxes_history[y, :] = taxes

        # Income sources (median values for charting)
        income_sources["Social Security"].append(ss_income)
        income_sources["Pension / Annuity"].append(pension_income)
        income_sources["Part-time / Other"].append(other_income + custom_cashflow)
        income_sources["Portfolio Withdrawals"].append(float(np.median(gross_withdrawal_needed)))
        income_sources["Custom Assets"].append(custom_cashflow)
        median_taxes_per_year.append(float(np.median(taxes)))

    # --- Aggregate results ---
    prob_success = float(1.0 - np.mean(depleted))

    # Fan chart percentiles per year
    p10 = np.percentile(portfolio_history, 10, axis=1).tolist()
    p25 = np.percentile(portfolio_history, 25, axis=1).tolist()
    p50 = np.percentile(portfolio_history, 50, axis=1).tolist()
    p75 = np.percentile(portfolio_history, 75, axis=1).tolist()
    p90 = np.percentile(portfolio_history, 90, axis=1).tolist()

    terminal = portfolio_history[-1, :].tolist()
    depletion_ages_list = [float(x) for x in depletion_ages if not np.isnan(x)]

    return SimulationResult(
        years=years,
        p10=p10,
        p25=p25,
        p50=p50,
        p75=p75,
        p90=p90,
        probability_of_success=prob_success,
        terminal_wealth_distribution=terminal,
        depletion_ages=depletion_ages_list,
        median_taxes_per_year=median_taxes_per_year,
        median_income_by_source=income_sources,
        n_paths=n_paths,
        plan_horizon_year=max_life_year,
        method=assumptions.method,
    )


def scenario_hash(household: Household) -> str:
    """Hash a Household for st.cache_data keying."""
    return hashlib.md5(household.model_dump_json().encode()).hexdigest()
