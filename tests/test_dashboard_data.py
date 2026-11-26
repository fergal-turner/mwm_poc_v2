import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dashboard_data import (
    average_first, configured_sub_indicators, disaggregation, disaggregation_observations,
    get_driver_data, load_driver_info, outcome_config, outcome_series, reach_metrics, wide_table,
)
from dashboard_charts import disaggregation_violins, plot_cio_quadrants, plotly_dotplot
from theme import Colors, UI_THEMES


class DashboardDataTests(unittest.TestCase):
    def test_reach_counts_native_observations_and_previous_month(self):
        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "active": True},
            {"id": "quality", "level": "teacher", "active": True},
            {"id": "sessions", "level": "school", "active": True},
        ])
        summaries = {
            "child": pd.DataFrame([
                {"school_id": "S1", "child_id": "C1", "teacher_id": "T1",
                 "year_month": "2026-02", "date_time": "2026-01-01", "score": 2},
                {"school_id": "S1", "child_id": "C1", "teacher_id": "T1",
                 "year_month": None, "date_time": "2026-01-15", "score": 3},
                {"school_id": "S2", "child_id": "C1", "teacher_id": None,
                 "year_month": "2026-02", "score": None},
            ]),
            "teacher": pd.DataFrame([
                {"school_id": "S1", "teacher_id": "T1", "year_month": "2026-02", "quality": 5},
            ]),
            "school": pd.DataFrame([
                {"school_id": "S2", "year_month": "2026-02", "sessions": 0},
            ]),
        }
        result = reach_metrics(summaries, indicators, pd.Timestamp("2026-03-10"))
        self.assertEqual((result["schools"], result["teachers"], result["children"]), (2, 1, 2))
        self.assertEqual(result["data_points"], 4)
        self.assertEqual(result["last_month_points"], 3)
        self.assertEqual(result["latest_month"], "2026-02")

    def test_trend_preserves_gaps_and_disaggregation_uses_latest_period(self):
        frame = pd.DataFrame([
            {"date_time": "2025-01", "score": 2, "sex": "female"},
            {"date_time": "2025-01", "score": 4, "sex": "male"},
            {"date_time": "2025-03", "score": 8, "sex": "female"},
            {"date_time": "2025-03", "score": None, "sex": "male"},
        ])
        trend = outcome_series(frame, "score")
        self.assertEqual(trend["value"].iloc[0], 3)
        self.assertTrue(pd.isna(trend["value"].iloc[1]))
        self.assertEqual(trend["count"].iloc[2], 1)
        groups = disaggregation(frame, "score", "sex", "2025-03")
        self.assertEqual(groups.to_dict("records"), [{"group": "female", "value": 8.0, "count": 1}])
        self.assertTrue(disaggregation(frame, "score", "age_group", "2025-03").empty)

    def test_outcome_data_rejects_invalid_values_and_months(self):
        for row in ({"date_time": "2025-01", "score": "invalid"},
                    {"date_time": "invalid", "score": 1}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                outcome_series(pd.DataFrame([row]), "score")

    def test_sub_indicators_require_explicit_parent_link(self):
        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "label": "Score", "description": "",
             "active": True, "columns": "raw_item"},
            {"id": "part", "level": "child", "label": "Part", "description": "", "active": True},
        ])
        links = pd.DataFrame([
            {"role": "outcome", "indicator_id": "score", "parent_indicator_id": None},
            {"role": "outcome", "indicator_id": "score", "parent_indicator_id": None},
            {"role": "sub_indicator", "indicator_id": "part", "parent_indicator_id": "score"},
        ])
        self.assertEqual(outcome_config(links, indicators)["indicator_id"].tolist(), ["score"])
        self.assertEqual(configured_sub_indicators(links, "score"), ["part"])
        self.assertEqual(configured_sub_indicators(links, "other"), [])
        with self.assertRaisesRegex(ValueError, "parent_indicator_id"):
            configured_sub_indicators(links.drop(columns="parent_indicator_id"), "score")

    def test_driver_metadata_is_part_of_cached_data(self):
        plot = pd.DataFrame([{"driver": "d_01", "school_id": "S1"}])
        bench = pd.DataFrame([
            {"driver_id": "d_01", "role": "implementation_quality", "benchmark": 1, "indicator_id": "quality"},
            {"driver_id": "d_01", "role": "implementation_quantity", "benchmark": 2, "indicator_id": "quantity"},
        ]).set_index(["driver_id", "role"])
        metadata = pd.DataFrame([{"driver_id": "d_01", "label": "Driver", "description": "First"}]).set_index("driver_id")
        self.assertEqual(get_driver_data("d_01", plot, bench, metadata)[1], 1)
        bench.loc[("d_01", "implementation_quality"), "benchmark"] = 3
        self.assertEqual(get_driver_data("d_01", plot, bench, metadata)[1], 3)

    def test_driver_lookup_surfaces_database_errors(self):
        load_driver_info.clear()
        with patch("dashboard_data.load_data", side_effect=RuntimeError("database unavailable")):
            with self.assertRaisesRegex(RuntimeError, "database unavailable"):
                load_driver_info()

    def test_wide_table_preserves_average_first(self):
        table = pd.DataFrame([
            {"school_id": "S1", "variable": "score", "variable_level": "outcome", "value": 4},
            {"school_id": "average", "variable": "score", "variable_level": "outcome", "value": 3},
            {"school_id": "S1", "variable": "context", "variable_level": "context", "value": 1},
            {"school_id": "average", "variable": "context", "variable_level": "context", "value": 2},
        ])
        result = average_first(wide_table(table, "school_id"))
        self.assertEqual(result.index.tolist(), ["average", "S1"])
        self.assertEqual(result.iloc[0].tolist(), [2, 3])


class DashboardChartsTests(unittest.TestCase):
    def test_violin_plots_each_valid_observation_in_the_selected_month(self):
        frame = pd.DataFrame([
            {"date_time": "2025-01", "score": 99, "sex": "female"},
            {"date_time": "2025-03", "score": 1, "sex": " female "},
            {"date_time": "2025-03", "score": 3, "sex": "female"},
            {"date_time": "2025-03", "score": 5, "sex": "male"},
            {"date_time": "2025-03", "score": None, "sex": "male"},
            {"date_time": "2025-03", "score": 7, "sex": None},
            {"date_time": "2025-03", "score": 8, "sex": " "},
        ])
        observations = disaggregation_observations(frame, "score", "sex", "2025-03")
        fig = disaggregation_violins(observations, UI_THEMES["Light"])
        self.assertEqual(len(fig.data), 2)
        self.assertEqual(list(fig.data[0].x), [1, 3])
        self.assertEqual(list(fig.data[1].x), [5])
        self.assertEqual(fig.data[0].y[0], "Female (n=2)")
        self.assertTrue(all(trace.points == "all" for trace in fig.data))

    def test_driver_plot_uses_selected_school_and_theme(self):
        values = pd.DataFrame({
            "school_id": ["average", "S1", "S2"],
            "implementation_quality": [2, 3, 1],
            "implementation_quantity": [1, 2, 3],
        })
        figure = plotly_dotplot(values, "S1", UI_THEMES["Dark"], qual_benchmark=2, quant_benchmark=3)
        self.assertEqual(list(figure.data[0].marker.color), [Colors.medium_green, Colors.dark_green, Colors.medium_green])
        self.assertEqual(list(figure.data[0].marker.opacity), [1, 1, 0.4])
        self.assertEqual(figure.layout.font.color, UI_THEMES["Dark"]["chart_text"])
        self.assertEqual(len(figure.layout.shapes), 2)

    def test_cio_quadrants_keep_context_and_baseline_shapes(self):
        rows = []
        for context in ("None", "disability"):
            for quality, quantity, outcome in [
                ("Low", "Low", 1), ("Low", "High", 2),
                ("High", "Low", 3), ("High", "High", 4),
            ]:
                rows.append({"context": context, "implementation_quality": quality,
                             "implementation_quantity": quantity, "outcome": outcome, "schools": 10})
        figure = plot_cio_quadrants(pd.DataFrame(rows), "disability", UI_THEMES["Light"])
        self.assertEqual(len(figure.layout.shapes), 10)
        self.assertEqual(figure.layout.font.color, UI_THEMES["Light"]["chart_text"])


class DashboardNavigationTests(unittest.TestCase):
    def test_homepage_and_lazy_outcome_tabs(self):
        from streamlit.testing.v1 import AppTest

        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "label": "Score", "description": "A score", "active": True},
            {"id": "attendance", "level": "child", "label": "Attendance", "description": "", "active": True},
            {"id": "part", "level": "child", "label": "Part", "description": "", "active": True},
        ])
        links = pd.DataFrame([
            {"indicator_id": "score", "role": "outcome"},
            {"indicator_id": "attendance", "role": "outcome"},
            {"indicator_id": "part", "role": "sub_indicator", "parent_indicator_id": "score"},
        ])
        frame = pd.DataFrame([
            {"date_time": "2025-01", "school_id": "S1", "sex": "female",
             "age_group": "6-8", "disability": "no", "displacement_status": "host",
             "score": 2, "attendance": 0.5, "part": 1},
            {"date_time": "2025-03", "school_id": "S1", "sex": "female",
             "age_group": "6-8", "disability": "no", "displacement_status": "host",
             "score": 4, "attendance": 0.8, "part": 3},
        ])
        summaries = {
            "child": pd.DataFrame([{"school_id": "S1", "child_id": "C1", "teacher_id": "T1",
                                    "year_month": "2025-03", "score": 4, "attendance": 0.8, "part": 3}]),
            "teacher": pd.DataFrame(), "school": pd.DataFrame(),
        }
        with patch("dashboard_data.load_config", return_value=(indicators, links)), \
             patch("dashboard_data.load_summaries", return_value=summaries), \
             patch("dashboard_data.load_combined_level", return_value=frame):
            app = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "src" / "app.py"), default_timeout=30
            ).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.title[0].value, "Measuring What Matters")
            app.switch_page("pages/03_outcomes.py").run()
            self.assertFalse(app.exception)
            self.assertEqual([tab.label for tab in app.tabs], ["Score", "Attendance"])
            self.assertEqual(app.metric[0].value, "4.00")
            self.assertIn("**Part**", [item.value for item in app.markdown])
            app.session_state["outcome_tab"] = "Attendance"
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "0.80")
            self.assertNotIn("**Part**", [item.value for item in app.markdown])


if __name__ == "__main__":
    unittest.main()
