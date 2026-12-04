import hashlib
from datetime import datetime

import pandas as pd
import streamlit as st

from dashboard_elements import apply_ui_theme, select_ui_theme
from school_report import (
    REPORT_FOOTNOTE, build_school_report, measure_cells, report_drivers, report_filename,
    report_html, report_months, report_pdf, school_options, with_report_notes,
)


st.set_page_config(layout="wide")
apply_ui_theme(select_ui_theme())
st.title("School snapshot")
st.caption("Choose a school, reporting month and drivers. Preview and edit the notes before downloading.")
# st.warning(
#     "Synthetic-data demonstration only. Login and school-level access controls are not enabled; "
#     "do not use this feature for real school data."
# )

country = st.selectbox("Country", ["syria", "sudan"], format_func=str.title)
schools = school_options(country)
drivers = report_drivers()
if not schools or not drivers:
    st.info("No schools are available for this country." if not schools else "No drivers are configured.")
    st.session_state.pop("school_report_preview", None)
    st.session_state.pop("school_report_downloads", None)
    st.stop()

school = st.selectbox("School", schools)
months = report_months(country, school)
if not months:
    st.info("No reporting months are available for this school.")
    st.session_state.pop("school_report_preview", None)
    st.session_state.pop("school_report_downloads", None)
    st.stop()
month = st.selectbox(
    "Reporting month", months, format_func=lambda value: datetime.strptime(value, "%Y-%m").strftime("%B %Y"),
    help="Defaults to the latest month with records for this school.",
)
driver_labels = dict(drivers)
driver_ids = st.multiselect("Include drivers", list(driver_labels), default=list(driver_labels), format_func=driver_labels.get)
selection = (country, school, month, tuple(driver_ids))
preview = st.session_state.get("school_report_preview")
if preview and preview["selection"] != selection:
    st.session_state.pop("school_report_preview", None)
    st.session_state.pop("school_report_downloads", None)
    preview = None

key_suffix = hashlib.sha256(repr(selection).encode("utf-8")).hexdigest()
if st.button("Build preview", type="primary"):
    st.session_state.pop("school_report_preview", None)
    st.session_state.pop("school_report_downloads", None)
    preview = None
    if not driver_ids:
        st.error("Select at least one driver.")
    else:
        with st.spinner("Building the snapshot..."):
            report = build_school_report(country, school, month, driver_ids)
        for driver in report.drivers:
            st.session_state[f"report_note_{key_suffix}_{driver.driver_id}"] = driver.note
        st.session_state[f"report_coach_note_{key_suffix}"] = ""
        preview = {"selection": selection, "report": report}
        st.session_state["school_report_preview"] = preview


@st.fragment
def render_report_preview(report, selection, key_suffix):
    country, school, month, _ = selection
    st.subheader("Report preview")
    st.caption(f"{school} · {country.title()} · {month}")
    notes = {}
    for driver in report.drivers:
        with st.container(border=True, key=f"mwm_card_report_{driver.driver_id}"):
            st.subheader(driver.title)
            rows = []
            for measure in driver.measures:
                current, change, reference = measure_cells(measure)
                name = f"{measure.role}: {measure.label}"
                if measure.description:
                    name += f" ({measure.description})"
                rows.append({
                    "Measure": name,
                    f"Current month ({month})": current,
                    "Change from previous observation": change,
                    "Target / reference": reference,
                })
            st.table(pd.DataFrame(rows))
            notes[driver.driver_id] = st.text_area(
                f"Summary: {driver.title}", key=f"report_note_{key_suffix}_{driver.driver_id}",
                max_chars=1500, help="Edit the factual summary before exporting.",
            )
    coach_note = st.text_area(
        "A note from your coach (optional)", key=f"report_coach_note_{key_suffix}", max_chars=1500,
    )
    st.caption(REPORT_FOOTNOTE)
    fingerprint = (selection, tuple(notes.items()), coach_note)
    saved = st.session_state.get("school_report_downloads")
    if saved and saved["fingerprint"] != fingerprint:
        st.session_state.pop("school_report_downloads", None)
        saved = None

    if st.button("Prepare downloads"):
        edited = with_report_notes(report, notes, coach_note)
        with st.spinner("Preparing downloads..."):
            saved = {"fingerprint": fingerprint, "html": report_html(edited), "pdf": report_pdf(edited)}
        st.session_state["school_report_downloads"] = saved
    if saved:
        html_column, pdf_column = st.columns(2)
        html_column.download_button(
            "Download HTML", saved["html"], file_name=report_filename(country, school, "html"),
            mime="text/html", on_click="ignore",
        )
        pdf_column.download_button(
            "Download A4 PDF", saved["pdf"], file_name=report_filename(country, school, "pdf"),
            mime="application/pdf", on_click="ignore",
        )


if preview:
    render_report_preview(preview["report"], selection, key_suffix)
