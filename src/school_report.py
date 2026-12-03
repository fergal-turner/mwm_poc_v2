"""School-level monthly snapshots and self-contained report downloads."""

import html
import io
import re
import textwrap
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from dashboard_data import LEVELS, load_config, outcome_series
from db import load_data
from theme import Colors


ROLES = (
    ("outcome", "Outcome"),
    ("implementation_quality", "Quality"),
    ("implementation_quantity", "Quantity"),
)
REPORT_FOOTNOTE = (
    "Values are monthly means of available records. Changes compare the selected month with the "
    "most recent earlier month with data, which may involve different people. They do not establish "
    "cause. Small groups are included. References are configured values, not automatic "
    "pass/fail grades; check their intended period and units. References based on non-mean reporting "
    "calculations are not compared with monthly means."
)


@dataclass(frozen=True)
class Measure:
    role: str
    label: str
    description: str
    current: float | None = None
    status: str = "No data"
    previous: float | None = None
    previous_month: str | None = None
    reference: float | None = None
    comparable: bool = False


@dataclass(frozen=True)
class DriverSnapshot:
    driver_id: str
    title: str
    measures: tuple[Measure, ...]
    note: str


@dataclass(frozen=True)
class SchoolReport:
    country: str
    school: str
    month: str
    generated: date
    drivers: tuple[DriverSnapshot, ...]
    coach_note: str = ""


def school_options(country):
    schools = set()
    for level in LEVELS:
        rows = load_data(
            f"combined_{level}_level", country, columns="school_id",
            order="id", not_null=("school_id",),
        )
        if not rows.empty:
            schools.update(str(value) for value in rows["school_id"].dropna())
    return sorted(school for school in schools if school.strip() and school != "average")


def report_months(country, school):
    """Return observed school months, newest first."""
    months = set()
    for level in LEVELS:
        rows = load_data(
            f"combined_{level}_level", country, columns="date_time", order="id",
            equals=(("school_id", school),), not_null=("date_time",),
        )
        if not rows.empty:
            dates = pd.to_datetime(rows["date_time"], format="%Y-%m", errors="raise")
            months.update(dates.dropna().dt.strftime("%Y-%m"))
    return sorted(months, reverse=True)


def report_drivers():
    drivers = load_data("drivers", columns="driver_id,label")
    if drivers.empty:
        return []
    if drivers["driver_id"].duplicated().any():
        raise ValueError("Driver configuration contains duplicate IDs.")
    return [
        (row.driver_id, row.label if isinstance(row.label, str) and row.label.strip() else row.driver_id)
        for row in drivers.itertuples(index=False)
    ]


def _number(value):
    return f"{value:.2f}"


def measure_cells(measure):
    current = _number(measure.current) if measure.current is not None else measure.status
    change = "Not available"
    if measure.current is not None and measure.previous is not None:
        delta = round(measure.current - measure.previous, 2)
        change = f"{delta:+.2f} ({measure.previous_month})" if delta else f"0.00 ({measure.previous_month})"
    reference = "Not set"
    if measure.reference is not None:
        reference = _number(measure.reference)
        if not measure.comparable:
            reference += " (different basis)"
    return current, change, reference


def _summary(measures):
    changes, references = [], []
    for measure in measures:
        if measure.current is None:
            changes.append(f"{measure.label}: {measure.status.lower()} for the selected month")
            continue
        if measure.previous is None:
            changes.append(f"{measure.label}: no earlier month with data")
        else:
            delta = round(measure.current - measure.previous, 2)
            if delta == 0:
                changes.append(f"{measure.label}: unchanged since {measure.previous_month}")
            else:
                direction = "rose" if delta > 0 else "fell"
                changes.append(f"{measure.label}: {direction} {_number(abs(delta))} since {measure.previous_month}")
        if measure.reference is not None and measure.comparable:
            difference = round(measure.current - measure.reference, 2)
            relation = "at" if difference == 0 else ("above" if difference > 0 else "below")
            references.append(f"{measure.label}: {relation} its reference of {_number(measure.reference)}")
    change_text = "; ".join(changes) or "No indicators are configured"
    reference_text = "; ".join(references) or "No reference comparisons are available for this month"
    return f"Change: {change_text}.\nReference: {reference_text}."


def build_school_report(country, school, month, driver_ids):
    """Calculate selected-month means from one school's native-level records."""
    driver_ids = tuple(driver_ids)
    if not country or not school or school == "average":
        raise ValueError("Select a country and an individual school.")
    if not driver_ids or len(set(driver_ids)) != len(driver_ids):
        raise ValueError("Select at least one driver, without duplicates.")
    try:
        selected_month = pd.to_datetime(month, format="%Y-%m", errors="raise")
    except (TypeError, ValueError) as exc:
        raise ValueError("Select a reporting month in YYYY-MM format.") from exc
    if selected_month.strftime("%Y-%m") != month:
        raise ValueError("Select a reporting month in YYYY-MM format.")

    indicators, links = load_config()
    drivers = dict(report_drivers())
    if any(driver_id not in drivers for driver_id in driver_ids):
        raise ValueError("A selected driver is not configured.")
    required = {"driver_id", "indicator_id", "role", "report_agg", "benchmark"}
    if not links.empty and not required.issubset(links.columns):
        raise ValueError("Driver indicator configuration is missing report fields.")
    configured = links.loc[
        links["driver_id"].isin(driver_ids) & links["role"].isin([role for role, _ in ROLES])
    ].copy() if not links.empty else pd.DataFrame(columns=list(required))
    if configured.duplicated(["driver_id", "role"]).any():
        raise ValueError("Each driver can have only one configured indicator per report role.")

    metadata = indicators.loc[indicators["active"] == True].copy()
    if metadata["id"].duplicated().any():
        raise ValueError("Indicator configuration contains duplicate active IDs.")
    metadata = metadata.set_index("id")
    for indicator in configured["indicator_id"]:
        if indicator not in metadata.index or metadata.at[indicator, "level"] not in LEVELS:
            raise ValueError(f"Indicator {indicator!r} has missing, inactive, or unsupported metadata.")

    frames = {}
    for level in LEVELS:
        ids = list(dict.fromkeys(
            indicator for indicator in configured["indicator_id"] if metadata.at[indicator, "level"] == level
        ))
        if ids:
            frames[level] = load_data(
                f"combined_{level}_level", country, columns=",".join(["date_time"] + ids),
                order="id", equals=(("school_id", school),),
            )

    snapshots = []
    for driver_id in driver_ids:
        driver_links = configured.loc[configured["driver_id"] == driver_id].set_index("role")
        measures = []
        for role, label in ROLES:
            if role not in driver_links.index:
                measures.append(Measure(label, f"{label} not configured", ""))
                continue
            config = driver_links.loc[role]
            indicator = config["indicator_id"]
            info = metadata.loc[indicator]
            name = info["label"] if isinstance(info["label"], str) and info["label"].strip() else indicator
            description = info["description"] if isinstance(info["description"], str) else ""
            reference = float(config["benchmark"]) if pd.notna(config["benchmark"]) else None
            method = config["report_agg"]
            comparable = isinstance(method, str) and method.strip().lower() == "mean"
            series = outcome_series(frames[info["level"]], indicator)
            current, previous, prior_month, status = None, None, None, "No data"
            if not series.empty:
                current_rows = series.loc[series["month"] == selected_month]
                if not current_rows.empty:
                    row = current_rows.iloc[0]
                    if pd.notna(row["value"]):
                        current, status = float(row["value"]), "Available"
                prior = series.loc[(series["month"] < selected_month) & series["value"].notna()]
                if current is not None and not prior.empty:
                    last = prior.iloc[-1]
                    previous, prior_month = float(last["value"]), last["month"].strftime("%b %Y")
            measures.append(Measure(label, name, description, current, status, previous, prior_month, reference, comparable))
        measures = tuple(measures)
        snapshots.append(DriverSnapshot(driver_id, drivers[driver_id], measures, _summary(measures)))
    return SchoolReport(country, school, month, date.today(), tuple(snapshots))


def with_report_notes(report, notes, coach_note):
    """Return a report containing the user's edits, without mutating its data."""
    return replace(
        report,
        drivers=tuple(replace(driver, note=notes[driver.driver_id]) for driver in report.drivers),
        coach_note=coach_note,
    )


def report_html(report):
    escape = html.escape
    sections = []
    for driver in report.drivers:
        rows = []
        for measure in driver.measures:
            current, change, reference = measure_cells(measure)
            rows.append(
                f'<tr><th scope="row"><small>{escape(measure.role)}</small><br>'
                f'{escape(measure.label)}<br><small>{escape(measure.description)}</small></th>'
                f'<td data-label="Current month">{escape(current)}</td>'
                f'<td data-label="Change from previous observation">{escape(change)}</td>'
                f'<td data-label="Target / reference">{escape(reference)}</td></tr>'
            )
        sections.append(
            f'<section><h2>{escape(driver.title)}</h2><table><thead><tr>'
            '<th scope="col">Measure</th><th scope="col">Current month</th>'
            '<th scope="col">Change from previous observation</th><th scope="col">Target / reference</th>'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table>'
            f'<div class="note"><h3>Summary</h3><p>{escape(driver.note)}</p></div></section>'
        )
    coach_note = (
        f'<section><h2>A note from your coach</h2><p class="preserve">{escape(report.coach_note)}</p></section>'
        if report.coach_note.strip() else ""
    )
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>School snapshot</title>
<style>
@page {{ size: A4; margin: 15mm; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #e3e0d7; color: #222221; font: 16px/1.5 Arial, sans-serif; }}
main {{ max-width: 860px; margin: auto; padding: 24px; }}
header, section {{ background: #faf9f5; padding: 22px; margin-bottom: 16px; border-radius: 8px; }}
h1, h2, h3 {{ line-height: 1.2; margin: 0 0 12px; overflow-wrap: anywhere; }}
h1 {{ font-size: 1.8rem; }} h2 {{ font-size: 1.3rem; }} h3 {{ font-size: 1rem; }}
p {{ margin: 8px 0; overflow-wrap: anywhere; }} .eyebrow {{ color: #007f79; font-weight: bold; }}
table {{ border-collapse: collapse; width: 100%; font-size: .9rem; }}
th, td {{ border-bottom: 1px solid #d9d9d9; padding: 9px; text-align: left; vertical-align: top; overflow-wrap: anywhere; }}
thead {{ background: #eeece6; }} small {{ color: #555; }}
.note {{ margin-top: 16px; background: white; border-left: 3px solid #2f8a63; padding: 12px; }}
.note p, .preserve {{ white-space: pre-wrap; }} .footnote {{ font-size: .85rem; }}
@media (max-width: 600px) {{ thead {{ display: none; }} tr, th, td {{ display: block; }}
  tr {{ padding: 8px 0; border-bottom: 1px solid #bbb; }} th, td {{ border: 0; padding: 3px 4px; }}
  td::before {{ content: attr(data-label) ": "; font-weight: bold; }} }}
@media print {{ body {{ background: white; }} main {{ padding: 0; }} section {{ break-inside: avoid; }} }}
</style></head><body><main>
<header><p class="eyebrow">Measuring What Matters</p><h1>School snapshot</h1>
<p>School: {escape(report.school)}<br>Country: {escape(report.country.title())}<br>
Reporting month: {escape(report.month)}<br>Generated: {report.generated.isoformat()}</p>
<p>Synthetic-data demonstration only.</p></header>
{''.join(sections)}{coach_note}
<section class="footnote"><h2>About these figures</h2><p>{escape(REPORT_FOOTNOTE)}</p></section>
</main></body></html>"""
    return document.encode("utf-8")


def report_pdf(report):
    """Render the table and full notes to A4, continuing onto additional pages as needed."""
    output = io.BytesIO()
    with PdfPages(output) as pdf:
        fig = None
        y = 0

        def new_page():
            nonlocal fig, y
            if fig is not None:
                pdf.savefig(fig)
            fig = Figure(figsize=(8.27, 11.69), facecolor="white")
            fig.text(0.06, 0.965, "MEASURING WHAT MATTERS  |  SCHOOL SNAPSHOT",
                     fontsize=10, weight="bold", color=Colors.dark_blue, parse_math=False)
            heading = f"School: {report.school}   Country: {report.country.title()}   Month: {report.month}"
            fig.text(0.06, 0.945, textwrap.shorten(heading, width=90, placeholder="..."),
                     fontsize=8, parse_math=False)
            y = 0.92

        def lines(text, width):
            return [line for paragraph in text.split("\n") for line in
                    (textwrap.wrap(paragraph, width=width, break_long_words=True) or [""])]

        def write(text, width=65, size=9, bold=False, color=Colors.grey_1000):
            nonlocal y
            for line in lines(text, width):
                if y < 0.06:
                    new_page()
                fig.text(0.06, y, line, fontsize=size, weight="bold" if bold else "normal",
                         color=color, va="top", parse_math=False)
                y -= 0.017 if size <= 9 else 0.023

        def row_columns(values):
            return [lines(value, width) for value, width in zip(values, (28, 12, 16, 12))]

        def table_row(values, bold=False):
            nonlocal y
            columns = row_columns(values)
            height = max(map(len, columns)) * 0.016 + 0.006
            if y - height < 0.06:
                new_page()
            for x, column in zip((0.06, 0.42, 0.58, 0.79), columns):
                for index, line in enumerate(column):
                    fig.text(x, y - index * 0.016, line, fontsize=8,
                             weight="bold" if bold else "normal", va="top", parse_math=False)
            y -= height
            fig.add_artist(Line2D([0.06, 0.94], [y + 0.003, y + 0.003],
                                  transform=fig.transFigure, color=Colors.grey_300, linewidth=0.5))

        new_page()
        write(f"Generated: {report.generated.isoformat()}  |  Synthetic-data demonstration only.", color=Colors.grey_700)
        y -= 0.01
        for driver in report.drivers:
            header = ("Measure", "Current month", "Change from previous", "Target / reference")
            rows = []
            for measure in driver.measures:
                label = f"{measure.role}: {measure.label}"
                if measure.description:
                    label += f"\n{measure.description}"
                rows.append((label, *measure_cells(measure)))
            table_height = sum(max(map(len, row_columns(row))) * 0.016 + 0.006 for row in [header] + rows)
            height = len(lines(driver.title, 48)) * 0.023 + table_height + (len(lines(driver.note, 65)) + 1) * 0.017 + 0.015
            if y - height < 0.06 and height <= 0.86 and y < 0.90:
                new_page()
            write(driver.title, width=48, size=12, bold=True, color=Colors.dark_blue)
            table_row(header, bold=True)
            for row in rows:
                table_row(row)
            write("Summary", bold=True)
            write(driver.note)
            y -= 0.015
        if report.coach_note.strip():
            write("A note from your coach", size=11, bold=True)
            write(report.coach_note)
            y -= 0.01
        write("About these figures", size=10, bold=True)
        write(REPORT_FOOTNOTE)
        pdf.savefig(fig)
    return output.getvalue()


def report_filename(country, school, extension):
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", f"{country}-{school}").strip("-")[:80]
    return f"school-report-{slug or 'download'}.{extension}"
