"""Social Security taxation — IRS Publication 915 two-tier worksheet."""
from __future__ import annotations

from models import FilingStatus

# Thresholds are fixed (NOT inflation-indexed)
_SS_THRESHOLDS = {
    FilingStatus.SINGLE: (25_000, 34_000),
    FilingStatus.HEAD_OF_HOUSEHOLD: (25_000, 34_000),
    FilingStatus.MARRIED_JOINT: (32_000, 44_000),
}


def taxable_ss_benefits(
    ss_benefits: float,
    other_agi: float,          # AGI excluding Social Security benefits
    tax_exempt_interest: float,
    filing_status: FilingStatus,
) -> float:
    """
    Compute taxable portion of Social Security benefits using the full
    IRS Pub 915 two-tier provisional income worksheet.

    Returns the amount of SS benefits included in gross income (0 to 0.85 * ss_benefits).
    """
    if ss_benefits <= 0:
        return 0.0

    lower, upper = _SS_THRESHOLDS[filing_status]

    # Provisional income (PI)
    pi = other_agi + tax_exempt_interest + 0.5 * ss_benefits

    if pi <= lower:
        return 0.0

    if pi <= upper:
        # Tier 1 only: up to 50% of SS is taxable
        tier1 = min(0.5 * (pi - lower), 0.5 * ss_benefits)
        return tier1

    # Both tiers apply
    # Tier 1 amount: 50% of (upper - lower), capped at 50% of SS
    tier1 = min(0.5 * (upper - lower), 0.5 * ss_benefits)
    # Tier 2: 85% of excess over upper threshold
    tier2 = 0.85 * (pi - upper)
    # Total capped at 85% of benefits
    taxable = min(tier1 + tier2, 0.85 * ss_benefits)
    return taxable
