import time

import streamlit as st

from dashboard_charts import disaggregation_boxplot, disaggregation_lollipops, disaggregation_violins, outcome_trend
from dashboard_data import (
    DISAGGREGATIONS, analytics_disaggregation, analytics_series, configured_sub_indicators,
    disaggregation_observations, load_config, load_dashboard_analytics, load_outcome_data,
    load_outcome_groups, outcome_config,
)
from dashboard_elements import apply_ui_theme, select_ui_theme


@st.fragment
def render_disaggregations(country, outcome, last, colors):
    st.subheader("Disaggregated Results")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        show_all_months = st.toggle("Show all months")
    with col2:
        show_distribution = st.toggle("Show distributions")
    if show_distribution:
        frame = load_outcome_data(country, outcome.level, outcome.indicator_id)
    else:
        groups = load_outcome_groups(country, outcome.indicator_id)
    month = None if show_all_months else last["month"].strftime("%Y-%m")
    period = "all available months" if show_all_months else last["month"].strftime("%b %Y")
    st.caption(f"Showing {period}. Values are observation-weighted; missing values are excluded.")
    for offset in range(0, len(DISAGGREGATIONS), 2):
        for column, (dimension, label) in zip(st.columns(2), DISAGGREGATIONS[offset:offset + 2]):
            with column:
                st.markdown(f"**{label}**")
                if show_distribution:
                    data = disaggregation_observations(frame, outcome.indicator_id, dimension, month)
                else:
                    data = analytics_disaggregation(groups, dimension, month)
                if data.empty:
                    st.caption("No data available")
                else:
                    with st.container(border=True, key=f"mwm_card_{outcome.indicator_id}_{dimension}"):
                        if show_distribution:
                            chart = disaggregation_violins(data, colors)
                        else:
                            chart = disaggregation_lollipops(data, colors)
                        st.plotly_chart(chart, width="stretch", theme=None, config={"displayModeBar": False})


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
_, _, monthly_outcomes = load_dashboard_analytics(country)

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
        series = analytics_series(monthly_outcomes, outcome.indicator_id)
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
        with st.container(border=True, key=f"mwm_card_{outcome.indicator_id}"):
            st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})

        render_disaggregations(country, outcome, last, colors)

        st.subheader("Sub-indicators")

        sub_ids = configured_sub_indicators(links, outcome.indicator_id)
        if not sub_ids:
            st.caption("No sub-indicators configured.")
        for sub_id in sub_ids:
            meta = indicators.loc[(indicators["id"] == sub_id) & (indicators["active"] == True)]
            if len(meta) != 1 or meta.iloc[0]["level"] not in ("child", "teacher", "school"):
                raise ValueError(f"Sub-indicator {sub_id} has missing or unsupported metadata.")
            sub = meta.iloc[0]
            sub_series = analytics_series(monthly_outcomes, sub_id)
            st.markdown(f"**{sub['label'] if isinstance(sub['label'], str) and sub['label'].strip() else sub_id}**")
            if sub_series.empty:
                st.caption("No data available")
            else:
                st.plotly_chart(outcome_trend(sub_series, colors), width="stretch", theme=None,
                                config={"displayModeBar": False})

