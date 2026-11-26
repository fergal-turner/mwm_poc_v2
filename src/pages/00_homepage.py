import time

import pandas as pd
import streamlit as st

from dashboard_data import (
    load_combined_level, load_config, load_summaries, outcome_config, outcome_series, reach_metrics,
)
from dashboard_elements import apply_ui_theme, select_ui_theme


st.set_page_config(layout="wide")
page_start = time.perf_counter()
ui_theme = select_ui_theme()
apply_ui_theme(ui_theme)
country = st.sidebar.selectbox("Country", options=["syria", "sudan"])

st.title("Measuring What Matters")
st.caption("A quick view of reach, outcomes and recent data.")

start = time.perf_counter()
indicators, links = load_config()
outcomes = outcome_config(links, indicators)
config_time = time.perf_counter() - start

start = time.perf_counter()
summaries = load_summaries(country, indicators)
summary_load_time = time.perf_counter() - start

start = time.perf_counter()
reach = reach_metrics(summaries, indicators, pd.Timestamp.now(tz="UTC").tz_localize(None))
reach_time = time.perf_counter() - start

st.subheader("Reach")
cards = st.columns(4)
for card, label, value in zip(
    cards, ("Schools", "Teachers", "Children", "Indicator observations"),
    (reach["schools"], reach["teachers"], reach["children"], reach["data_points"]),
):
    card.metric(label, f"{value:,}")
st.caption("Observed across all available periods. Teachers and children are counted by ID within each school.")

st.subheader("Recent data")
recent, latest = st.columns(2)
recent.metric(f"Indicator observations in {reach['previous_month']}", f"{reach['last_month_points']:,}")
latest.metric("Latest reporting month", reach["latest_month"] or "No data")
st.caption("An indicator observation is one non-empty, native-level indicator value.")

start = time.perf_counter()
combined = {
    level: load_combined_level(country, level, indicators)
    for level in outcomes["level"].unique()
}
outcome_load_time = time.perf_counter() - start
start = time.perf_counter()
st.subheader("Outcomes at a glance")
if outcomes.empty:
    st.info("No outcomes are configured.")
else:
    for offset in range(0, len(outcomes), 4):
        columns = st.columns(4)
        for column, outcome in zip(columns, outcomes.iloc[offset:offset + 4].itertuples()):
            series = outcome_series(combined[outcome.level], outcome.indicator_id).dropna(subset=["value"])
            with column:
                if series.empty:
                    st.metric(outcome.label, "No data")
                else:
                    first, last = series.iloc[0], series.iloc[-1]
                    st.metric(outcome.label, f"{last['value']:.2f}")
                    if len(series) > 1:
                        st.caption(f"{last['month']:%b %Y} · {last['value'] - first['value']:+.2f} vs {first['month']:%b %Y}")
                    else:
                        st.caption(f"{last['month']:%b %Y} · no earlier comparison")
    st.caption("Values are monthly means; changes compare overall means, not matched individuals.")
snapshot_time = time.perf_counter() - start

st.subheader("Explore")
navigation = [
    ("Data for all Drivers", "Compare implementation across schools.", "pages/01_alldrivers.py"),
    ("CIO Combinations", "Explore context, implementation and outcomes.", "pages/02_cios.py"),
    ("Outcomes", "See trends and disaggregations.", "pages/03_outcomes.py"),
    ("School Summary", "Downloadable school reports are coming soon.", None),
]
for offset in range(0, len(navigation), 2):
    for column, (title, description, page) in zip(st.columns(2), navigation[offset:offset + 2]):
        with column, st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(description)
            if page:
                st.page_link(page, label=f"Open {title}", width="stretch")
            else:
                st.button("Coming soon", disabled=True, width="stretch")

with st.expander("Performance timings"):
    st.caption("Server-side timings; chart/browser rendering is not included. Cached queries may be faster.")
    st.write(f"Configuration: {config_time:.3f}s · Summary loading: {summary_load_time:.3f}s · "
             f"Reach calculations: {reach_time:.3f}s")
    st.write(f"Outcome loading: {outcome_load_time:.3f}s · Snapshots: {snapshot_time:.3f}s · "
             f"Page total: {time.perf_counter() - page_start:.3f}s")
