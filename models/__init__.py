from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Dict, List, Literal, Optional, Union

from pydantic import BaseModel, field_validator, model_validator


SCHEMA_VERSION = "1.0"


class FilingStatus(str, Enum):
    SINGLE = "single"
    MARRIED_JOINT = "married_joint"
    HEAD_OF_HOUSEHOLD = "head_of_household"


class AccountType(str, Enum):
    TAXABLE = "taxable_brokerage"
    TRADITIONAL = "traditional"
    ROTH = "roth"
    HSA = "hsa"
    HYSA = "hysa"
    CASH = "cash"


class IncomeType(str, Enum):
    PENSION = "pension"
    SOCIAL_SECURITY = "social_security"
    ANNUITY = "annuity"
    RENTAL = "rental"
    PART_TIME = "part_time"
    OTHER = "other"


class TaxTreatment(str, Enum):
    ORDINARY = "ordinary"
    CAP_GAINS = "capital_gains"
    TAX_FREE = "tax_free"
    SS_RULES = "ss_rules"


class Person(BaseModel):
    name: str
    birth_date: date
    retirement_age: int
    life_expectancy_age: int = 95
    ss_claim_age: Optional[int] = None
    ss_pia_monthly: Optional[float] = None

    @field_validator("ss_claim_age")
    @classmethod
    def validate_ss_claim_age(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and not (62 <= v <= 70):
            raise ValueError("ss_claim_age must be between 62 and 70")
        return v

    @property
    def birth_year(self) -> int:
        return self.birth_date.year


class Account(BaseModel):
    id: str
    label: str
    owner: str
    type: AccountType
    balance: float
    cost_basis: Optional[float] = None
    alloc_stocks: float = 0.6
    alloc_bonds: float = 0.3
    alloc_cash: float = 0.1
    expected_return_override: Optional[float] = None

    @model_validator(mode="after")
    def validate_allocations(self) -> "Account":
        total = round(self.alloc_stocks + self.alloc_bonds + self.alloc_cash, 6)
        if abs(total - 1.0) > 0.001:
            raise ValueError(
                f"Account '{self.label}': allocations must sum to 1.0, got {total}"
            )
        if self.type == AccountType.TAXABLE and self.cost_basis is None:
            raise ValueError(
                f"Account '{self.label}': cost_basis is required for taxable accounts"
            )
        return self


class IncomeStream(BaseModel):
    id: str
    label: str
    owner: str
    type: IncomeType
    annual_amount: float
    start_age: Optional[int] = None
    start_year: Optional[int] = None
    end_age: Optional[int] = None
    cola: float = 0.0
    inflation_adjusted: bool = False
    tax_treatment: TaxTreatment = TaxTreatment.ORDINARY
    taxable_fraction: float = 1.0
    survivor_fraction: Optional[float] = None


class Expense(BaseModel):
    id: str
    label: str
    annual_amount: float
    start_year: Optional[int] = None
    end_year: Optional[int] = None
    inflation_adjusted: bool = True
    is_one_time: bool = False


class CustomAsset(BaseModel):
    id: str
    label: str
    current_value: float = 0.0
    growth_rate: float = 0.0
    cost_basis: Optional[float] = None
    annual_cashflow: float = 0.0
    cashflow_tax_treatment: TaxTreatment = TaxTreatment.ORDINARY
    liquidation_year: Optional[int] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_custom_asset(self) -> "CustomAsset":
        if self.liquidation_year is not None and self.cost_basis is None:
            raise ValueError(
                f"CustomAsset '{self.label}': cost_basis required when liquidation_year is set"
            )
        return self


class Assumptions(BaseModel):
    # Market returns (nominal by default; labeled clearly in UI)
    stock_return_mean: float = 0.07
    stock_return_vol: float = 0.17
    bond_return_mean: float = 0.04
    bond_return_vol: float = 0.06
    cash_return_mean: float = 0.03
    cash_return_vol: float = 0.01
    stock_bond_corr: float = 0.10
    inflation_mean: float = 0.025
    inflation_vol: float = 0.01
    # Simulation
    method: Literal["parametric", "historical_bootstrap", "block_bootstrap"] = "block_bootstrap"
    block_size: int = 5
    n_paths: int = 5000
    random_seed: Optional[int] = 42
    # Withdrawal / spending
    withdrawal_strategy: Literal["fixed_real", "guardrails", "vpw"] = "fixed_real"
    withdrawal_order: List[AccountType] = [
        AccountType.TAXABLE,
        AccountType.TRADITIONAL,
        AccountType.ROTH,
    ]
    annual_spending: float = 60000.0
    spending_phases: Optional[Dict] = None
    # Tax
    state: str = "none"
    roth_conversion_strategy: Literal["none", "fill_to_bracket"] = "none"
    roth_conversion_ceiling_bracket: Optional[float] = None


class Household(BaseModel):
    schema_version: str = SCHEMA_VERSION
    persons: List[Person]
    accounts: List[Account]
    income_streams: List[IncomeStream]
    expenses: List[Expense]
    custom_assets: List[CustomAsset] = []
    filing_status: FilingStatus
    assumptions: Assumptions

    @model_validator(mode="after")
    def validate_household(self) -> "Household":
        if len(self.persons) == 0:
            raise ValueError("Household must have at least one person")
        person_names = {p.name for p in self.persons}
        for acct in self.accounts:
            if acct.owner not in person_names:
                raise ValueError(
                    f"Account '{acct.label}' owner '{acct.owner}' not in household"
                )
        for stream in self.income_streams:
            if stream.owner not in person_names:
                raise ValueError(
                    f"Income stream '{stream.label}' owner '{stream.owner}' not in household"
                )
        return self


class SimulationResult(BaseModel):
    """Output from the Monte Carlo engine."""
    years: List[int]
    p10: List[float]
    p25: List[float]
    p50: List[float]
    p75: List[float]
    p90: List[float]
    probability_of_success: float
    terminal_wealth_distribution: List[float]
    depletion_ages: List[float]
    median_taxes_per_year: List[float]
    median_income_by_source: Dict[str, List[float]]
    n_paths: int
    plan_horizon_year: int
    method: str
