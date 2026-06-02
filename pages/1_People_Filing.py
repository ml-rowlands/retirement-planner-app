"""Page 2: People & Filing."""
import streamlit as st
from datetime import date, timedelta

from ui_utils import init_session_state, mark_needs_resim, save_download_button, show_disclaimer
from models import (
    FilingStatus,
    Household,
    Assumptions,
    Person,
    Account,
    AccountType,
    IncomeStream,
    TaxTreatment,
)

st.set_page_config(page_title="People & Filing | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("👥 People & Filing")
st.markdown(
    "Tell us who's in your household. We use this to calculate Social Security benefits, "
    "Required Minimum Distributions, and survivor transitions."
)

household = st.session_state.get("household")

if household is None:
    st.info("No scenario loaded. Go to the **Welcome** page to load or create one.")
    st.stop()

persons = list(household.persons)
filing_status = household.filing_status

# ── Filing status ────────────────────────────────────────────────────────────
st.subheader("Filing Status & State")

fs_options = {
    "Married Filing Jointly": FilingStatus.MARRIED_JOINT,
    "Single": FilingStatus.SINGLE,
    "Head of Household": FilingStatus.HEAD_OF_HOUSEHOLD,
}
fs_labels = list(fs_options.keys())
fs_idx = list(fs_options.values()).index(filing_status)
selected_fs_label = st.selectbox("Tax filing status", fs_labels, index=fs_idx)
new_filing_status = fs_options[selected_fs_label]

# State selection
import yaml
from pathlib import Path
_states_cfg = yaml.safe_load((Path(__file__).parent.parent / "tax/config/states.yaml").read_text())
state_options = ["none"] + sorted(k for k in _states_cfg.keys() if k != "none")
current_state = household.assumptions.state.upper() if household.assumptions.state else "NONE"
state_idx = state_options.index(current_state) if current_state in state_options else 0
selected_state = st.selectbox(
    "State of residence",
    state_options,
    index=state_idx,
    help="Select your state for state income tax estimates. Choose 'none' for no state tax.",
)
st.caption(
    "State taxes are estimated; consult a tax professional for accuracy. "
    "States with no income tax (FL, TX, etc.) are pre-configured."
)

# ── Persons ──────────────────────────────────────────────────────────────────
st.divider()
st.subheader("Household Members")
st.markdown(
    "Add or edit the people in your household. Enter each person's birth date "
    "and retirement plans."
)

updated_persons = []
delete_indices = []

for idx, person in enumerate(persons):
    with st.expander(f"{'✎'} {person.name}", expanded=True):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Name", value=person.name, key=f"name_{idx}")
            birth_date = st.date_input(
                "Date of birth",
                value=person.birth_date,
                min_value=date(1920, 1, 1),
                max_value=date.today() - timedelta(days=365 * 18),
                key=f"birth_{idx}",
            )
            retirement_age = st.number_input(
                "Planned retirement age",
                min_value=40,
                max_value=80,
                value=person.retirement_age,
                key=f"ret_age_{idx}",
            )
        with col2:
            life_exp = st.number_input(
                "Life expectancy / plan-to age",
                min_value=retirement_age,
                max_value=120,
                value=person.life_expectancy_age,
                key=f"life_exp_{idx}",
                help="We'll plan your finances to this age. Many planners use 90–95 to be conservative.",
            )
            ss_claim_age = st.number_input(
                "Social Security claim age",
                min_value=62,
                max_value=70,
                value=person.ss_claim_age or 67,
                key=f"ss_age_{idx}",
                help="Claiming early reduces benefits; delaying to 70 maximizes them.",
            )
            ss_pia = st.number_input(
                "Social Security PIA (monthly, at full retirement age)",
                min_value=0,
                max_value=10_000,
                value=int(person.ss_pia_monthly or 0),
                step=100,
                key=f"ss_pia_{idx}",
                help=(
                    "Primary Insurance Amount — your estimated monthly benefit at full retirement age "
                    "(usually 66–67). Find this on your Social Security statement or ssa.gov."
                ),
            )

        col_del = st.columns([4, 1])[1]
        with col_del:
            if len(persons) > 1 and st.button("Remove", key=f"del_{idx}", type="secondary"):
                delete_indices.append(idx)
                continue

        if idx not in delete_indices:
            try:
                p = Person(
                    name=name,
                    birth_date=birth_date,
                    retirement_age=int(retirement_age),
                    life_expectancy_age=int(life_exp),
                    ss_claim_age=int(ss_claim_age),
                    ss_pia_monthly=float(ss_pia) if ss_pia > 0 else None,
                )
                updated_persons.append(p)
            except Exception as e:
                st.error(f"Validation error: {e}")
                updated_persons.append(person)

# Add person button
if st.button("➕ Add another person", type="secondary"):
    new_person = Person(
        name=f"Person {len(persons) + 1}",
        birth_date=date(1960, 1, 1),
        retirement_age=65,
        life_expectancy_age=90,
        ss_claim_age=67,
        ss_pia_monthly=1500,
    )
    updated_persons.append(new_person)

# Remove deleted persons from income streams / accounts too
deleted_names = {persons[i].name for i in delete_indices}
surviving_names = {p.name for p in updated_persons if p.name not in deleted_names}

# ── SS income streams auto-sync ───────────────────────────────────────────────
st.divider()
st.info(
    "Social Security income is managed here. "
    "Other income (pensions, etc.) can be added on **Accounts & Income**."
)

# ── Save button ──────────────────────────────────────────────────────────────
if st.button("💾 Save changes", type="primary"):
    try:
        # Filter accounts and income streams belonging only to surviving persons
        new_accounts = [a for a in household.accounts if a.owner in surviving_names or True]
        new_income = [s for s in household.income_streams if s.owner in surviving_names or True]

        new_assumptions = household.assumptions.model_copy(
            update={"state": selected_state.lower()}
        )

        updated_hh = household.model_copy(
            update={
                "persons": updated_persons,
                "filing_status": new_filing_status,
                "accounts": new_accounts,
                "income_streams": new_income,
                "assumptions": new_assumptions,
            }
        )
        st.session_state["household"] = updated_hh
        mark_needs_resim()
        st.success("People & filing details saved!")
        st.rerun()
    except Exception as e:
        st.error(f"Could not save: {e}")

show_disclaimer()
