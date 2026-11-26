import time

import streamlit as st

from dashboard_charts import disaggregation_bars, disaggregation_lollipops, disaggregation_violins, outcome_trend
from dashboard_data import (
    DISAGGREGATIONS, configured_sub_indicators, disaggregation, disaggregation_observations, load_combined_level,
    load_config, outcome_config, outcome_series,
)
from dashboard_elements import apply_ui_theme, select_ui_theme


st.set_page_config(layout="wide")
page_start = time.perf_counter()
ui_theme = select_ui_theme()
colors = apply_ui_theme(ui_theme)
country = st.sidebar.selectbox("Country", options=["syria", "sudan"])

st.title("Outcomes")
st.caption("Explore outcome trends and differences between groups.")

start = time.perf_counter()
indicators, links = load_config()
outcomes = outcome_config(links, indicators)

if outcomes.empty:
    st.info("No outcomes are configured.")
    st.stop()

labels = [
    row.label if (outcomes["label"] == row.label).sum() == 1 else f"{row.label} ({row.indicator_id})"
    for row in outcomes.itertuples()
]
tabs = st.tabs(labels, key="outcome_tab", on_change="rerun")
for tab, outcome in zip(tabs, outcomes.itertuples()):
    if not tab.open:
        continue
    with tab:
        frame = load_combined_level(country, outcome.level, indicators)
        series = outcome_series(frame, outcome.indicator_id)
        observed = series.dropna(subset=["value"])
        if outcome.description:
            st.caption(outcome.description)
        if observed.empty:
            st.info("No observations are available for this outcome.")
            continue

        first, last = observed.iloc[0], observed.iloc[-1]
        a, b, c = st.columns(3)
        a.metric("Latest mean", f"{last['value']:.2f}")
        b.metric("Change in mean", f"{last['value'] - first['value']:+.2f}" if len(observed) > 1 else "Not available")
        c.metric("Records", f"{int(last['count']):,}")
        st.caption(f"Latest: {last['month']:%b %Y}. Change compares the first and latest monthly means, not matched individuals.")


        fig = outcome_trend(series, colors)
        with st.container(border=True):
            st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


        month = last["month"].strftime("%Y-%m")
        st.subheader(f"Disaggregated Results · {last['month']:%b %Y}")
        st.caption("Outcome values and number of records in each group. Missing values are excluded.")
        show_distribution = st.toggle("Show distributions")

        for offset in range(0, len(DISAGGREGATIONS), 2):
            for column, (dimension, label) in zip(st.columns(2), DISAGGREGATIONS[offset:offset + 2]):
                with column, st.container(border=True):
                    st.markdown(f"**{label}**")
                    observations = disaggregation_observations(frame, outcome.indicator_id, dimension, month)

                    if observations.empty:
                        st.caption("No data available")

                    else:
                        with st.container(border=True):
                            if show_distribution:
                                chart = disaggregation_violins(observations, colors)
                            else:
                                groups = disaggregation(frame, outcome.indicator_id, dimension, month)
                                chart = disaggregation_lollipops(groups, colors)
                            st.plotly_chart(chart, width="stretch", theme=None, config={"displayModeBar": False})


        st.subheader("Sub-indicators")

        sub_ids = configured_sub_indicators(links, outcome.indicator_id)
        if not sub_ids:
            st.caption("No sub-indicators configured.")
        for sub_id in sub_ids:
            meta = indicators.loc[(indicators["id"] == sub_id) & (indicators["active"] == True)]
            if len(meta) != 1 or meta.iloc[0]["level"] not in ("child", "teacher", "school"):
                raise ValueError(f"Sub-indicator {sub_id} has missing or unsupported metadata.")
            sub = meta.iloc[0]
            sub_frame = load_combined_level(country, sub["level"], indicators)
            sub_series = outcome_series(sub_frame, sub_id)
            st.markdown(f"**{sub['label'] if isinstance(sub['label'], str) and sub['label'].strip() else sub_id}**")
            if sub_series.empty:
                st.caption("No data available")
            else:
                sub_start = time.perf_counter()
                st.plotly_chart(outcome_trend(sub_series, colors), width="stretch", theme=None,
                                config={"displayModeBar": False})

