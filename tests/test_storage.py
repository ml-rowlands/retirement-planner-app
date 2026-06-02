"""Storage serialization round-trip tests."""
import json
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
from storage.serialization import serialize_household, deserialize_household


def _make_household() -> Household:
    p1 = Person(
        name="Bob",
        birth_date=date(1958, 3, 10),
        retirement_age=66,
        life_expectancy_age=92,
        ss_claim_age=70,
        ss_pia_monthly=3000,
    )
    p2 = Person(
        name="Carol",
        birth_date=date(1962, 7, 20),
        retirement_age=65,
        life_expectancy_age=93,
        ss_claim_age=67,
        ss_pia_monthly=2000,
    )
    accounts = [
        Account(
            id="trad_401k",
            label="401(k)",
            owner="Bob",
            type=AccountType.TRADITIONAL,
            balance=600_000,
            alloc_stocks=0.60,
            alloc_bonds=0.35,
            alloc_cash=0.05,
        ),
        Account(
            id="roth",
            label="Roth IRA",
            owner="Carol",
            type=AccountType.ROTH,
            balance=120_000,
            alloc_stocks=0.70,
            alloc_bonds=0.25,
            alloc_cash=0.05,
        ),
        Account(
            id="taxable",
            label="Joint brokerage",
            owner="Bob",
            type=AccountType.TAXABLE,
            balance=200_000,
            cost_basis=110_000,
            alloc_stocks=0.50,
            alloc_bonds=0.40,
            alloc_cash=0.10,
        ),
    ]
    income = [
        IncomeStream(
            id="ss_bob",
            label="SS Bob",
            owner="Bob",
            type=IncomeType.SOCIAL_SECURITY,
            annual_amount=36_000,
            start_age=70,
            tax_treatment=TaxTreatment.SS_RULES,
        ),
    ]
    assumptions = Assumptions(annual_spending=80_000, state="fl", n_paths=500)
    return Household(
        persons=[p1, p2],
        accounts=accounts,
        income_streams=income,
        expenses=[],
        filing_status=FilingStatus.MARRIED_JOINT,
        assumptions=assumptions,
    )


class TestRoundTrip:
    def test_basic_roundtrip(self):
        hh = _make_household()
        json_str = serialize_household(hh)
        hh2, warnings = deserialize_household(json_str)
        assert hh2.persons[0].name == hh.persons[0].name
        assert hh2.persons[1].birth_date == hh2.persons[1].birth_date
        assert len(hh2.accounts) == len(hh.accounts)
        assert hh2.filing_status == hh.filing_status
        assert hh2.assumptions.annual_spending == hh.assumptions.annual_spending

    def test_no_data_loss(self):
        hh = _make_household()
        json_str = serialize_household(hh)
        hh2, _ = deserialize_household(json_str)
        # Check all accounts present and balances match
        orig_by_id = {a.id: a for a in hh.accounts}
        new_by_id = {a.id: a for a in hh2.accounts}
        for aid, acct in orig_by_id.items():
            assert aid in new_by_id
            assert abs(new_by_id[aid].balance - acct.balance) < 0.01

    def test_schema_version_present(self):
        hh = _make_household()
        json_str = serialize_household(hh)
        data = json.loads(json_str)
        assert "schema_version" in data

    def test_version_mismatch_produces_warning(self):
        hh = _make_household()
        json_str = serialize_household(hh)
        data = json.loads(json_str)
        data["schema_version"] = "0.0"
        json_str2 = json.dumps(data)
        hh2, warnings = deserialize_household(json_str2)
        assert any("0.0" in w for w in warnings)

    def test_invalid_json_raises(self):
        with pytest.raises(ValueError, match="Invalid JSON"):
            deserialize_household("not json at all {{{")

    def test_invalid_model_raises(self):
        data = {"persons": [], "schema_version": "1.0"}  # no persons → validation error
        with pytest.raises(ValueError):
            deserialize_household(json.dumps(data))
