"""Page 4: Assumptions / What-If sliders."""
from __future__ import annotations

import streamlit as st

from ui_utils import (
    init_session_state,
    mark_needs_resim,
    run_simulation_if_needed,
    save_download_button,
    show_disclaimer,
    format_currency,
    success_color,
)
from models import Assumptions, AccountType

st.set_page_config(page_title="Assumptions | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("🎚️ Assumptions & What-If")
st.markdown(
    "Adjust the assumptions behind your projection. "
    "Move the sliders to explore how your outcome changes — "
    "each change re-runs the simulation instantly."
)
st.markdown(
    "> **Note:** Returns are modeled as **nominal** (before inflation). "
    "Inflation is simulated separately and reduces your real purchasing power over time."
)

household = st.session_state.get("household")
if household is None:
    st.info("No scenario loaded. Go to the **Welcome** page to load or create one.")
    st.stop()

assumptions = household.assumptions

st.divider()
col_sliders, col_results = st.columns([1, 1], gap="large")

with col_sliders:
    st.subheader("Spending")
    new_spending = st.slider(
        "Annual spending in retirement ($)",
        min_value=20_000,
        max_value=300_000,
        value=int(assumptions.annual_spending),
        step=1_000,
        help="Target annual spending in today's dollars. Grows with inflation over time.",
    )

    withdrawal_strat = st.selectbox(
        "Withdrawal strategy",
        ["fixed_real", "guardrails", "vpw"],
        index=["fixed_real", "guardrails", "vpw"].index(assumptions.withdrawal_strategy),
        format_func=lambda x: {
            "fixed_real": "Fixed (inflation-adjusted)",
            "guardrails": "Guardrails (cut/raise with market)",
            "vpw": "Variable % of balance (VPW)",
        }[x],
        help=(
            "Fixed: spend the same real amount every year. "
            "Guardrails: cut spending in bad markets, increase in good ones — dramatically improves success odds. "
            "VPW: spend a rising % of remaining balance each year."
        ),
    )

    st.divider()
    st.subheader("Investment Returns (Nominal)")
    new_stock_mean = st.slider(
        "Stock return — average %/yr",
        min_value=2.0,
        max_value=14.0,
        value=round(assumptions.stock_return_mean * 100, 1),
        step=0.1,
        help="Long-run average annual stock return including dividends. Historical average ≈ 10% nominal.",
    )
    new_stock_vol = st.slider(
        "Stock volatility (std dev) %/yr",
        min_value=5.0,
        max_value=30.0,
        value=round(assumptions.stock_return_vol * 100, 1),
        step=0.1,
        help="Year-to-year variability. Higher volatility = more sequence-of-returns risk.",
    )
    new_bond_mean = st.slider(
        "Bond return — average %/yr",
        min_value=0.5,
        max_value=10.0,
        value=round(assumptions.bond_return_mean * 100, 1),
        step=0.1,
    )
    new_bond_vol = st.slider(
        "Bond volatility %/yr",
        min_value=1.0,
        max_value=15.0,
        value=round(assumptions.bond_return_vol * 100, 1),
        step=0.1,
    )
    new_inflation = st.slider(
        "Inflation — average %/yr",
        min_value=0.5,
        max_value=8.0,
        value=round(assumptions.inflation_mean * 100, 1),
        step=0.1,
        help="Annual inflation erodes purchasing power. Historical average ≈ 3%, recent higher.",
    )

    st.divider()
    st.subheader("Simulation Method")
    new_method = st.selectbox(
        "Return generation method",
        ["block_bootstrap", "historical_bootstrap", "parametric"],
        index=["block_bootstrap", "historical_bootstrap", "parametric"].index(assumptions.method),
        format_func=lambda x: {
            "block_bootstrap": "Block Bootstrap (default — most realistic)",
            "historical_bootstrap": "Historical Bootstrap",
            "parametric": "Parametric (normal — optimistic on tails)",
        }[x],
        help=(
            "Block Bootstrap samples multi-year stretches of real history, preserving "
            "bad-sequence clustering. Most honest about risk. Parametric is faster but "
            "underestimates tail risk by ~10-17 percentage points."
        ),
    )
    new_n_paths = st.select_slider(
        "Number of simulation paths",
        options=[500, 1000, 2000, 5000, 10000],
        value=assumptions.n_paths,
        help="More paths = more stable estimates, but slower. 5,000 is a good balance.",
    )

    st.divider()
    st.subheader("Roth Conversion Strategy")
    roth_strat = st.selectbox(
        "Conversion strategy",
        ["none", "fill_to_bracket"],
        index=["none", "fill_to_bracket"].index(assumptions.roth_conversion_strategy),
        format_func=lambda x: {
            "none": "No Roth conversions",
            "fill_to_bracket": "Fill to bracket ceiling",
        }[x],
        help=(
            "Converting Traditional to Roth in lower-income years can reduce future RMDs "
            "and lifetime taxes. 'Fill to bracket' converts just enough each year to fill "
            "up to a target bracket."
        ),
    )
    roth_bracket = None
    if roth_strat == "fill_to_bracket":
        bracket_options = {
            "10%": 0.10,
            "12%": 0.12,
            "22%": 0.22,
            "24%": 0.24,
        }
        roth_bracket_label = st.selectbox(
            "Fill up to bracket",
            list(bracket_options.keys()),
            index=list(bracket_options.values()).index(assumptions.roth_conversion_ceiling_bracket or 0.12),
        )
        roth_bracket = bracket_options[roth_bracket_label]

    st.divider()
    if st.button("🔄 Apply and re-run", type="primary"):
        new_assumptions = assumptions.model_copy(
            update={
                "annual_spending": float(new_spending),
                "withdrawal_strategy": withdrawal_strat,
                "stock_return_mean": new_stock_mean / 100,
                "stock_return_vol": new_stock_vol / 100,
                "bond_return_mean": new_bond_mean / 100,
                "bond_return_vol": new_bond_vol / 100,
                "inflation_mean": new_inflation / 100,
                "method": new_method,
                "n_paths": new_n_paths,
                "roth_conversion_strategy": roth_strat,
                "roth_conversion_ceiling_bracket": roth_bracket,
            }
        )
        new_hh = household.model_copy(update={"assumptions": new_assumptions})
        st.session_state["household"] = new_hh
        mark_needs_resim()
        st.rerun()

with col_results:
    st.subheader("Simulation Result")
    result = run_simulation_if_needed()
    if result is not None:
        prob = result.probability_of_success
        color = success_color(prob)
        median_terminal = sorted(result.terminal_wealth_distribution)[
            len(result.terminal_wealth_distribution) // 2
        ]
        st.metric("Probability of success", f"{prob:.0%}")
        st.metric("Median ending portfolio", format_currency(median_terminal))

        if prob < 0.75:
            st.warning(
                "Your plan has a higher chance of running short. "
                "Try reducing spending, delaying retirement, or adjusting your asset mix."
            )
        elif prob < 0.90:
            st.info("Your plan is solid but has some tail risk. Guardrails strategy can help.")
        else:
            st.success("Your plan looks strong across most simulated futures.")

        # Save scenario for comparison
        st.divider()
        scenario_name = st.text_input(
            "Name this scenario",
            value=f"Scenario {len(st.session_state.get('saved_scenarios', [])) + 1}",
        )
        if st.button("📌 Save for comparison"):
            saved = st.session_state.get("saved_scenarios", [])
            if len(saved) >= 3:
                st.warning("Maximum 3 scenarios for comparison. Remove one first.")
            else:
                saved.append(
                    {
                        "name": scenario_name,
                        "household": household.model_copy(deep=True),
                        "result": result,
                    }
                )
                st.session_state["saved_scenarios"] = saved
                st.success(f"Saved '{scenario_name}' for comparison!")

        if st.session_state.get("saved_scenarios"):
            st.caption(
                f"Saved: {', '.join(s['name'] for s in st.session_state['saved_scenarios'])}"
            )

show_disclaimer()
