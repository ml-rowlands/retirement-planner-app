"""Page 6: Compare Scenarios side by side."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from ui_utils import (
    format_currency,
    init_session_state,
    save_download_button,
    show_disclaimer,
    success_color,
)

st.set_page_config(page_title="Compare Scenarios | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("🆚 Compare Scenarios")
st.markdown(
    "Compare up to 3 saved scenarios side by side. "
    "Save scenarios on the **Assumptions / What-If** page."
)

saved = st.session_state.get("saved_scenarios", [])

if not saved:
    st.info(
        "No scenarios saved yet. Go to **Assumptions / What-If**, adjust the sliders, "
        "and click **Save for comparison**."
    )
    st.stop()

# ── Summary table ─────────────────────────────────────────────────────────────
st.subheader("At a glance")
cols = st.columns(len(saved))
for i, scenario in enumerate(saved):
    result = scenario["result"]
    name = scenario["name"]
    hh = scenario["household"]
    terminal = sorted(result.terminal_wealth_distribution)
    med_terminal = terminal[len(terminal) // 2]
    prob = result.probability_of_success
    color = success_color(prob)
    assumptions = hh.assumptions

    with cols[i]:
        st.markdown(f"### {name}")
        st.metric("Probability of success", f"{prob:.0%}")
        st.metric("Median ending balance", format_currency(med_terminal))
        st.metric("Annual spending", format_currency(assumptions.annual_spending))
        st.metric(
            "Avg stock return",
            f"{assumptions.stock_return_mean:.1%}",
        )
        st.metric("Method", assumptions.method.replace("_", " ").title())
        # Download this scenario
        from storage.serialization import serialize_household
        json_str = serialize_household(hh)
        st.download_button(
            f"⬇ Download '{name}'",
            data=json_str,
            file_name=f"{name.replace(' ', '_')}.json",
            mime="application/json",
            key=f"dl_scenario_{i}",
        )
        if st.button(f"🗑 Remove '{name}'", key=f"rem_scenario_{i}"):
            saved.pop(i)
            st.session_state["saved_scenarios"] = saved
            st.rerun()

# ── Fan chart overlay ──────────────────────────────────────────────────────────
if len(saved) >= 2:
    st.divider()
    st.subheader("Median portfolio value overlay")
    st.caption("Median (50th percentile) portfolio value across all scenarios.")

    COLORS = ["#2E86AB", "#A23B72", "#F18F01"]
    fig = go.Figure()
    for i, scenario in enumerate(saved):
        result = scenario["result"]
        color = COLORS[i % len(COLORS)]
        fig.add_trace(go.Scatter(
            x=result.years,
            y=result.p50,
            name=f"{scenario['name']} (median)",
            mode="lines",
            line=dict(width=2.5, color=color),
        ))
        # Light shaded P25–P75 band
        fig.add_trace(go.Scatter(
            x=result.years,
            y=result.p75,
            mode="lines",
            line=dict(width=0),
            showlegend=False,
        ))
        fig.add_trace(go.Scatter(
            x=result.years,
            y=result.p25,
            mode="lines",
            line=dict(width=0),
            fill="tonexty",
            fillcolor=color.replace("#", "rgba(") + ",0.12)" if color.startswith("#") else f"rgba(100,100,200,0.1)",
            showlegend=False,
            name=f"{scenario['name']} P25–P75",
        ))

    fig.update_layout(
        xaxis_title="Year",
        yaxis_title="Portfolio value ($)",
        yaxis_tickformat="$,.0f",
        hovermode="x unified",
        height=450,
        paper_bgcolor="white",
        plot_bgcolor="#FAFAFA",
    )
    st.plotly_chart(fig, use_container_width=True)

    # Success probability bar chart
    st.divider()
    st.subheader("Success probability comparison")
    fig_bar = go.Figure()
    names = [s["name"] for s in saved]
    probs = [s["result"].probability_of_success for s in saved]
    fig_bar.add_trace(go.Bar(
        x=names,
        y=[p * 100 for p in probs],
        marker_color=[COLORS[i % len(COLORS)] for i in range(len(saved))],
        text=[f"{p:.0%}" for p in probs],
        textposition="outside",
    ))
    fig_bar.update_layout(
        yaxis_title="Probability of success (%)",
        yaxis_range=[0, 110],
        height=350,
        paper_bgcolor="white",
        plot_bgcolor="#FAFAFA",
    )
    fig_bar.add_hline(y=90, line_dash="dash", line_color="green", annotation_text="90% target")
    st.plotly_chart(fig_bar, use_container_width=True)

show_disclaimer()
