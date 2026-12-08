import logging
import time

import pandas as pd
import streamlit as st

from dashboard_data import (
    analytics_reach, analytics_series, load_all_drivers_data, load_cio_data, load_config,
    load_dashboard_analytics, load_outcome_groups, outcome_config, prepare_driver_plot_data,
    get_driver_data, recent_observation_counts,
)
from dashboard_elements import apply_ui_theme, select_ui_theme, flex_font, title_font


@st.fragment(parallel=True)
def recent_data(country, now):
    current = pd.Timestamp(now).to_period("M")
    previous = current - 1
    st.caption(f"Records in {current.strftime('%B %Y')}; change versus {previous.strftime('%B %Y')}.")
    counts = recent_observation_counts(country, now)
    for column, level in zip(st.columns(3), ("child", "teacher", "school")):
        values = counts[level]
        column.metric(
            f"{level.title()} records", f"{values['current']:,}",
            delta=f"{values['current'] - values['previous']:+,} vs {values['previous']:,} last month",
            delta_color="off", height="stretch",
        )
    st.caption("Each record is a survey observation, not an individual indicator value.")


@st.fragment(parallel=True)
def implementation_status(country):
    indicator_table, driver_indicators, drivers = load_all_drivers_data(country)
    if indicator_table.empty:
        st.info("No implementation data is available.")
        return
    plot_df, bench, driver_meta = prepare_driver_plot_data(indicator_table, driver_indicators, drivers)
    driver_list = indicator_table["driver"].dropna().unique()
    for offset in range(0, len(driver_list), 2):
        for column, driver in zip(st.columns(2), driver_list[offset:offset + 2]):
            driver_df, quality_benchmark, quantity_benchmark, _, _, driver_name, _ = get_driver_data(
                driver, plot_df, bench, driver_meta,
            )
            quality = driver_df["implementation_quality"].mean()
            quantity = driver_df["implementation_quantity"].mean()
            if any(pd.isna(value) for value in (quality, quantity, quality_benchmark, quantity_benchmark)):
                status, style = "No data", "missing"
            elif quality >= quality_benchmark and quantity >= quantity_benchmark:
                status, style = "On Track", "positive"
            elif quality >= quality_benchmark or quantity >= quantity_benchmark:
                status, style = "Partially On Track", "neutral"
            else:
                status, style = "Off Track", "negative"
            with column, st.container(border=True, height="stretch", key=f"mwm_card_status_{style}_{driver}"):
                st.markdown(f"**{driver_name}**")
                flex_font(status, 24, 700)
                st.caption(f"**Quality:** {quality:.2f} ({quality_benchmark:.2f}) | **Quantity:** {quantity:.2f} ({quantity_benchmark:.2f})")
    st.caption("Implementation status is based on the average quality and quantity of the driver indicators, with targets in parentheses.")


st.set_page_config(layout="wide")
page_start = time.perf_counter()
ui_theme = select_ui_theme()
apply_ui_theme(ui_theme)
country = st.sidebar.selectbox("Country", options=["syria", "sudan"]).title()

title_font(f"{country} Overview", 60)
st.caption("A quick view of reach, outcomes and recent data.")

start = time.perf_counter()
indicators, links = load_config()
outcomes = outcome_config(links, indicators)
config_time = time.perf_counter() - start

start = time.perf_counter()
reach_table, counts, monthly_outcomes = load_dashboard_analytics(country)
summary_load_time = time.perf_counter() - start

start = time.perf_counter()
now = pd.Timestamp.now(tz="UTC").tz_localize(None)
reach = analytics_reach(reach_table, counts, now)
reach_time = time.perf_counter() - start

top_left, top_right = st.columns(2)
with top_left, st.container(border=True, height="stretch", key="mwm_card_home_reach"):
    st.subheader("Reach")
    for offset in range(0, 4, 2):
        labels = ("Schools", "Teachers", "Children", "Indicator observations")
        values = (reach["schools"], reach["teachers"], reach["children"], reach["data_points"])
        for card, label, value in zip(st.columns(2), labels[offset:offset + 2], values[offset:offset + 2]):
            card.metric(label, f"{value:,}", height="stretch")
    st.caption("All available periods; teachers and children are counted by ID within each school.")

with top_right, st.container(border=True, height="stretch", key="mwm_card_home_recent"):
    st.subheader("Recent data")
    recent_data(country, now)

bottom_left, bottom_right = st.columns(2)
with bottom_left, st.container(border=True, height="stretch", key="mwm_card_home_implementation"):
    st.subheader("Implementation status")
    implementation_status(country)

start = time.perf_counter()
with bottom_right, st.container(border=True, height="stretch", key="mwm_card_home_outcomes"):
    st.subheader("Outcomes at a glance")
    if outcomes.empty:
        st.info("No outcomes are configured.")
    else:
        for offset in range(0, len(outcomes), 2):
            for column, outcome in zip(st.columns(2), outcomes.iloc[offset:offset + 2].itertuples()):
                series = analytics_series(monthly_outcomes, outcome.indicator_id).dropna(subset=["value"])
                style = "missing"
                if not series.empty and len(series) > 1:
                    change = round(float(series.iloc[-1]["value"] - series.iloc[0]["value"]), 2)
                    if change > 0:
                        style, trend = "positive", "Improved"
                    elif change < 0:
                        style, trend = "negative", "Worsened"
                    else:
                        style, trend, change = "neutral", "Unchanged", 0.0
                with column, st.container(border=True, height="stretch", key=f"mwm_card_status_{style}_{outcome.indicator_id}"):
                    st.markdown(f"**{outcome.label}**")
                    if series.empty:
                        st.write("No data")
                    else:
                        first, last = series.iloc[0], series.iloc[-1]
                        flex_font(f"{last['value']:.2f}", 24, 700)
                        if len(series) > 1:
                            st.caption(f"{last['month']:%b %Y} · {trend}: {change:+.2f} vs {first['month']:%b %Y}")
                        else:
                            st.caption(f"{last['month']:%b %Y} · no earlier comparison")
        st.caption("Monthly means; change compares first and latest, not matched individuals. Higher is treated as improvement.")
snapshot_time = time.perf_counter() - start



st.subheader("Explore")

# Row 1
col1, col2, col3, col4 = st.columns(4)

with col1:
    if st.button("Detailed Implementation Status", use_container_width=True):
        st.switch_page("pages/01_alldrivers.py")

with col2:
    if st.button("Context and Outcomes", use_container_width=True):
        st.switch_page("pages/02_cios.py")

with col3:
    if st.button("\nOutcome Summary\n", use_container_width=True):
        st.switch_page("pages/03_outcomes.py")

with col4:
    if st.button("School Reports", use_container_width=True):
        st.switch_page("pages/04_school_report.py")

with st.expander("Performance timings"):
    st.caption("Server-side timings; background sections and browser rendering are not included. Cached queries may be faster.")
    st.write(f"Configuration: {config_time:.3f}s · Analytics loading: {summary_load_time:.3f}s · "
             f"Reach calculations: {reach_time:.3f}s")
    st.write(f"Snapshots: {snapshot_time:.3f}s · "
             f"Main page: {time.perf_counter() - page_start:.3f}s")


@st.fragment(parallel=True)
def warm_page_caches(country, outcomes, monthly_outcomes):
    from school_report import report_drivers, report_months, school_options

    status = st.empty()
    status.caption("Preparing data for other pages...")
    failed = False

    def warm(label, loader, *args):
        nonlocal failed
        try:
            return loader(*args)
        except Exception:
            logging.getLogger(__name__).exception("Could not warm %s cache", label)
            failed = True
            return None

    warm("all drivers", load_all_drivers_data, country)
    warm("CIO", load_cio_data, country)
    if not outcomes.empty:
        first = outcomes.iloc[0]
        if not analytics_series(monthly_outcomes, first["indicator_id"]).dropna(subset=["value"]).empty:
            warm("outcome groups", load_outcome_groups, country, first["indicator_id"])
    warm("report drivers", report_drivers)
    schools = warm("school options", school_options, country)
    if schools:
        warm("report months", report_months, country, schools[0])

    if failed:
        status.warning("Some data could not be prepared in advance. Pages will load it when opened.")
    else:
        status.caption("Data for other pages prepared.")


warm_page_caches(country, outcomes, monthly_outcomes)
