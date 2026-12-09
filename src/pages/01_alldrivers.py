import time

import streamlit as st

from dashboard_charts import plotly_dotplot, score_card
from dashboard_data import get_driver_data, load_all_drivers_data, prepare_driver_plot_data
from dashboard_elements import (
    apply_ui_theme, driver_card_header, render_logo, render_user_sidebar,
    select_ui_theme, sidebar_title, simple_divider, title_font,
)

st.set_page_config(layout="wide")
ui_theme = select_ui_theme()
chart_colors = apply_ui_theme(ui_theme)
COUNTRY_OPTIONS = ["syria", "sudan"]

#----------- Country Selector (placeholder until Supabase auth) -------------------

sidebar_title("Select Country")

COUNTRY = st.sidebar.selectbox("Country", options=COUNTRY_OPTIONS)





t0 = time.perf_counter()

indicator_table, driver_indicators, drivers = load_all_drivers_data(COUNTRY)

t1 = time.perf_counter()


if indicator_table.empty:
    st.warning(f"No complete results for {COUNTRY.title()} yet. Run the analytics pipeline first.")
    st.stop()

#------------School Selector--------------------------------------------

sidebar_title("Select School")

SCHOOL_OPTIONS = indicator_table['school_id'].unique()
SCHOOL_OPTIONS = list(SCHOOL_OPTIONS)
SCHOOL_OPTIONS.append('All Schools')
SCHOOL_OPTIONS = sorted(SCHOOL_OPTIONS)
SCHOOL = st.sidebar.selectbox("School", options=SCHOOL_OPTIONS)

#==================MAIN APP===============================

col1, col2 = st.columns([3, 1])

with col1:
    title_font("Implementation Monitoring for All Drivers", size=48)
    st.text("The following page shows how each of the drivers is performing on both quality and quantity measures.")
    st.write(f"Time to load data: {t1 - t0:.4f} seconds")

# with col2:
#     render_logo(ui_theme)

driver_list = indicator_table['driver'].unique()
plot_df, bench, driver_meta = prepare_driver_plot_data(indicator_table, driver_indicators, drivers)




#-----------Dotplots-----------------------------------

col1, col2 = st.columns(2)



for driver in driver_list:
    t0 = time.perf_counter()
    driver_df, quality_benchmark, quantity_benchmark, quality_label, quantity_label, driver_name, driver_description = get_driver_data(
        driver, plot_df, bench, driver_meta,
    )
    t1 = time.perf_counter()
    
    with (col1 if driver.endswith(("1", "3", "5", "7")) else col2):
        with st.container(border=True, key=f"mwm_card_{driver}"):
            driver_card_header(driver_name, driver_description)
            simple_divider(20)
            t2 = time.perf_counter()
            fig = plotly_dotplot(
                driver_df, SCHOOL, chart_colors,
                qual_benchmark=quality_benchmark, quant_benchmark=quantity_benchmark,
                qual_label=quality_label, quant_label=quantity_label,
            )
            t3 = time.perf_counter()
            _, chart_centre, _ = st.columns([0.1, 2, 0.1])
            with chart_centre:
                st.plotly_chart(fig, use_container_width=False)
            t4 = time.perf_counter()
            # st.write(f"Time to get driver data for {driver}: {t1 - t0:.4f} seconds")
            # st.write(f"Time to make driver plot for {driver}: {t3 - t2:.4f} seconds")
            # st.write(f"Time to render plot for {driver}: {t4 - t0:.4f} seconds")

render_user_sidebar()