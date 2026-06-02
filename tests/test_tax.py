"""Tax engine unit tests against hand-computed cases."""
import pytest
from models import FilingStatus
from tax.federal import federal_ordinary_tax, ltcg_tax, standard_deduction_amount, obbba_senior_deduction
from tax.ss import taxable_ss_benefits
from tax.rmd import compute_rmd, rmd_start_age


# ── Ordinary income brackets ─────────────────────────────────────────────────

class TestFederalOrdinaryTax:
    def test_zero_income(self):
        assert federal_ordinary_tax(0, FilingStatus.SINGLE) == 0.0

    def test_negative_income(self):
        assert federal_ordinary_tax(-1000, FilingStatus.SINGLE) == 0.0

    def test_single_10pct_bracket(self):
        # $10,000 income — all in 10% bracket
        tax = federal_ordinary_tax(10_000, FilingStatus.SINGLE)
        assert abs(tax - 1_000.0) < 1.0

    def test_single_12pct_bracket(self):
        # $30,000 income: 10% on $12,400 = $1,240; 12% on ($30,000 - $12,400) = $2,112 → $3,352
        tax = federal_ordinary_tax(30_000, FilingStatus.SINGLE)
        expected = 0.10 * 12_400 + 0.12 * (30_000 - 12_400)
        assert abs(tax - expected) < 1.0

    def test_single_22pct_bracket(self):
        # $80,000 income crosses into 22% bracket
        tax = federal_ordinary_tax(80_000, FilingStatus.SINGLE)
        expected = (
            0.10 * 12_400
            + 0.12 * (50_400 - 12_400)
            + 0.22 * (80_000 - 50_400)
        )
        assert abs(tax - expected) < 1.0

    def test_mfj_10pct_bracket(self):
        tax = federal_ordinary_tax(20_000, FilingStatus.MARRIED_JOINT)
        expected = 0.10 * 20_000
        assert abs(tax - expected) < 1.0

    def test_mfj_22pct_bracket(self):
        # $150,000 for MFJ
        tax = federal_ordinary_tax(150_000, FilingStatus.MARRIED_JOINT)
        expected = (
            0.10 * 24_800
            + 0.12 * (100_800 - 24_800)
            + 0.22 * (150_000 - 100_800)
        )
        assert abs(tax - expected) < 1.0

    def test_head_of_household(self):
        tax = federal_ordinary_tax(50_000, FilingStatus.HEAD_OF_HOUSEHOLD)
        expected = 0.10 * 17_700 + 0.12 * (50_000 - 17_700)
        assert abs(tax - expected) < 1.0


class TestStandardDeduction:
    def test_single_no_age(self):
        ded = standard_deduction_amount(FilingStatus.SINGLE, 2026, [55])
        assert ded == 16_100

    def test_single_age_65(self):
        ded = standard_deduction_amount(FilingStatus.SINGLE, 2026, [66])
        assert ded == 16_100 + 2_050

    def test_mfj_both_65(self):
        ded = standard_deduction_amount(FilingStatus.MARRIED_JOINT, 2026, [67, 65])
        assert ded == 32_200 + 2 * 1_650

    def test_mfj_one_65(self):
        ded = standard_deduction_amount(FilingStatus.MARRIED_JOINT, 2026, [60, 68])
        assert ded == 32_200 + 1_650


class TestOBBBASeniorDeduction:
    def test_not_applicable_after_2028(self):
        ded = obbba_senior_deduction(FilingStatus.SINGLE, 2029, [68], 50_000)
        assert ded == 0.0

    def test_full_deduction_below_threshold(self):
        ded = obbba_senior_deduction(FilingStatus.SINGLE, 2026, [68], 50_000)
        assert ded == 6_000.0

    def test_phaseout(self):
        # $15,000 above threshold → 6% * $15,000 = $900 reduction
        ded = obbba_senior_deduction(FilingStatus.SINGLE, 2026, [68], 90_000)
        expected = max(0, 6_000 - 0.06 * (90_000 - 75_000))
        assert abs(ded - expected) < 1.0

    def test_fully_phased_out(self):
        ded = obbba_senior_deduction(FilingStatus.SINGLE, 2026, [68], 200_000)
        assert ded == 0.0

    def test_mfj_two_qualifying(self):
        ded = obbba_senior_deduction(FilingStatus.MARRIED_JOINT, 2026, [67, 68], 100_000)
        expected = max(0, 12_000 - 0.06 * (100_000 - 150_000))  # below threshold → full
        assert ded == 12_000.0


# ── LTCG tax ─────────────────────────────────────────────────────────────────

class TestLTCGTax:
    def test_zero_gains(self):
        assert ltcg_tax(0, 50_000, FilingStatus.SINGLE) == 0.0

    def test_gains_in_0pct_bracket(self):
        # Single, ordinary income = 20,000; gains = 10,000 → total = 30,000 < $49,450 → 0%
        tax = ltcg_tax(10_000, 20_000, FilingStatus.SINGLE)
        assert tax == 0.0

    def test_gains_in_15pct_bracket(self):
        # Single, ordinary = 40,000; gains = 20,000 → straddles 0% and 15%
        # Ordinary fills 0–40k; gains from 40k to 60k
        # 0% applies up to $49,450; 15% on $60k - $49,450 = $10,550
        tax = ltcg_tax(20_000, 40_000, FilingStatus.SINGLE)
        expected = 0.15 * (60_000 - 49_450)
        assert abs(tax - expected) < 1.0

    def test_gains_all_15pct(self):
        # Single, ordinary = 100,000; gains = 10,000 → all at 15%
        tax = ltcg_tax(10_000, 100_000, FilingStatus.SINGLE)
        assert abs(tax - 0.15 * 10_000) < 1.0

    def test_mfj_0pct_bracket(self):
        # MFJ, ordinary = 50,000; gains = 30,000 → total 80k < $98,900 → 0%
        tax = ltcg_tax(30_000, 50_000, FilingStatus.MARRIED_JOINT)
        assert tax == 0.0


# ── SS taxation ──────────────────────────────────────────────────────────────

class TestSSBenefitsTaxation:
    def test_below_lower_threshold_single(self):
        # PI = 10,000 + 0 + 0.5*20,000 = 20,000 < $25,000 → $0 taxable
        t = taxable_ss_benefits(20_000, 10_000, 0, FilingStatus.SINGLE)
        assert t == 0.0

    def test_between_thresholds_single(self):
        # PI = 25,000 + 0 + 0.5*10,000 = 30,000; in [25k, 34k]
        # taxable = min(0.5*(30k-25k), 0.5*10k) = min(2500, 5000) = 2500
        t = taxable_ss_benefits(10_000, 25_000, 0, FilingStatus.SINGLE)
        assert abs(t - 2_500.0) < 1.0

    def test_above_upper_threshold_single(self):
        # PI = 40,000 + 0 + 0.5*20,000 = 50,000; above $34,000
        # tier1 = min(0.5*(34k-25k), 0.5*20k) = min(4500, 10000) = 4500
        # tier2 = 0.85*(50k-34k) = 13,600
        # total = min(18,100, 0.85*20k) = min(18100, 17000) = 17000
        t = taxable_ss_benefits(20_000, 40_000, 0, FilingStatus.SINGLE)
        expected = min(4500 + 0.85 * (50_000 - 34_000), 0.85 * 20_000)
        assert abs(t - expected) < 1.0

    def test_capped_at_85pct(self):
        # Very high income — capped at 85%
        t = taxable_ss_benefits(30_000, 200_000, 0, FilingStatus.SINGLE)
        assert abs(t - 0.85 * 30_000) < 1.0

    def test_mfj_below_threshold(self):
        # PI = 15,000 + 0 + 0.5*20,000 = 25,000 < $32,000 → $0
        t = taxable_ss_benefits(20_000, 15_000, 0, FilingStatus.MARRIED_JOINT)
        assert t == 0.0

    def test_tax_exempt_interest_counts(self):
        # PI includes tax-exempt interest
        t_without = taxable_ss_benefits(10_000, 24_000, 0, FilingStatus.SINGLE)
        t_with = taxable_ss_benefits(10_000, 24_000, 5_000, FilingStatus.SINGLE)
        assert t_with > t_without


# ── RMDs ─────────────────────────────────────────────────────────────────────

class TestRMDs:
    def test_start_age_born_1959(self):
        assert rmd_start_age(1959) == 73

    def test_start_age_born_1960(self):
        assert rmd_start_age(1960) == 75

    def test_start_age_born_1951(self):
        assert rmd_start_age(1951) == 73

    def test_no_rmd_before_start(self):
        rmd = compute_rmd(500_000, 72, 1960)  # born 1960 → start at 75
        assert rmd == 0.0

    def test_rmd_at_73(self):
        # Factor at 73 ≈ 26.5; RMD = 1,000,000 / 26.5 ≈ 37,736
        rmd = compute_rmd(1_000_000, 73, 1951)  # born 1951 → starts at 73
        assert abs(rmd - 1_000_000 / 26.5) < 100

    def test_rmd_at_75(self):
        # Factor at 75 ≈ 24.6; RMD = 1,000,000 / 24.6 ≈ 40,650
        rmd = compute_rmd(1_000_000, 75, 1960)
        assert abs(rmd - 1_000_000 / 24.6) < 100

    def test_rmd_at_80(self):
        # Factor at 80 ≈ 20.2
        rmd = compute_rmd(1_000_000, 80, 1951)
        assert abs(rmd - 1_000_000 / 20.2) < 100

    def test_zero_balance(self):
        assert compute_rmd(0, 75, 1951) == 0.0
