"""Page 8: Settings — save/load, advanced options."""
from __future__ import annotations

import streamlit as st

from ui_utils import (
    init_session_state,
    load_upload_widget,
    mark_needs_resim,
    save_download_button,
    show_disclaimer,
)
from models import Assumptions

st.set_page_config(page_title="Settings | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("⚙️ Settings")

household = st.session_state.get("household")

# ── Save / Load ────────────────────────────────────────────────────────────────
st.subheader("💾 Save & Load Your Scenario")
st.markdown(
    "Your financial data **never leaves your device** — it's stored only in the file you download. "
    "Save your scenario regularly to avoid losing changes, and load it back whenever you return."
)

col_save, col_load = st.columns(2)
with col_save:
    st.markdown("**Save scenario**")
    save_download_button("⬇ Download scenario (.json)")
    st.caption(
        "This file contains your complete financial picture. "
        "Keep it somewhere safe on your computer — it's yours."
    )

with col_load:
    st.markdown("**Load scenario**")
    load_upload_widget()
    st.caption("Upload a previously saved `.json` file to restore your scenario.")

# ── Advanced settings ─────────────────────────────────────────────────────────
if household is not None:
    st.divider()
    st.subheader("Advanced Simulation Settings")

    assumptions = household.assumptions

    with st.expander("Plan horizon & longevity"):
        st.markdown("Edit life expectancy on the **People & Filing** page for each person.")
        st.markdown(f"**Current plan horizon:** {max(p.birth_year + p.life_expectancy_age for p in household.persons)}")

    with st.expander("Random seed"):
        seed = st.number_input(
            "Random seed",
            min_value=0,
            max_value=99999,
            value=assumptions.random_seed or 42,
            help="A fixed seed means the same random scenarios each time — useful for comparing. Change it to get a fresh draw.",
        )
        if st.button("Re-roll randomness (new seed)", key="reseed"):
            import random
            new_seed = random.randint(0, 99999)
            new_assum = assumptions.model_copy(update={"random_seed": new_seed})
            new_hh = household.model_copy(update={"assumptions": new_assum})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success(f"New seed: {new_seed}")
            st.rerun()
        elif st.button("Save seed", key="save_seed"):
            new_assum = assumptions.model_copy(update={"random_seed": int(seed)})
            new_hh = household.model_copy(update={"assumptions": new_assum})
            st.session_state["household"] = new_hh
            mark_needs_resim()
            st.success("Seed saved.")

    with st.expander("State effective tax rate override"):
        st.markdown(
            "If your state isn't in our list, or you prefer to use your own effective rate, "
            "enter it here. This overrides the state tax model entirely."
        )
        st.markdown(f"**Current state:** {assumptions.state.upper()}")
        # Note: state_effective_rate_override is on the tax orchestrator; store in assumptions.state
        # For now, direct the user to People & Filing to change state
        st.info("Change your state on the **People & Filing** page.")

    with st.expander("Spending phases (go-go / slow-go / no-go)"):
        st.markdown(
            "Many retirees spend more in their active early years and less later. "
            "You can model three phases of spending."
        )
        current_phases = assumptions.spending_phases or {}

        enable_phases = st.checkbox("Enable spending phases", value=bool(current_phases))
        if enable_phases:
            c1, c2, c3 = st.columns(3)
            with c1:
                st.markdown("**Go-go years** (active)")
                gg_end = st.number_input("End at age", value=int(current_phases.get("go_go", {}).get("end_age", 75)), key="gg_end")
                gg_mult = st.number_input("Spending multiplier", value=float(current_phases.get("go_go", {}).get("multiplier", 1.0)), min_value=0.5, max_value=2.0, step=0.05, key="gg_mult")
            with c2:
                st.markdown("**Slow-go years**")
                sg_end = st.number_input("End at age", value=int(current_phases.get("slow_go", {}).get("end_age", 85)), key="sg_end")
                sg_mult = st.number_input("Spending multiplier", value=float(current_phases.get("slow_go", {}).get("multiplier", 0.8)), min_value=0.3, max_value=1.5, step=0.05, key="sg_mult")
            with c3:
                st.markdown("**No-go years** (care/home)")
                ng_mult = st.number_input("Spending multiplier", value=float(current_phases.get("no_go", {}).get("multiplier", 0.6)), min_value=0.2, max_value=1.5, step=0.05, key="ng_mult")

            if st.button("Save spending phases"):
                phases = {
                    "go_go": {"end_age": int(gg_end), "multiplier": float(gg_mult)},
                    "slow_go": {"end_age": int(sg_end), "multiplier": float(sg_mult)},
                    "no_go": {"multiplier": float(ng_mult)},
                }
                new_assum = assumptions.model_copy(update={"spending_phases": phases})
                new_hh = household.model_copy(update={"assumptions": new_assum})
                st.session_state["household"] = new_hh
                mark_needs_resim()
                st.success("Spending phases saved!")
        else:
            if current_phases:
                if st.button("Clear spending phases"):
                    new_assum = assumptions.model_copy(update={"spending_phases": None})
                    new_hh = household.model_copy(update={"assumptions": new_assum})
                    st.session_state["household"] = new_hh
                    mark_needs_resim()
                    st.success("Phases cleared.")

# ── About ─────────────────────────────────────────────────────────────────────
st.divider()
st.subheader("About this app")
st.markdown(
    "This retirement planner was built for personal planning purposes. "
    "It uses Monte Carlo simulation with historical market return data (1928–2024), "
    "a detailed federal tax model (2026 brackets, OBBBA senior deduction, RMDs, "
    "Social Security taxation).\n\n"
    "**Your data:** Nothing you enter is stored on any server. Your scenario lives "
    "in the downloaded `.json` file on your own device.\n\n"
    "**Tax year:** Tax parameters are for 2026. Update annually by editing `tax/config/2026.yaml`."
)

show_disclaimer()
