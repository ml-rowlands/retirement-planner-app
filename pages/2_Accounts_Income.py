"""Page 3: Accounts & Income."""
from __future__ import annotations

import uuid
from datetime import date

import streamlit as st

from ui_utils import init_session_state, mark_needs_resim, save_download_button, show_disclaimer
from models import (
    Account,
    AccountType,
    CustomAsset,
    Expense,
    Household,
    IncomeStream,
    IncomeType,
    TaxTreatment,
)

st.set_page_config(page_title="Accounts & Income | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("💰 Accounts & Income")
st.markdown(
    "Add all your savings accounts, income sources, and expenses. "
    "The more complete your picture, the better the projections."
)

household = st.session_state.get("household")
if household is None:
    st.info("No scenario loaded. Go to the **Welcome** page to load or create one.")
    st.stop()

person_names = [p.name for p in household.persons]

ACCOUNT_TYPE_LABELS = {
    "taxable_brokerage": "Taxable Brokerage",
    "traditional": "Traditional IRA / 401(k) / 403(b)",
    "roth": "Roth IRA / Roth 401(k)",
    "hsa": "Health Savings Account (HSA)",
    "hysa": "High-Yield Savings Account",
    "cash": "Cash / Checking",
}
INCOME_TYPE_LABELS = {
    "pension": "Pension",
    "social_security": "Social Security",
    "annuity": "Annuity",
    "rental": "Rental Income",
    "part_time": "Part-time Work",
    "other": "Other Income",
}
TAX_LABELS = {
    "ordinary": "Ordinary income",
    "capital_gains": "Long-term capital gains",
    "tax_free": "Tax-free (Roth, muni, etc.)",
    "ss_rules": "Social Security (special rules)",
}

tabs = st.tabs(["🏦 Accounts", "💵 Income Streams", "🏠 Custom Assets", "🧾 Expenses"])

# ── ACCOUNTS ─────────────────────────────────────────────────────────────────
with tabs[0]:
    st.subheader("Savings & Investment Accounts")
    st.markdown("Add every account you have: IRAs, 401(k)s, brokerage accounts, and savings.")

    accounts = list(household.accounts)
    updated_accounts: list[Account] = []
    remove_ids: set[str] = set()

    for acct in accounts:
        with st.expander(f"{acct.label} — {ACCOUNT_TYPE_LABELS.get(acct.type.value, acct.type.value)}", expanded=False):
            col1, col2, col3 = st.columns(3)
            with col1:
                label = st.text_input("Account name", value=acct.label, key=f"al_{acct.id}")
                owner = st.selectbox("Owner", person_names, index=person_names.index(acct.owner) if acct.owner in person_names else 0, key=f"ao_{acct.id}")
                acct_type_val = st.selectbox(
                    "Account type",
                    list(ACCOUNT_TYPE_LABELS.keys()),
                    index=list(ACCOUNT_TYPE_LABELS.keys()).index(acct.type.value),
                    format_func=lambda x: ACCOUNT_TYPE_LABELS[x],
                    key=f"at_{acct.id}",
                )
            with col2:
                balance = st.number_input("Current balance ($)", min_value=0, value=int(acct.balance), step=1000, key=f"ab_{acct.id}")
                cost_basis = None
                if acct_type_val == "taxable_brokerage":
                    cost_basis = st.number_input(
                        "Cost basis ($)",
                        min_value=0,
                        value=int(acct.cost_basis or 0),
                        step=1000,
                        key=f"acb_{acct.id}",
                        help="What you originally paid for these investments. Used to calculate capital gains.",
                    )
            with col3:
                stocks = st.slider("% Stocks", 0, 100, int(acct.alloc_stocks * 100), key=f"as_{acct.id}")
                bonds = st.slider("% Bonds", 0, 100 - stocks, int(min(acct.alloc_bonds * 100, 100 - stocks)), key=f"ab2_{acct.id}")
                cash = 100 - stocks - bonds
                st.caption(f"Cash: {cash}%")

            if st.button("🗑 Remove account", key=f"rem_{acct.id}", type="secondary"):
                remove_ids.add(acct.id)
            else:
                try:
                    new_acct = Account(
                        id=acct.id,
                        label=label,
                        owner=owner,
                        type=AccountType(acct_type_val),
                        balance=float(balance),
                        cost_basis=float(cost_basis) if cost_basis is not None else None,
                        alloc_stocks=stocks / 100,
                        alloc_bonds=bonds / 100,
                        alloc_cash=cash / 100,
                    )
                    updated_accounts.append(new_acct)
                except Exception as e:
                    st.error(f"Validation error: {e}")
                    updated_accounts.append(acct)

    # Remove deleted
    updated_accounts = [a for a in updated_accounts if a.id not in remove_ids]

    st.divider()
    st.subheader("Add a new account")
    with st.form("add_account_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            new_label = st.text_input("Account name", placeholder="e.g., Fidelity 401(k)")
            new_owner = st.selectbox("Owner", person_names)
            new_type = st.selectbox("Account type", list(ACCOUNT_TYPE_LABELS.keys()), format_func=lambda x: ACCOUNT_TYPE_LABELS[x])
        with c2:
            new_balance = st.number_input("Current balance ($)", min_value=0, step=1000)
            new_basis = st.number_input("Cost basis ($, taxable only)", min_value=0, step=1000)
        with c3:
            new_stocks = st.slider("% Stocks", 0, 100, 60)
            new_bonds = st.slider("% Bonds", 0, 100 - new_stocks, 30)
            new_cash = 100 - new_stocks - new_bonds
            st.caption(f"Cash: {new_cash}%")

        if st.form_submit_button("Add account", type="primary"):
            if not new_label:
                st.error("Please enter an account name.")
            else:
                try:
                    acct = Account(
                        id=f"acct_{uuid.uuid4().hex[:8]}",
                        label=new_label,
                        owner=new_owner,
                        type=AccountType(new_type),
                        balance=float(new_balance),
                        cost_basis=float(new_basis) if new_type == "taxable_brokerage" else None,
                        alloc_stocks=new_stocks / 100,
                        alloc_bonds=new_bonds / 100,
                        alloc_cash=new_cash / 100,
                    )
                    updated_accounts.append(acct)
                    new_hh = household.model_copy(update={"accounts": updated_accounts})
                    st.session_state["household"] = new_hh
                    mark_needs_resim()
                    st.success(f"Added account '{new_label}'!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    if st.button("💾 Save account changes", type="primary", key="save_accounts"):
        try:
            new_hh = household.model_copy(update={"accounts": updated_accounts})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success("Accounts saved!")
        except Exception as e:
            st.error(f"Could not save: {e}")

# ── INCOME STREAMS ────────────────────────────────────────────────────────────
with tabs[1]:
    st.subheader("Income Streams")
    st.markdown(
        "Add pension payments, Social Security, annuities, rental income, or part-time work. "
        "Social Security is already set up on the People page if you entered your PIA."
    )

    income_streams = list(household.income_streams)
    updated_streams: list[IncomeStream] = []
    remove_stream_ids: set[str] = set()

    for stream in income_streams:
        with st.expander(f"{stream.label} ({INCOME_TYPE_LABELS.get(stream.type.value, stream.type.value)})", expanded=False):
            c1, c2, c3 = st.columns(3)
            with c1:
                slabel = st.text_input("Label", value=stream.label, key=f"sl_{stream.id}")
                sowner = st.selectbox("Owner", person_names, index=person_names.index(stream.owner) if stream.owner in person_names else 0, key=f"so_{stream.id}")
                stype = st.selectbox("Income type", list(INCOME_TYPE_LABELS.keys()), index=list(INCOME_TYPE_LABELS.keys()).index(stream.type.value), format_func=lambda x: INCOME_TYPE_LABELS[x], key=f"st_{stream.id}")
            with c2:
                samount = st.number_input("Annual amount ($)", min_value=0, value=int(stream.annual_amount), step=1000, key=f"sa_{stream.id}")
                sstart = st.number_input("Start age", min_value=50, max_value=100, value=stream.start_age or 65, key=f"ss_{stream.id}")
                send = st.number_input("End age (0 = lifetime)", min_value=0, max_value=120, value=stream.end_age or 0, key=f"se_{stream.id}")
            with c3:
                scola = st.number_input("COLA %/yr", min_value=0.0, max_value=10.0, value=stream.cola * 100, step=0.1, key=f"sc_{stream.id}")
                stax = st.selectbox("Tax treatment", list(TAX_LABELS.keys()), index=list(TAX_LABELS.keys()).index(stream.tax_treatment.value), format_func=lambda x: TAX_LABELS[x], key=f"stx_{stream.id}")
                ssurvivor = st.number_input("Survivor % (pension only)", min_value=0, max_value=100, value=int((stream.survivor_fraction or 0) * 100), key=f"ssuv_{stream.id}")

            if st.button("🗑 Remove", key=f"rems_{stream.id}", type="secondary"):
                remove_stream_ids.add(stream.id)
            else:
                try:
                    ns = IncomeStream(
                        id=stream.id,
                        label=slabel,
                        owner=sowner,
                        type=IncomeType(stype),
                        annual_amount=float(samount),
                        start_age=int(sstart),
                        end_age=int(send) if send > 0 else None,
                        cola=scola / 100,
                        tax_treatment=TaxTreatment(stax),
                        survivor_fraction=ssurvivor / 100 if ssurvivor > 0 else None,
                    )
                    updated_streams.append(ns)
                except Exception as e:
                    st.error(f"Validation error: {e}")
                    updated_streams.append(stream)

    updated_streams = [s for s in updated_streams if s.id not in remove_stream_ids]

    st.divider()
    st.subheader("Add income source")
    with st.form("add_income_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            ni_label = st.text_input("Label", placeholder="e.g., IBM Pension")
            ni_owner = st.selectbox("Owner", person_names)
            ni_type = st.selectbox("Type", list(INCOME_TYPE_LABELS.keys()), format_func=lambda x: INCOME_TYPE_LABELS[x])
        with c2:
            ni_amount = st.number_input("Annual amount ($)", min_value=0, step=1000)
            ni_start = st.number_input("Start age", min_value=50, max_value=100, value=65)
            ni_end = st.number_input("End age (0 = lifetime)", min_value=0, max_value=120, value=0)
        with c3:
            ni_cola = st.number_input("COLA %/yr", min_value=0.0, max_value=10.0, step=0.1)
            ni_tax = st.selectbox("Tax treatment", list(TAX_LABELS.keys()), format_func=lambda x: TAX_LABELS[x])
            ni_survivor = st.number_input("Survivor %", min_value=0, max_value=100, value=0)

        if st.form_submit_button("Add income", type="primary"):
            if not ni_label:
                st.error("Please enter a label.")
            else:
                try:
                    ns = IncomeStream(
                        id=f"inc_{uuid.uuid4().hex[:8]}",
                        label=ni_label,
                        owner=ni_owner,
                        type=IncomeType(ni_type),
                        annual_amount=float(ni_amount),
                        start_age=int(ni_start),
                        end_age=int(ni_end) if ni_end > 0 else None,
                        cola=ni_cola / 100,
                        tax_treatment=TaxTreatment(ni_tax),
                        survivor_fraction=ni_survivor / 100 if ni_survivor > 0 else None,
                    )
                    updated_streams.append(ns)
                    new_hh = household.model_copy(update={"income_streams": updated_streams})
                    st.session_state["household"] = new_hh
                    mark_needs_resim()
                    st.success(f"Added '{ni_label}'!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    if st.button("💾 Save income changes", type="primary", key="save_income"):
        try:
            new_hh = household.model_copy(update={"income_streams": updated_streams})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success("Income streams saved!")
        except Exception as e:
            st.error(f"Could not save: {e}")

# ── CUSTOM ASSETS ─────────────────────────────────────────────────────────────
with tabs[2]:
    st.subheader("Custom Assets")
    st.markdown(
        "Add any asset that doesn't fit a standard account — a rental property, business interest, "
        "vacation home, or other investment. You can specify annual cashflow and a planned sale year."
    )

    custom_assets = list(household.custom_assets)
    updated_customs: list[CustomAsset] = []
    remove_custom_ids: set[str] = set()

    for ca in custom_assets:
        with st.expander(f"{ca.label}", expanded=False):
            c1, c2, c3 = st.columns(3)
            with c1:
                ca_label = st.text_input("Label", value=ca.label, key=f"cal_{ca.id}")
                ca_value = st.number_input("Current value ($)", min_value=0, value=int(ca.current_value), step=1000, key=f"cav_{ca.id}")
                ca_basis = st.number_input("Cost basis ($)", min_value=0, value=int(ca.cost_basis or ca.current_value), step=1000, key=f"cab_{ca.id}")
            with c2:
                ca_growth = st.number_input("Annual appreciation %", min_value=-10.0, max_value=20.0, value=ca.growth_rate * 100, step=0.1, key=f"cag_{ca.id}")
                ca_cashflow = st.number_input("Annual net cashflow ($)", value=int(ca.annual_cashflow), step=1000, key=f"cac_{ca.id}", help="Positive = income, negative = net cost")
                ca_tax = st.selectbox("Cashflow tax treatment", list(TAX_LABELS.keys()), index=list(TAX_LABELS.keys()).index(ca.cashflow_tax_treatment.value), format_func=lambda x: TAX_LABELS[x], key=f"cat_{ca.id}")
            with c3:
                ca_liq_year = st.number_input("Planned sale year (0 = never)", min_value=0, max_value=2100, value=ca.liquidation_year or 0, key=f"caly_{ca.id}")
                ca_notes = st.text_area("Notes", value=ca.notes or "", key=f"can_{ca.id}")

            if st.button("🗑 Remove", key=f"remca_{ca.id}", type="secondary"):
                remove_custom_ids.add(ca.id)
            else:
                try:
                    nc = CustomAsset(
                        id=ca.id,
                        label=ca_label,
                        current_value=float(ca_value),
                        growth_rate=ca_growth / 100,
                        cost_basis=float(ca_basis),
                        annual_cashflow=float(ca_cashflow),
                        cashflow_tax_treatment=TaxTreatment(ca_tax),
                        liquidation_year=int(ca_liq_year) if ca_liq_year > 0 else None,
                        notes=ca_notes or None,
                    )
                    updated_customs.append(nc)
                except Exception as e:
                    st.error(f"Validation error: {e}")
                    updated_customs.append(ca)

    updated_customs = [c for c in updated_customs if c.id not in remove_custom_ids]

    st.divider()
    st.subheader("Add custom asset")
    with st.form("add_custom_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            nca_label = st.text_input("Label", placeholder="e.g., Rental Condo")
            nca_value = st.number_input("Current value ($)", min_value=0, step=10000)
            nca_basis = st.number_input("Cost basis ($)", min_value=0, step=10000)
        with c2:
            nca_growth = st.number_input("Annual appreciation %", min_value=-10.0, max_value=20.0, step=0.5, value=3.0)
            nca_cashflow = st.number_input("Annual net cashflow ($)", step=1000)
            nca_tax = st.selectbox("Cashflow tax treatment", list(TAX_LABELS.keys()), format_func=lambda x: TAX_LABELS[x])
        with c3:
            nca_liq = st.number_input("Planned sale year (0 = never)", min_value=0, max_value=2100, value=0)
            nca_notes = st.text_area("Notes")

        if st.form_submit_button("Add custom asset", type="primary"):
            if not nca_label:
                st.error("Please enter a label.")
            else:
                try:
                    nc = CustomAsset(
                        id=f"ca_{uuid.uuid4().hex[:8]}",
                        label=nca_label,
                        current_value=float(nca_value),
                        growth_rate=nca_growth / 100,
                        cost_basis=float(nca_basis),
                        annual_cashflow=float(nca_cashflow),
                        cashflow_tax_treatment=TaxTreatment(nca_tax),
                        liquidation_year=int(nca_liq) if nca_liq > 0 else None,
                        notes=nca_notes or None,
                    )
                    updated_customs.append(nc)
                    new_hh = household.model_copy(update={"custom_assets": updated_customs})
                    st.session_state["household"] = new_hh
                    mark_needs_resim()
                    st.success(f"Added '{nca_label}'!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    if st.button("💾 Save custom asset changes", type="primary", key="save_custom"):
        try:
            new_hh = household.model_copy(update={"custom_assets": updated_customs})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success("Custom assets saved!")
        except Exception as e:
            st.error(f"Could not save: {e}")

# ── EXPENSES ──────────────────────────────────────────────────────────────────
with tabs[3]:
    st.subheader("Expenses")
    st.markdown(
        "Add recurring expenses (travel, healthcare) or one-time big-ticket items "
        "(new car, home repairs). Your baseline spending is set in **Assumptions**."
    )

    expenses = list(household.expenses)
    updated_expenses: list[Expense] = []
    remove_exp_ids: set[str] = set()

    for exp in expenses:
        with st.expander(f"{exp.label} — ${exp.annual_amount:,.0f}/yr", expanded=False):
            c1, c2, c3 = st.columns(3)
            with c1:
                exp_label = st.text_input("Label", value=exp.label, key=f"exl_{exp.id}")
                exp_amount = st.number_input("Amount ($)", min_value=0, value=int(exp.annual_amount), step=500, key=f"exa_{exp.id}")
            with c2:
                exp_start = st.number_input("Start year (0 = now)", min_value=0, max_value=2100, value=exp.start_year or 0, key=f"exs_{exp.id}")
                exp_end = st.number_input("End year (0 = ongoing)", min_value=0, max_value=2100, value=exp.end_year or 0, key=f"exe_{exp.id}")
            with c3:
                exp_infl = st.checkbox("Inflation-adjusted?", value=exp.inflation_adjusted, key=f"exi_{exp.id}")
                exp_one = st.checkbox("One-time expense?", value=exp.is_one_time, key=f"exo_{exp.id}")

            if st.button("🗑 Remove", key=f"remex_{exp.id}", type="secondary"):
                remove_exp_ids.add(exp.id)
            else:
                try:
                    ne = Expense(
                        id=exp.id,
                        label=exp_label,
                        annual_amount=float(exp_amount),
                        start_year=int(exp_start) if exp_start > 0 else None,
                        end_year=int(exp_end) if exp_end > 0 else None,
                        inflation_adjusted=exp_infl,
                        is_one_time=exp_one,
                    )
                    updated_expenses.append(ne)
                except Exception as e:
                    st.error(f"Validation error: {e}")
                    updated_expenses.append(exp)

    updated_expenses = [e for e in updated_expenses if e.id not in remove_exp_ids]

    st.divider()
    st.subheader("Add expense")
    with st.form("add_expense_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            nexp_label = st.text_input("Label", placeholder="e.g., Europe trip")
            nexp_amount = st.number_input("Amount ($)", min_value=0, step=500)
        with c2:
            nexp_start = st.number_input("Start year (0 = now)", min_value=0, max_value=2100, value=0)
            nexp_end = st.number_input("End year (0 = ongoing)", min_value=0, max_value=2100, value=0)
        with c3:
            nexp_infl = st.checkbox("Inflation-adjusted?", value=True)
            nexp_one = st.checkbox("One-time expense?", value=False)

        if st.form_submit_button("Add expense", type="primary"):
            if not nexp_label:
                st.error("Please enter a label.")
            else:
                try:
                    ne = Expense(
                        id=f"exp_{uuid.uuid4().hex[:8]}",
                        label=nexp_label,
                        annual_amount=float(nexp_amount),
                        start_year=int(nexp_start) if nexp_start > 0 else None,
                        end_year=int(nexp_end) if nexp_end > 0 else None,
                        inflation_adjusted=nexp_infl,
                        is_one_time=nexp_one,
                    )
                    updated_expenses.append(ne)
                    new_hh = household.model_copy(update={"expenses": updated_expenses})
                    st.session_state["household"] = new_hh
                    mark_needs_resim()
                    st.success(f"Added expense '{nexp_label}'!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    if st.button("💾 Save expense changes", type="primary", key="save_expenses"):
        try:
            new_hh = household.model_copy(update={"expenses": updated_expenses})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success("Expenses saved!")
        except Exception as e:
            st.error(f"Could not save: {e}")

show_disclaimer()
