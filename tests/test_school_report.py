import re
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from db import load_data
from school_report import (
    DriverSnapshot, Measure, SchoolReport, build_school_report, measure_cells,
    report_filename, report_html, report_months, report_pdf, school_options, with_report_notes,
)


class SchoolReportTests(unittest.TestCase):
    def setUp(self):
        self.indicators = pd.DataFrame([
            {"id": "q", "level": "teacher", "label": "Quality", "description": "Score (0-100)", "active": True},
            {"id": "n", "level": "school", "label": "Sessions", "description": "Sessions per month", "active": True},
            {"id": "score", "level": "child", "label": "Literacy", "description": "Score (0-100)", "active": True},
        ])
        self.links = pd.DataFrame([
            {"driver_id": "d1", "role": "implementation_quantity", "indicator_id": "n",
             "benchmark": 2, "report_agg": "sum"},
            {"driver_id": "d1", "role": "implementation_quality", "indicator_id": "q",
             "benchmark": 3, "report_agg": "mean"},
            {"driver_id": "d1", "role": "outcome", "indicator_id": "score",
             "benchmark": None, "report_agg": "change_from_baseline"},
        ])
        self.frames = {
            "combined_child_level": pd.DataFrame(
                [{"date_time": "2025-01", "score": value} for value in (1, 2, 3, 4, 5)]
                + [{"date_time": "2025-02", "score": value} for value in (100, 101)]
                + [{"date_time": "2025-04", "score": value} for value in (5, 6, 7, 8, 9)]
            ),
            "combined_teacher_level": pd.DataFrame(
                [{"date_time": month, "q": value} for month, value in
                 [("2025-01", 2)] * 5 + [("2025-02", 8)] + [("2025-04", 4)] * 5]
            ),
            "combined_school_level": pd.DataFrame([
                {"date_time": "2025-01", "n": 2}, {"date_time": "2025-04", "n": 6},
            ]),
        }

    def build(self, month):
        def fetch(table, country, **kwargs):
            self.assertEqual(country, "syria")
            self.assertEqual(kwargs["equals"], (("school_id", "S1"),))
            self.assertEqual(kwargs["order"], "id")
            return self.frames[table]
        with patch("school_report.load_config", return_value=(self.indicators, self.links)), \
             patch("school_report.report_drivers", return_value=[("d1", "Driver")]), \
             patch("school_report.load_data", side_effect=fetch) as loader:
            report = build_school_report("syria", "S1", month, ["d1"])
        self.assertEqual(loader.call_count, 3)
        return report

    def test_monthly_snapshot_includes_small_previous_observations(self):
        report = self.build("2025-04")
        driver = report.drivers[0]
        self.assertEqual([row.role for row in driver.measures], ["Outcome", "Quality", "Quantity"])
        outcome, quality, quantity = driver.measures
        self.assertEqual((outcome.current, outcome.previous, outcome.previous_month), (7, 100.5, "Feb 2025"))
        self.assertEqual(measure_cells(outcome), ("7.00", "-93.50 (Feb 2025)", "Not set"))
        self.assertEqual(measure_cells(quality), ("4.00", "-4.00 (Feb 2025)", "3.00"))
        self.assertEqual(measure_cells(quantity), ("6.00", "+4.00 (Jan 2025)", "2.00 (different basis)"))
        self.assertIn("Literacy: fell 93.50 since Feb 2025", driver.note)
        self.assertIn("Quality: above its reference of 3.00", driver.note)
        self.assertNotIn("Sessions: above", driver.note)

    def test_small_current_groups_are_included_and_missing_months_remain_missing(self):
        outcome, quality, _ = self.build("2025-02").drivers[0].measures
        self.assertEqual(measure_cells(outcome), ("100.50", "+97.50 (Jan 2025)", "Not set"))
        self.assertEqual(measure_cells(quality), ("8.00", "+6.00 (Jan 2025)", "3.00"))
        missing = self.build("2025-03").drivers[0].measures[0]
        self.assertEqual(measure_cells(missing), ("No data", "Not available", "Not set"))

    def test_absent_roles_and_invalid_configuration(self):
        links = self.links.loc[self.links["role"] == "outcome"]
        with patch("school_report.load_config", return_value=(self.indicators, links)), \
             patch("school_report.report_drivers", return_value=[("d1", "Driver")]), \
             patch("school_report.load_data", return_value=pd.DataFrame()):
            report = build_school_report("syria", "S1", "2025-04", ["d1"])
            self.assertEqual(len(report.drivers[0].measures), 3)
            self.assertEqual(report.drivers[0].measures[1].label, "Quality not configured")
            with self.assertRaises(ValueError):
                build_school_report("syria", "S1", "2025-04", [])
            with self.assertRaises(ValueError):
                build_school_report("syria", "S1", "2025-04-01", ["d1"])
        duplicate = pd.concat([self.links, self.links.iloc[[0]]], ignore_index=True)
        with patch("school_report.load_config", return_value=(self.indicators, duplicate)), \
             patch("school_report.report_drivers", return_value=[("d1", "Driver")]):
            with self.assertRaisesRegex(ValueError, "only one"):
                build_school_report("syria", "S1", "2025-04", ["d1"])

    def test_school_list_includes_all_native_levels(self):
        def fetch(table, country, **kwargs):
            self.assertEqual(country, "syria")
            self.assertEqual(kwargs["columns"], "school_id")
            return pd.DataFrame({"school_id": {
                "combined_child_level": ["C", "average"],
                "combined_teacher_level": ["T", "C"],
                "combined_school_level": ["S", None],
            }[table]})
        with patch("school_report.load_data", side_effect=fetch):
            self.assertEqual(school_options("syria"), ["C", "S", "T"])

    def test_month_options_use_school_and_country_filters(self):
        def fetch(table, country, **kwargs):
            self.assertEqual(country, "syria")
            self.assertEqual(kwargs["equals"], (("school_id", "S1"),))
            return pd.DataFrame({"date_time": {
                "combined_child_level": ["2025-01", "2025-03"],
                "combined_teacher_level": ["2025-02"],
                "combined_school_level": ["2025-01"],
            }[table]})
        with patch("school_report.load_data", side_effect=fetch):
            self.assertEqual(report_months("syria", "S1"), ["2025-03", "2025-02", "2025-01"])

    def test_exports_escape_user_notes_and_pdf_paginates(self):
        report = SchoolReport(
            "<script>bad</script>", 'S"<school>', "2025-04", date(2026, 1, 1),
            (DriverSnapshot("d1", '<img src=x onerror="bad">',
                            (Measure("Outcome", "Score", "A & B", 5, "Available"),), "Original"),),
        )
        edited = with_report_notes(report, {"d1": "<script>edit</script>\n" + ("Long note. " * 400)}, "Coach & school")
        self.assertEqual(report.drivers[0].note, "Original")
        document = report_html(edited).decode("utf-8")
        self.assertNotIn("<script>edit</script>", document)
        self.assertIn("&lt;script&gt;edit&lt;/script&gt;", document)
        self.assertIn("Coach &amp; school", document)
        self.assertIn("A &amp; B", document)
        self.assertIn("@media (max-width: 600px)", document)
        self.assertIn("default-src 'none'", document)
        self.assertLess(document.index("Current month</th>"), document.index("Change from previous observation</th>"))
        self.assertLess(document.index("Change from previous observation</th>"), document.index("Target / reference</th>"))
        pdf = report_pdf(edited)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        match = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)", pdf)
        self.assertIsNotNone(match)
        self.assertAlmostEqual(float(match.group(1)), 595.44, places=1)
        self.assertAlmostEqual(float(match.group(2)), 841.68, places=1)
        pages = re.search(rb"/Type /Pages /Kids \[.*?\] /Count (\d+)", pdf, re.DOTALL)
        self.assertIsNotNone(pages)
        self.assertGreater(int(pages.group(1)), 1)
        self.assertNotIn("/", report_filename("../syria", "../school", "pdf"))
        self.assertNotIn("\\", report_filename("../syria", "../school", "pdf"))

    def test_database_query_applies_country_and_school_filters(self):
        query = MagicMock()
        query.execute.return_value = Mock(data=[])
        for method in ("ilike", "eq", "order", "range"):
            getattr(query, method).return_value = query
        client = Mock()
        client.schema.return_value.table.return_value.select.return_value = query
        load_data.clear()
        with patch("db.get_client", return_value=client):
            load_data("combined_child_level", "syria", columns="date_time,score",
                      equals=(("school_id", "S1"),))
        client.schema.assert_called_once_with("data")
        query.ilike.assert_called_once_with("country", "syria")
        query.eq.assert_called_once_with("school_id", "S1")
        load_data.clear()


class SchoolReportPageTests(unittest.TestCase):
    def test_preview_edit_export_and_selection_change(self):
        from streamlit.testing.v1 import AppTest

        report = SchoolReport("syria", "S1", "2025-04", date(2026, 1, 1), (
            DriverSnapshot("d1", "Driver", (Measure("Outcome", "Score", "", 4, "Available"),), "Original summary"),
        ))
        root = Path(__file__).resolve().parents[1]
        with patch("school_report.school_options", return_value=["S1", "S2"]), \
             patch("school_report.report_drivers", return_value=[("d1", "Driver")]), \
             patch("school_report.report_months", return_value=["2025-04", "2025-01"]), \
             patch("school_report.build_school_report", return_value=report) as build:
            app = AppTest.from_file(
                str(root / "src" / "pages" / "04_school_report.py"), default_timeout=30,
            ).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title[0].value, "School snapshot")
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(len(app.table), 1)
            app.text_area[0].set_value("Edited summary").run()
            app.text_area[1].set_value("Coach's note").run()
            app.button[1].click().run()
            self.assertFalse(app.exception)
            saved = app.session_state["school_report_downloads"]
            self.assertIn(b"Edited summary", saved["html"])
            self.assertIn(b"Coach&#x27;s note", saved["html"])
            self.assertTrue(saved["pdf"].startswith(b"%PDF-"))
            self.assertEqual(len(app.get("download_button")), 2)
            app.text_area[0].set_value("Changed after export").run()
            self.assertEqual(len(app.get("download_button")), 0)
            app.button[1].click().run()
            self.assertEqual(len(app.get("download_button")), 2)
            app.text_area[1].set_value("Changed coach note").run()
            self.assertEqual(len(app.get("download_button")), 0)
            app.button[1].click().run()
            app.selectbox[1].select("S2").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 0)
            self.assertEqual(len(app.table), 0)
            app.multiselect[0].set_value([]).run()
            app.button[0].click().run()
            self.assertIn("Select at least one driver.", [item.value for item in app.error])
            self.assertEqual(build.call_count, 1)


if __name__ == "__main__":
    unittest.main()
