"""Annual tax orchestration per spec §5.7."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from models import FilingStatus
from tax.federal import (
    federal_ordinary_tax,
    ltcg_tax,
    marginal_rate,
    obbba_senior_deduction,
    standard_deduction_amount,
)
from tax.ss import taxable_ss_benefits
from tax.state import state_income_tax


@dataclass
class TaxInputs:
    year: int
    filing_status: FilingStatus
    state: str
    # Income sources (gross amounts)
    pension_income: float = 0.0
    annuity_income: float = 0.0        # ordinary portion
    ss_benefits: float = 0.0
    part_time_income: float = 0.0
    rental_income: float = 0.0
    other_ordinary_income: float = 0.0
    rmd_income: float = 0.0            # forced RMD (already counted in withdrawal)
    roth_conversion_amount: float = 0.0
    traditional_withdrawal: float = 0.0  # discretionary trad withdrawal
    realized_ltcg: float = 0.0
    tax_exempt_interest: float = 0.0
    # Per-person ages for standard deduction computation
    person_ages: list[int] = field(default_factory=list)
    # State override
    state_effective_rate_override: Optional[float] = None


@dataclass
class TaxOutputs:
    federal_ordinary_tax: float = 0.0
    federal_ltcg_tax: float = 0.0
    state_tax: float = 0.0
    total_tax: float = 0.0
    effective_rate: float = 0.0
    marginal_rate: float = 0.0
    taxable_ss: float = 0.0
    agi: float = 0.0
    taxable_income: float = 0.0


def compute_annual_taxes(inputs: TaxInputs) -> TaxOutputs:
    """
    Compute annual taxes per §5.7 ordering:
    1. Gross income sources
    2. AGI + taxable SS
    3. Deductions
    4. Federal ordinary + LTCG + state
    """
    out = TaxOutputs()

    # Step 1: Aggregate ordinary income
    ordinary_before_ss = (
        inputs.pension_income
        + inputs.annuity_income
        + inputs.part_time_income
        + inputs.rental_income
        + inputs.other_ordinary_income
        + inputs.rmd_income
        + inputs.roth_conversion_amount
        + inputs.traditional_withdrawal
    )

    # Step 2: Taxable SS (provisional income calculation)
    other_agi = ordinary_before_ss + inputs.realized_ltcg
    out.taxable_ss = taxable_ss_benefits(
        ss_benefits=inputs.ss_benefits,
        other_agi=other_agi,
        tax_exempt_interest=inputs.tax_exempt_interest,
        filing_status=inputs.filing_status,
    )

    # AGI
    out.agi = other_agi + out.taxable_ss

    # Step 3: Deductions
    std_deduction = standard_deduction_amount(
        filing_status=inputs.filing_status,
        year=inputs.year,
        ages_65_plus=inputs.person_ages,
    )
    # OBBBA senior deduction (uses MAGI ≈ AGI for this purpose)
    obbba_ded = obbba_senior_deduction(
        filing_status=inputs.filing_status,
        year=inputs.year,
        ages_65_plus=inputs.person_ages,
        magi=out.agi,
    )
    total_deduction = std_deduction + obbba_ded

    # Taxable income (ordinary)
    ordinary_agi = out.agi - inputs.realized_ltcg  # ordinary portion only
    taxable_ordinary = max(0.0, ordinary_agi - total_deduction)
    out.taxable_income = taxable_ordinary + inputs.realized_ltcg

    # Step 4a: Federal ordinary income tax
    out.federal_ordinary_tax = federal_ordinary_tax(
        taxable_ordinary_income=taxable_ordinary,
        filing_status=inputs.filing_status,
        year=inputs.year,
    )

    # Step 4b: LTCG tax (stacked on top of ordinary)
    out.federal_ltcg_tax = ltcg_tax(
        long_term_gains=inputs.realized_ltcg,
        taxable_ordinary_income=taxable_ordinary,
        filing_status=inputs.filing_status,
        year=inputs.year,
    )

    # Step 4c: State tax
    out.state_tax = state_income_tax(
        state=inputs.state,
        filing_status=inputs.filing_status,
        ordinary_income=out.agi,
        ss_benefits=inputs.ss_benefits,
        pension_income=inputs.pension_income + inputs.annuity_income,
        retirement_distributions=inputs.rmd_income + inputs.traditional_withdrawal,
        capital_gains=inputs.realized_ltcg,
        effective_rate_override=inputs.state_effective_rate_override,
    )

    out.total_tax = out.federal_ordinary_tax + out.federal_ltcg_tax + out.state_tax

    # Effective and marginal rates
    gross = out.agi + inputs.realized_ltcg
    out.effective_rate = out.total_tax / gross if gross > 0 else 0.0
    out.marginal_rate = marginal_rate(
        taxable_ordinary_income=taxable_ordinary,
        filing_status=inputs.filing_status,
        year=inputs.year,
    )

    return out
