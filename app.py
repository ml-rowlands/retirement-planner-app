"""Main Streamlit entry point — Welcome / Overview page."""
import streamlit as st

from ui_utils import (
    check_auth,
    format_currency,
    init_session_state,
    load_upload_widget,
    mark_needs_resim,
    run_simulation_if_needed,
    save_download_button,
    show_disclaimer,
    success_color,
    DISCLAIMER,
)
from models import (
    Household,
    Assumptions,
    Account,
    AccountType,
    FilingStatus,
    IncomeStream,
    IncomeType,
    Person,
    Expense,
    TaxTreatment,
)
from datetime import date

st.set_page_config(
    page_title="Retirement Planner",
    page_icon="🏡",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_session_state()

if not check_auth():
    st.stop()

# ── Sidebar global save/load ─────────────────────────────────────────────────
with st.sidebar:
    st.title("Retirement Planner")
    st.markdown("Your personal, private retirement projection tool.")
    st.divider()
    save_download_button("💾 Save scenario")
    st.divider()
    st.caption("Your data stays on your device. Nothing is stored on any server.")

# ── Main content ─────────────────────────────────────────────────────────────
st.title("Welcome to Your Retirement Planner")
st.markdown(
    "This tool helps you see realistic projections of your retirement savings "
    "using **Monte Carlo simulation** — running thousands of possible futures "
    "to estimate how likely your money is to last."
)

col_load, col_fresh = st.columns(2)

with col_load:
    st.subheader("Load a saved scenario")
    load_upload_widget()

with col_fresh:
    st.subheader("Start fresh")
    st.markdown(
        "Create a simple starting scenario. You can fill in your real "
        "details on the **People & Filing** and **Accounts & Income** pages."
    )
    if st.button("Create example scenario", type="primary"):
        _today = date.today()
        _p1 = Person(
            name="Person 1",
            birth_date=date(1959, 6, 1),
            retirement_age=65,
            life_expectancy_age=90,
            ss_claim_age=67,
            ss_pia_monthly=2000,
        )
        _p2 = Person(
            name="Person 2",
            birth_date=date(1961, 3, 15),
            retirement_age=65,
            life_expectancy_age=90,
            ss_claim_age=67,
            ss_pia_monthly=1500,
        )
        _accounts = [
            Account(
                id="trad_401k_1",
                label="401(k) – Person 1",
                owner="Person 1",
                type=AccountType.TRADITIONAL,
                balance=400_000,
                alloc_stocks=0.6,
                alloc_bonds=0.35,
                alloc_cash=0.05,
            ),
            Account(
                id="roth_ira_1",
                label="Roth IRA – Person 1",
                owner="Person 1",
                type=AccountType.ROTH,
                balance=80_000,
                alloc_stocks=0.7,
                alloc_bonds=0.25,
                alloc_cash=0.05,
            ),
            Account(
                id="trad_401k_2",
                label="401(k) – Person 2",
                owner="Person 2",
                type=AccountType.TRADITIONAL,
                balance=250_000,
                alloc_stocks=0.6,
                alloc_bonds=0.35,
                alloc_cash=0.05,
            ),
            Account(
                id="taxable_brokerage",
                label="Joint Brokerage",
                owner="Person 1",
                type=AccountType.TAXABLE,
                balance=150_000,
                cost_basis=90_000,
                alloc_stocks=0.5,
                alloc_bonds=0.4,
                alloc_cash=0.1,
            ),
        ]
        _income = [
            IncomeStream(
                id="ss_p1",
                label="Social Security – Person 1",
                owner="Person 1",
                type=IncomeType.SOCIAL_SECURITY,
                annual_amount=2000 * 12,
                start_age=67,
                tax_treatment=TaxTreatment.SS_RULES,
                cola=0.0,
            ),
            IncomeStream(
                id="ss_p2",
                label="Social Security – Person 2",
                owner="Person 2",
                type=IncomeType.SOCIAL_SECURITY,
                annual_amount=1500 * 12,
                start_age=67,
                tax_treatment=TaxTreatment.SS_RULES,
                cola=0.0,
            ),
        ]
        _assumptions = Assumptions(
            annual_spending=72_000,
            state="none",
        )
        hh = Household(
            persons=[_p1, _p2],
            accounts=_accounts,
            income_streams=_income,
            expenses=[],
            filing_status=FilingStatus.MARRIED_JOINT,
            assumptions=_assumptions,
        )
        st.session_state["household"] = hh
        mark_needs_resim()
        st.success("Example scenario created! Navigate to the pages on the left to fill in your details.")
        st.rerun()

# ── Results overview ─────────────────────────────────────────────────────────
household = st.session_state.get("household")
if household is not None:
    st.divider()
    st.subheader("Your scenario at a glance")

    result = run_simulation_if_needed()

    if result is not None:
        prob = result.probability_of_success
        color = success_color(prob)
        med_terminal = sorted(result.terminal_wealth_distribution)[len(result.terminal_wealth_distribution) // 2]

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Probability of success", f"{prob:.0%}")
            st.markdown(f"*In {prob:.0%} of simulated futures, your savings lasted to plan horizon.*")
        with col2:
            st.metric("Median portfolio at end", format_currency(med_terminal))
            st.markdown("*Middle outcome — half of futures end above this, half below.*")
        with col3:
            n_people = len(household.persons)
            horizon = result.plan_horizon_year
            st.metric("Plan horizon", str(horizon))
            st.markdown(f"*Based on life expectancy ages for your {n_people} {'person' if n_people == 1 else 'people'}.*")

        if prob < 0.75:
            st.warning(
                f"⚠️ Your current plan succeeds in {prob:.0%} of scenarios. "
                "Try the **Assumptions / What-If** page to explore adjustments."
            )
        elif prob >= 0.90:
            st.success(
                f"✅ Your current plan looks strong — {prob:.0%} probability of success. "
                "See the **Results** page for a full breakdown."
            )

    st.divider()
    st.markdown("**Navigate using the sidebar to:**")
    st.markdown(
        "- 👥 **People & Filing** — enter names, ages, Social Security details\n"
        "- 💰 **Accounts & Income** — add accounts, pensions, and expenses\n"
        "- 🎚️ **Assumptions / What-If** — adjust returns, inflation, spending\n"
        "- 📊 **Results** — full fan chart, income breakdown, taxes\n"
        "- 🆚 **Compare Scenarios** — side-by-side scenario analysis\n"
        "- ⚙️ **Settings** — save/load your scenario"
    )

show_disclaimer()
