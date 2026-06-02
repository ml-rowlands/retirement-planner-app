"""Shared UI utilities for the Streamlit app."""
from __future__ import annotations

import streamlit as st

from models import Household, Assumptions, AccountType, FilingStatus, Person
from storage.serialization import serialize_household, deserialize_household

DISCLAIMER = (
    "> *This tool produces estimates for educational and planning purposes only. "
    "It is not financial, tax, investment, or legal advice. Tax rules are modeled "
    "approximately and change over time; results depend entirely on the assumptions "
    "entered and actual future returns will differ. Consult a qualified financial "
    "planner and tax professional before making decisions.*"
)


def init_session_state():
    """Initialize all session state keys if not already set."""
    defaults = {
        "household": None,
        "simulation_result": None,
        "saved_scenarios": [],  # list of {"name": str, "household": Household}
        "needs_resim": False,
        "authenticated": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def check_auth():
    """Gate the app behind a shared passphrase if configured in st.secrets."""
    if st.session_state.get("authenticated"):
        return True
    try:
        password = st.secrets.get("app_password")
    except Exception:
        password = None

    if password is None:
        # No password set — open access (Community Cloud allowlist is the guard)
        st.session_state["authenticated"] = True
        return True

    if not st.session_state.get("authenticated"):
        st.title("Retirement Planner")
        st.info("This is a private tool. Please enter the access passphrase.")
        entered = st.text_input("Passphrase", type="password")
        if st.button("Enter"):
            if entered == password:
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("Incorrect passphrase. Please try again.")
        return False
    return True


def save_download_button(label: str = "Save scenario (.json)"):
    """Render a download button for the current scenario."""
    household = st.session_state.get("household")
    if household is None:
        st.info("No scenario loaded yet.")
        return
    json_str = serialize_household(household)
    st.download_button(
        label=label,
        data=json_str,
        file_name="retirement_scenario.json",
        mime="application/json",
        help="Downloads your scenario as a JSON file that you can reload later.",
    )


def load_upload_widget():
    """Render a file uploader and load the scenario if a file is provided."""
    uploaded = st.file_uploader(
        "Load scenario (.json)",
        type=["json"],
        help="Upload a previously saved scenario file.",
    )
    if uploaded is not None:
        try:
            json_str = uploaded.read().decode("utf-8")
            household, warnings = deserialize_household(json_str)
            st.session_state["household"] = household
            st.session_state["simulation_result"] = None
            st.session_state["needs_resim"] = True
            for w in warnings:
                st.warning(w)
            st.success("Scenario loaded successfully!")
        except ValueError as e:
            st.error(f"Could not load scenario:\n\n{e}")


def show_disclaimer():
    st.markdown("---")
    st.markdown(DISCLAIMER)


def mark_needs_resim():
    st.session_state["needs_resim"] = True
    st.session_state["simulation_result"] = None


def run_simulation_if_needed():
    """Run simulation if household exists and result is stale."""
    from core.engine import run_simulation
    household = st.session_state.get("household")
    if household is None:
        return None
    if st.session_state.get("simulation_result") is not None and not st.session_state.get("needs_resim"):
        return st.session_state["simulation_result"]
    with st.spinner("Running Monte Carlo simulation (5,000 paths)…"):
        result = run_simulation(household)
    st.session_state["simulation_result"] = result
    st.session_state["needs_resim"] = False
    return result


def success_color(prob: float) -> str:
    if prob >= 0.90:
        return "green"
    elif prob >= 0.75:
        return "orange"
    return "red"


def format_currency(v: float) -> str:
    if abs(v) >= 1_000_000:
        return f"${v/1_000_000:.1f}M"
    return f"${v:,.0f}"
