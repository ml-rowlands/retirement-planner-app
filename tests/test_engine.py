"""Monte Carlo engine tests."""
import numpy as np
import pytest
from datetime import date

from models import (
    Account,
    AccountType,
    Assumptions,
    FilingStatus,
    Household,
    IncomeStream,
    IncomeType,
    Person,
    TaxTreatment,
)
from core.engine import run_simulation, scenario_hash


def _make_household(
    annual_spending: float = 60_000,
    n_paths: int = 200,
    method: str = "parametric",
    seed: int = 42,
    stock_return_mean: float = 0.07,
    portfolio_balance: float = 1_000_000,
) -> Household:
    person = Person(
        name="Alice",
        birth_date=date(1960, 1, 1),
        retirement_age=65,
        life_expectancy_age=90,
        ss_claim_age=67,
        ss_pia_monthly=2000,
    )
    account = Account(
        id="trad_ira",
        label="Traditional IRA",
        owner="Alice",
        type=AccountType.TRADITIONAL,
        balance=portfolio_balance,
        alloc_stocks=0.6,
        alloc_bonds=0.35,
        alloc_cash=0.05,
    )
    income = IncomeStream(
        id="ss_alice",
        label="SS Alice",
        owner="Alice",
        type=IncomeType.SOCIAL_SECURITY,
        annual_amount=24_000,
        start_age=67,
        tax_treatment=TaxTreatment.SS_RULES,
    )
    assumptions = Assumptions(
        annual_spending=annual_spending,
        n_paths=n_paths,
        method=method,
        random_seed=seed,
        stock_return_mean=stock_return_mean,
    )
    return Household(
        persons=[person],
        accounts=[account],
        income_streams=[income],
        expenses=[],
        filing_status=FilingStatus.SINGLE,
        assumptions=assumptions,
    )


class TestSimulationDeterminism:
    def test_same_seed_same_result(self):
        hh = _make_household()
        r1 = run_simulation(hh)
        r2 = run_simulation(hh)
        assert r1.probability_of_success == r2.probability_of_success
        assert r1.p50 == r2.p50

    def test_different_seed_different_result(self):
        hh1 = _make_household(seed=1)
        hh2 = _make_household(seed=2)
        r1 = run_simulation(hh1)
        r2 = run_simulation(hh2)
        # Different seeds should (almost always) give different results
        # The probability may differ by at least a small amount
        assert r1.p50 != r2.p50


class TestPropertyTests:
    def test_higher_spending_lowers_success(self):
        """More spending ≤ success probability."""
        hh_low = _make_household(annual_spending=40_000)
        hh_high = _make_household(annual_spending=120_000)
        r_low = run_simulation(hh_low)
        r_high = run_simulation(hh_high)
        assert r_high.probability_of_success <= r_low.probability_of_success

    def test_larger_portfolio_raises_success(self):
        hh_small = _make_household(portfolio_balance=200_000)
        hh_large = _make_household(portfolio_balance=2_000_000)
        r_small = run_simulation(hh_small)
        r_large = run_simulation(hh_large)
        assert r_large.probability_of_success >= r_small.probability_of_success

    def test_success_prob_between_0_and_1(self):
        hh = _make_household()
        r = run_simulation(hh)
        assert 0.0 <= r.probability_of_success <= 1.0

    def test_output_years_count_correct(self):
        hh = _make_household()
        r = run_simulation(hh)
        n_years = len(r.years)
        assert len(r.p10) == n_years
        assert len(r.p50) == n_years
        assert len(r.p90) == n_years
        assert len(r.median_taxes_per_year) == n_years


class TestReturnMethods:
    @pytest.mark.parametrize("method", ["parametric", "historical_bootstrap", "block_bootstrap"])
    def test_all_methods_run(self, method):
        hh = _make_household(method=method, n_paths=100)
        r = run_simulation(hh)
        assert r.probability_of_success >= 0.0
        assert r.probability_of_success <= 1.0


class TestScenarioHash:
    def test_same_household_same_hash(self):
        hh = _make_household()
        h1 = scenario_hash(hh)
        h2 = scenario_hash(hh)
        assert h1 == h2

    def test_different_household_different_hash(self):
        hh1 = _make_household(annual_spending=50_000)
        hh2 = _make_household(annual_spending=60_000)
        assert scenario_hash(hh1) != scenario_hash(hh2)
