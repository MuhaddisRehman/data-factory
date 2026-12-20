"""The data-factory dashboard: `data-factory dashboard` (Streamlit).

Reads data/bench/ (the A/B/C experiment) and shows: the headline comparison, one small chart per
measure (each on its own axis), the per-lane table with the Beta-Binomial recommendation, and the
raw rows. Conditions keep one colour each everywhere; every bar is labelled with its value.
"""

from __future__ import annotations

import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics.pr_review import read_reviews  # noqa: E402
from analytics.stats import (  # noqa: E402
    condition_summary,
    lane_summary,
    load_results,
    load_ticket_runs,
    recommendation,
)

RESULTS_DIR = ROOT / "data" / "bench"
# Categorical slots 1-3 of the validated reference palette (all-pairs CVD-safe). Orange and aqua
# are below 3:1 on white, so every bar carries a text label and the raw table is shown.
CONDITION_COLORS = {"A": "#257de0", "B": "#f47230", "C": "#00b894"}
CONDITION_NAMES = {
    "A": "A: one agent, one session",
    "B": "B: factory, Claude only",
    "C": "C: factory, Claude + Codex",
}
TEXT_PRIMARY = "#191919"
GRID = "#e8e8e8"
CHART_HEIGHT = 220
BAR_SIZE = 36
SCORE_TICKS = [0, 0.25, 0.5, 0.75, 1]  # a score never goes past 100%, even with headroom
HEADROOM = 1.25  # space above the tallest bar for its value label
MEASURES = [  # (column, title, axis format, label format)
    ("hidden_score", "Hidden tests passed", "%", ".0%"),
    ("cost_usd", "Cost per run (USD)", "$.2f", "$.3f"),
    ("seconds", "Wall time per run (s)", "d", ".0f"),
    ("gate_failures", "Gate failures caught", "d", ".1f"),
]


def measure_chart(summary: pd.DataFrame, column: str, title: str, axis_format: str,
                  label_format: str) -> alt.Chart:
    data = summary.assign(name=summary["condition"].map(CONDITION_NAMES))
    top = float(data[column].max()) if data[column].notna().any() else 0.0
    domain_max = top * HEADROOM if top > 0 else 1.0
    base = alt.Chart(data, title=title, height=CHART_HEIGHT).encode(
        x=alt.X("condition:N", title=None, sort=list(CONDITION_COLORS),
                axis=alt.Axis(labelAngle=0, labelColor=TEXT_PRIMARY, ticks=False, domain=False)),
        y=alt.Y(f"{column}:Q", title=None, scale=alt.Scale(domain=[0, domain_max], nice=False),
                axis=alt.Axis(format=axis_format, gridColor=GRID, domain=False, ticks=False, tickCount=4,
                              values=SCORE_TICKS if axis_format == "%" else alt.Undefined)),
        tooltip=[alt.Tooltip("name:N", title="Condition"),
                 alt.Tooltip(f"{column}:Q", title=title, format=label_format),
                 alt.Tooltip("runs:Q", title="Runs")],
    )
    bars = base.mark_bar(size=BAR_SIZE, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        color=alt.Color("condition:N", legend=None,
                        scale=alt.Scale(domain=list(CONDITION_COLORS), range=list(CONDITION_COLORS.values()))),
    )
    labels = base.mark_text(dy=-8, color=TEXT_PRIMARY).encode(text=alt.Text(f"{column}:Q", format=label_format))
    return (bars + labels).configure_view(stroke=None).configure_title(anchor="start", color=TEXT_PRIMARY)


@st.fragment(run_every="30s")
def review_board() -> None:
    from datetime import UTC, datetime

    st.title("PR reviews")
    report = ROOT / ".factory" / "reviews.json"
    if not report.exists():
        st.info("Start the queue with python -m analytics.pr_review --run --watch")
        return
    updated = datetime.fromtimestamp(report.stat().st_mtime, UTC)
    st.caption(f"Local snapshot from {updated:%Y-%m-%d %H:%M UTC}. Verify the commit before merging.")
    rows = read_reviews(ROOT)
    ready = sum(row["verdict"] in ("pass", "merged") for row in rows)
    st.subheader(f"{len(rows) - ready} need attention · {ready} ready or merged")
    show_all = st.checkbox("Include passing and merged reviews")
    for row in rows:
        if row["verdict"] in ("pass", "merged") and not show_all:
            continue
        with st.container(border=True):
            st.text(f'#{row["number"]}  {row["verdict"].upper()}  {row["head"][:10]}')
            st.text(f'Author {row["author"] or "unknown"}  ·  Reviewer {row["reviewer"] or "pending"}'
                    f'  ·  {row.get("seconds", "–")} seconds')
            for finding in row["findings"]:
                st.text(finding)


def main() -> None:
    st.set_page_config(page_title="data-factory", layout="wide")
    if st.sidebar.radio("View", ["Experiment", "PR reviews"]) == "PR reviews":
        review_board()
        return
    st.title("data-factory: what each setup costs per finished goal")
    include_dry_runs = st.toggle("Include dry runs (simulated agents, made-up tokens)", value=False)
    results = load_results(RESULTS_DIR, include_dry_runs)
    ticket_runs = load_ticket_runs(RESULTS_DIR, include_dry_runs)
    if results.empty:
        st.info("No experiment results yet. Run `data-factory bench A` (or `--dry-run` to try it).")
        return

    summary = condition_summary(results)
    total_runs = int(summary["runs"].sum())
    st.caption(f"Same goal, same start, same hidden tests in every condition. "
               f"{total_runs} run(s) in total, {int(summary['runs'].min())} per condition at least: "
               "a pilot, so read differences as hints, not proof. Cost is the API list-price "
               "equivalent (Claude reports it; Codex is estimated from OpenAI's list prices): on a "
               "subscription it measures how much of your plan a run uses, not a bill.")

    columns = st.columns(len(summary))
    for slot, (_, row) in zip(columns, summary.sort_values("condition").iterrows()):
        cost = "unknown" if pd.isna(row["cost_usd"]) else f"${row['cost_usd']:.2f}"
        slot.metric(CONDITION_NAMES.get(row["condition"], row["condition"]),
                    f"{row['hidden_score']:.0%} of hidden tests")
        slot.caption(f"{cost} per run · {row['seconds']:.0f} s · {int(row['runs'])} run(s)")

    st.subheader("By measure")
    chart_columns = st.columns(2)
    for index, (column, title, axis_format, label_format) in enumerate(MEASURES):
        chart_columns[index % 2].altair_chart(
            measure_chart(summary, column, title, axis_format, label_format), use_container_width=True)

    st.subheader("Tokens by vendor")
    st.caption("Shown per vendor and never added together: Claude and Codex count tokens differently. "
               "Compare cost across vendors instead.")
    token_table = summary[["condition", "claude_tokens", "codex_tokens"]].rename(columns={
        "condition": "Condition", "claude_tokens": "Claude tokens / run", "codex_tokens": "Codex tokens / run"})
    st.dataframe(token_table, hide_index=True, column_config={
        "Claude tokens / run": st.column_config.NumberColumn(format="localized"),
        "Codex tokens / run": st.column_config.NumberColumn(format="localized")})

    st.subheader("Lanes: which subscription earns its keep")
    lanes = lane_summary(ticket_runs[ticket_runs["ticket"] != "ALL"]) if not ticket_runs.empty else pd.DataFrame()
    if lanes.empty:
        st.write("No factory ticket runs yet (conditions B and C).")
    else:
        st.write(recommendation(lanes))
        st.dataframe(lanes, hide_index=True, column_config={
            "vendor": "Lane vendor", "runs": "Ticket runs", "passes": "Passed",
            "gate_failures": "Gate failures",
            "mean_tokens": st.column_config.NumberColumn("Tokens / run", format="localized"),
            "mean_cost_usd": st.column_config.NumberColumn("Cost / run", format="$%.3f"),
            "runs_with_cost": "Runs with a cost",
            "pass_rate": st.column_config.NumberColumn("Pass rate", format="percent"),
            "posterior_pass_rate": st.column_config.NumberColumn("Pass rate, Beta(1,1) posterior", format="%.2f"),
            "cost_per_success_usd": st.column_config.NumberColumn("Expected cost / success", format="$%.3f"),
        })
        st.caption("Posterior pass rate = (passes + 1) / (runs + 2): it pulls small samples toward 50% "
                   "instead of trusting 1 of 1 as 100%. Codex costs are estimated from OpenAI's list "
                   "prices (Codex prints none); Claude costs are reported by the CLI.")

    with st.expander("Every run (table view)"):
        st.dataframe(results, hide_index=True)
        if not ticket_runs.empty:
            st.dataframe(ticket_runs, hide_index=True)


main()
