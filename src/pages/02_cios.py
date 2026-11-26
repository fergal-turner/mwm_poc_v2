import time

import streamlit as st

from dashboard_charts import plot_cio_quadrants
from dashboard_data import average_first, load_cio_data, load_driver_info, wide_table
from dashboard_elements import (
    Colors, apply_ui_theme, narrative_card, render_logo, render_user_sidebar,
    section_divider, select_ui_theme, sidebar_title, simple_divider,
    style_comparison_table, title_font,
)

st.set_page_config(layout="wide")
ui_theme = select_ui_theme()
chart_colors = apply_ui_theme(ui_theme)

#----------- Load Data -----------

#----------- Country Selector (placeholder until Supabase auth) -------------------

COUNTRY_OPTIONS = ["syria", "sudan"]


sidebar_title("Select Country")

COUNTRY = st.sidebar.selectbox("Country", options=COUNTRY_OPTIONS)
time_0 = time.perf_counter()
school_table_all, cio_table_all, narratives_all = load_cio_data(COUNTRY)
time_1 = time.perf_counter()


if school_table_all.empty or cio_table_all.empty or narratives_all.empty:
    st.warning(f"No complete results for {COUNTRY.title()} yet. Run the pipeline (including build_cmos) first.")
    st.stop()

#----------- Driver Selector -------------------

driver_options = sorted(school_table_all["driver"].unique())


driver_info = load_driver_info()

sidebar_title("Select Driver")
driver = st.sidebar.selectbox(
    "Driver", options=driver_options,
    format_func=lambda d: f"{d} - {driver_info[d]['label']}" if d in driver_info else d,
)
driver_label = driver_info.get(driver, {}).get("label") or driver
driver_description = driver_info.get(driver, {}).get("description") or ""

school_table = school_table_all[school_table_all["driver"] == driver]
cio_table = cio_table_all[cio_table_all["driver"] == driver]
narratives = narratives_all[narratives_all["driver"] == driver]

values_wide = wide_table(school_table, level="school_id")
binary_wide = wide_table(school_table, level="school_id", binary=True)

# average row first (the app reads it as iloc[0]), then schools sorted by id

values_wide = average_first(values_wide)
binary_wide = average_first(binary_wide)

outcome_variable = school_table[school_table['variable_level'] == "outcome"]['variable'].values[0]
outcome_variable = outcome_variable.replace("_", " ").title()

#----------- Sidebar Selecter -------------------

context_options = cio_table['context'].unique()
context_options = context_options.tolist()
if "None" in context_options:
    context_options.remove("None")


sidebar_title("Select Context Variable")
st.sidebar.text("Choosing a variable allows you to see how it influences ")

sidebar = st.sidebar.radio(
    "Context Variable",
    options=[option.replace("_", " ").title() for option in context_options]
)

filtered_cio_table = cio_table[cio_table['context'].str.replace("_", " ").str.title() == sidebar]

sidebar_title("Outcome Variable")

st.sidebar.text(f"{outcome_variable}")

sidebar_title("Implementation Variables")

# =================MAIN APP==================

col1, col2 = st.columns([3, 1])
with col1:
    title_font(driver_label, size=64)
    st.text(f"Time taken to load data: {time_1 - time_0}")
with col2:
    render_logo(ui_theme)

if driver_description:
    st.markdown(f"*{driver_description}*")

st.text("The following page shows how implementation quantity, quality and context relate to the outcome variable.")


#------------ Benchmark Bars --------------------


columns = values_wide.columns.to_list()

averages = values_wide.iloc[0]
outcome = averages[columns[-1]]
quantity = averages[columns[-2]]
quality = averages[columns[-3]]

col1, col2, col3 = st.columns(3)


with col1:
    st.metric("Attendance", "72%", "+4%")

with col2:
    st.metric("Teaching Quality", "3.2", "-0.1")

with col3:
    st.metric("Literacy", "61%", "+8%")

section_divider(0)


col1, col2 = st.columns(2)

#------------ General Heatmap -------------------

with col1:
    with st.container(border=True, key="mwm_card_overall"):
        title_font("Overall Averages", size=28)
        st.text("This shows how implementation impacts outcomes when no context variables are considered")

        time_0 = time.perf_counter()
        fig = plot_cio_quadrants(cio_table, "None", chart_colors)
        time_1 = time.perf_counter()

        time_2 = time.perf_counter()
        st.plotly_chart(fig)
        time_3 = time.perf_counter()

        simple_divider(20)

        match = narratives.loc[narratives['table_name'] == "none", 'narrative']
        narrative = match.values[0] if len(match) else ""

        narrative_card(title="Narrative", text=narrative,  size=24)

        simple_divider(20)

        st.text(f"Time taken to generate heatmap: {time_1 - time_0}")
        st.text(f"Time taken to render heatmap: {time_3 - time_2}")

        simple_divider(10)

#------------ Context-Specific Heatmap -------------------

with col2:
    with st.container(border=True, key="mwm_card_context"):
        context = sidebar.replace(" ", "_").lower()

        time_0 = time.perf_counter()
        fig = plot_cio_quadrants(cio_table, context, chart_colors)
        time_1 = time.perf_counter()


        title_font(f"Context: {sidebar}", size=28)
        st.text("This shows how implementation impacts outcomes when the selected context variable is considered")

        time_2 = time.perf_counter()
        st.plotly_chart(fig)
        time_3 = time.perf_counter()

        simple_divider(20)

        match = narratives.loc[narratives['table_name'] == context, 'narrative']
        narrative = match.values[0] if len(match) else ""

        narrative_card(title="Narrative", text=narrative, color=Colors.purple, size=24)

        simple_divider(20)

        st.text(f"Time taken to generate context-specific heatmap: {time_1 - time_0}")
        st.text(f"Time taken to render context-specific heatmap: {time_3 - time_2}")

        simple_divider(10)

section_divider(10)

#----------- Create Bottom Summary Table --------------------

title_font("Data for all schools", size=28)

time_0 = time.perf_counter()
st.table(style_comparison_table(values_wide, ui_theme))
time_1 = time.perf_counter()
st.text(f"Time taken to generate bottom summary table: {time_1 - time_0}")


render_user_sidebar()