"""Page 5: Results — fan chart, success gauge, income breakdown, taxes."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
import numpy as np

from ui_utils import (
    format_currency,
    init_session_state,
    run_simulation_if_needed,
    save_download_button,
    show_disclaimer,
    success_color,
    DISCLAIMER,
)
from models import SimulationResult

st.set_page_config(page_title="Results | Retirement Planner", layout="wide")
init_session_state()

with st.sidebar:
    st.title("Retirement Planner")
    save_download_button()

st.title("📊 Results")
st.markdown("Here's your full retirement projection, powered by 5,000 simulated futures.")
st.markdown(DISCLAIMER)

household = st.session_state.get("household")
if household is None:
    st.info("No scenario loaded. Go to the **Welcome** page to load or create one.")
    st.stop()

result = run_simulation_if_needed()
if result is None:
    st.stop()

years = result.years
prob = result.probability_of_success
color = success_color(prob)

# ── Summary row ───────────────────────────────────────────────────────────────
st.divider()
col1, col2, col3, col4 = st.columns(4)
n_sim = result.n_paths
terminal = sorted(result.terminal_wealth_distribution)
median_terminal = terminal[len(terminal) // 2]
p10_terminal = terminal[int(len(terminal) * 0.10)]
p90_terminal = terminal[int(len(terminal) * 0.90)]

with col1:
    st.metric("Probability of success", f"{prob:.0%}")
    st.caption("Fraction of futures where money lasted to plan horizon")
with col2:
    st.metric("Median ending balance", format_currency(median_terminal))
    st.caption("Middle outcome at end of plan")
with col3:
    st.metric("10th–90th percentile range", f"{format_currency(p10_terminal)} – {format_currency(p90_terminal)}")
    st.caption("The wide middle 80% of outcomes")
with col4:
    n_failed = len(result.depletion_ages)
    if n_failed > 0 and result.depletion_ages:
        med_depletion = sorted(result.depletion_ages)[len(result.depletion_ages) // 2]
        st.metric("Median age when money runs out", f"{med_depletion:.0f}")
    else:
        st.metric("Paths that ran out", "0")
    st.caption("In failed scenarios only")

# ── Plain-English summary ─────────────────────────────────────────────────────
persons = household.persons
horizon = result.plan_horizon_year
st.info(
    f"**In plain language:** In about **{prob:.0%}** of simulated futures, your savings last "
    f"through {horizon}. The median portfolio value at the end is **{format_currency(median_terminal)}**. "
    f"Results are based on {n_sim:,} simulated paths using the **{result.method.replace('_', ' ')}** method."
)

# ── Fan chart ─────────────────────────────────────────────────────────────────
st.divider()
st.subheader("Portfolio Value Over Time")
st.caption("Shaded bands show the range of likely outcomes; the line is the middle (50th percentile) scenario.")

fig_fan = go.Figure()
fig_fan.add_trace(go.Scatter(
    x=years, y=result.p90,
    name="90th percentile",
    mode="lines",
    line=dict(width=0, color="rgba(46,134,171,0)"),
    showlegend=False,
))
fig_fan.add_trace(go.Scatter(
    x=years, y=result.p10,
    name="P10–P90 range",
    fill="tonexty",
    mode="lines",
    line=dict(width=0),
    fillcolor="rgba(46,134,171,0.15)",
))
fig_fan.add_trace(go.Scatter(
    x=years, y=result.p75,
    name="75th percentile",
    mode="lines",
    line=dict(width=0, color="rgba(46,134,171,0)"),
    showlegend=False,
))
fig_fan.add_trace(go.Scatter(
    x=years, y=result.p25,
    name="P25–P75 range",
    fill="tonexty",
    mode="lines",
    line=dict(width=0),
    fillcolor="rgba(46,134,171,0.35)",
))
fig_fan.add_trace(go.Scatter(
    x=years, y=result.p50,
    name="Median",
    mode="lines",
    line=dict(width=3, color="#2E86AB"),
))
# Mark plan horizon
fig_fan.add_vline(x=horizon, line_dash="dash", line_color="gray", annotation_text="Plan horizon")

fig_fan.update_layout(
    xaxis_title="Year",
    yaxis_title="Portfolio value ($)",
    yaxis_tickformat="$,.0f",
    hovermode="x unified",
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    height=450,
    paper_bgcolor="white",
    plot_bgcolor="#FAFAFA",
)
st.plotly_chart(fig_fan, use_container_width=True)

# ── Income sources stacked area ───────────────────────────────────────────────
st.divider()
st.subheader("Where Your Income Comes From")
st.caption("This shows the typical mix of income sources over time — Social Security, pensions, and portfolio withdrawals.")

income_sources = result.median_income_by_source
fig_income = go.Figure()
colors = ["#2E86AB", "#A23B72", "#F18F01", "#C73E1D", "#3B1F2B"]
for i, (source, values) in enumerate(income_sources.items()):
    if any(v > 0 for v in values):
        fig_income.add_trace(go.Scatter(
            x=years,
            y=values,
            name=source,
            stackgroup="one",
            mode="none",
            fillcolor=colors[i % len(colors)],
            line=dict(width=0.5),
        ))
fig_income.update_layout(
    xaxis_title="Year",
    yaxis_title="Annual income ($)",
    yaxis_tickformat="$,.0f",
    hovermode="x unified",
    height=380,
    paper_bgcolor="white",
    plot_bgcolor="#FAFAFA",
)
st.plotly_chart(fig_income, use_container_width=True)

# ── Taxes ─────────────────────────────────────────────────────────────────────
st.divider()
st.subheader("Estimated Taxes Over Time")
st.caption("Median estimated annual tax bill. Taxes grow as RMDs kick in and withdrawals increase.")

cumulative_taxes = np.cumsum(result.median_taxes_per_year).tolist()
fig_tax = go.Figure()
fig_tax.add_trace(go.Scatter(
    x=years,
    y=result.median_taxes_per_year,
    name="Annual taxes (median)",
    mode="lines+markers",
    line=dict(width=2, color="#C73E1D"),
    marker=dict(size=4),
))
fig_tax.add_trace(go.Scatter(
    x=years,
    y=cumulative_taxes,
    name="Cumulative taxes",
    mode="lines",
    line=dict(width=2, color="#F18F01", dash="dash"),
    yaxis="y2",
))
fig_tax.update_layout(
    xaxis_title="Year",
    yaxis_title="Annual tax ($)",
    yaxis_tickformat="$,.0f",
    yaxis2=dict(
        title="Cumulative tax ($)",
        overlaying="y",
        side="right",
        tickformat="$,.0f",
    ),
    hovermode="x unified",
    height=350,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
    paper_bgcolor="white",
    plot_bgcolor="#FAFAFA",
)
st.plotly_chart(fig_tax, use_container_width=True)

# ── Terminal wealth histogram ─────────────────────────────────────────────────
st.divider()
st.subheader("Portfolio Value at End of Plan")
st.caption(
    "This histogram shows how your portfolio value is distributed across all simulated futures. "
    "Values at $0 are paths where money ran out."
)

terminal_vals = result.terminal_wealth_distribution
n_zero = sum(1 for v in terminal_vals if v <= 0)
n_total = len(terminal_vals)

fig_hist = go.Figure()
fig_hist.add_trace(go.Histogram(
    x=terminal_vals,
    name="Ending portfolio",
    nbinsx=60,
    marker_color="#2E86AB",
    opacity=0.75,
))
fig_hist.add_vline(
    x=median_terminal,
    line_dash="dash",
    line_color="#A23B72",
    annotation_text=f"Median: {format_currency(median_terminal)}",
    annotation_position="top right",
)
fig_hist.update_layout(
    xaxis_title="Portfolio value at end of plan ($)",
    yaxis_title="Number of scenarios",
    xaxis_tickformat="$,.0f",
    height=350,
    paper_bgcolor="white",
    plot_bgcolor="#FAFAFA",
)
st.plotly_chart(fig_hist, use_container_width=True)

if n_zero > 0:
    st.warning(
        f"In **{n_zero:,}** of {n_total:,} scenarios ({n_zero/n_total:.0%}), "
        "the portfolio ran to zero. Those show as $0 on the left of this chart."
    )

show_disclaimer()
