import sys
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dashboard_data import (
    analytics_disaggregation, analytics_reach, analytics_series, average_first,
    configured_sub_indicators, disaggregation, disaggregation_observations,
    get_driver_data, load_driver_info, load_outcome_data,
    outcome_config, outcome_series, reach_metrics, recent_observation_counts, wide_table,
)
from dashboard_charts import disaggregation_lollipops, disaggregation_violins, plot_cio_quadrants, plotly_dotplot
from db import load_data
from theme import Colors, UI_THEMES
from src.build_analytics_tables import (
    build_dashboard_tables, build_cio_table, build_cio_results, build_long_binary_from_frames, rebuild_dashboard_tables,
    _indicator_metadata,
)


class DashboardDataTests(unittest.TestCase):
    def test_recent_observations_count_records_by_level_and_reporting_month(self):
        frames = {
            "summary_child_level": pd.DataFrame([
                {"year_month": "2025-12", "date_time": "2025-11-03"},
                {"year_month": None, "date_time": "2025-11-30T23:30:00-02:00"},
                {"year_month": "2025-11", "date_time": "2025-12-01"},
                {"year_month": "2025-10", "date_time": "2025-11-03"},
            ]),
            "summary_teacher_level": pd.DataFrame([
                {"year_month": "", "date_time": "2025-11-15"},
                {"year_month": None, "date_time": "2025-12-15"},
            ]),
            "summary_school_level": pd.DataFrame(),
        }
        with patch("dashboard_data.load_data", side_effect=lambda table, *args, **kwargs: frames[table]) as load:
            result = recent_observation_counts("syria", pd.Timestamp("2025-12-15"))
        self.assertEqual(result, {
            "child": {"current": 2, "previous": 1},
            "teacher": {"current": 1, "previous": 1},
            "school": {"current": 0, "previous": 0},
        })
        self.assertEqual(load.call_count, 3)
        for call in load.call_args_list:
            self.assertEqual(call.args[1], "syria")
            self.assertEqual(call.kwargs["columns"], "date_time,year_month")
            self.assertIn("year_month.in.(2025-11,2025-12)", call.kwargs["or_filter"])
            self.assertIn("date_time.gte.2025-10-31", call.kwargs["or_filter"])
            self.assertIn("date_time.lt.2026-01-02", call.kwargs["or_filter"])

    def test_dashboard_imports_with_only_src_on_path(self):
        src_path = Path(__file__).resolve().parents[1] / "src"
        script = f"import sys; sys.path.insert(0, {str(src_path)!r}); import dashboard_data"
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", script],
            cwd=src_path, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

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

    def test_dashboard_frames_match_live_calculations(self):
        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "active": True},
            {"id": "part", "level": "child", "active": True},
        ])
        links = pd.DataFrame([
            {"indicator_id": "score", "role": "outcome"},
            {"indicator_id": "part", "role": "sub_indicator"},
        ])
        summaries = {
            "child": pd.DataFrame([
                {"school_id": "S1", "child_id": "C1", "teacher_id": "T1",
                 "year_month": "2025-01", "score": 1, "part": ""},
                {"school_id": "S1", "child_id": "C2", "teacher_id": "T1",
                 "year_month": None, "date_time": None, "score": 2, "part": 0},
            ]),
            "teacher": pd.DataFrame(), "school": pd.DataFrame(),
        }
        frame = pd.DataFrame([
            {"date_time": "2025-01", "score": 1, "part": 3, "sex": " female "},
            {"date_time": "2025-03", "score": 5, "part": 5, "sex": "female"},
            {"date_time": "2025-03", "score": 6, "part": None, "sex": "female"},
            {"date_time": "2025-03", "score": None, "part": 7, "sex": "male"},
        ])
        combined = {"child": frame, "teacher": pd.DataFrame(), "school": pd.DataFrame()}
        tables = build_dashboard_tables("syria", summaries, combined, indicators, links)
        reach = analytics_reach(tables["reach"], tables["observation_counts"], pd.Timestamp("2025-02-01"))
        self.assertEqual((reach["schools"], reach["teachers"], reach["children"], reach["data_points"]), (1, 1, 2, 3))
        self.assertEqual((reach["last_month_points"], reach["latest_month"]), (1, "2025-01"))
        pd.testing.assert_frame_equal(
            analytics_series(tables["outcome_monthly"], "score"),
            outcome_series(frame, "score"), check_dtype=False,
        )
        self.assertEqual(set(tables["outcome_monthly"]["indicator_id"]), {"score", "part"})
        for month in ("2025-03", None):
            expected = disaggregation(frame, "score", "sex", month).reset_index(drop=True)
            actual = analytics_disaggregation(tables["outcome_groups"].query("indicator_id == 'score'"), "sex", month)
            pd.testing.assert_frame_equal(actual, expected, check_dtype=False)

    def test_cio_table_keeps_school_counts_and_contexts(self):
        records = []
        for school, quality, quantity, context, outcome in [
            ("S1", "High", "Low", "High", 4), ("S2", "High", "Low", "Low", 2),
            ("average", 1, 1, 1, 3),
        ]:
            for variable, role, value, binary in [
                ("q", "implementation_quality", 1, quality),
                ("n", "implementation_quantity", 1, quantity),
                ("ctx", "context", 1, context),
                ("score", "outcome", outcome, outcome),
            ]:
                records.append({"country": "syria", "school_id": school, "driver": "d1",
                                "variable": variable, "variable_level": role, "value": value,
                                "value_binary": binary})
        table = build_cio_table(pd.DataFrame(records)).set_index("context")
        self.assertEqual((table.loc["None", "schools"], table.loc["None", "outcome"]), (2, 3))
        self.assertEqual(table.loc["ctx_high", "schools"], 1)

    def test_cio_frames_calculate_values_and_binary_thresholds(self):
        indicators = pd.DataFrame([
            {"id": "q", "driver_level": "implementation_quality", "report_agg": "mean"},
            {"id": "n", "driver_level": "implementation_quantity", "report_agg": "sum"},
            {"id": "score", "driver_level": "outcome", "report_agg": "change_from_baseline"},
        ])
        source = pd.DataFrame([
            {"country": "syria", "school_id": "S1", "round": "baseline", "date_time": "2025-01", "q": 2, "n": 1, "score": 2},
            {"country": "syria", "school_id": "S1", "round": "endline", "date_time": "2025-02", "q": 4, "n": 2, "score": 5},
            {"country": "syria", "school_id": "S2", "round": "baseline", "date_time": "2025-01", "q": 1, "n": 1, "score": 4},
        ])
        long = build_long_binary_from_frames("syria", "school", "d1", indicators, source)
        values = long.set_index(["school_id", "variable"])
        self.assertEqual(values.loc[("S1", "score"), "value"], 3)
        self.assertEqual(values.loc[("S2", "score"), "value"], 4)
        self.assertEqual(values.loc[("S1", "q"), "value_binary"], "High")
        self.assertEqual(values.loc[("S2", "q"), "value_binary"], "Low")
        self.assertEqual(build_cio_table(long).query("context == 'None'")["schools"].sum(), 2)

    def test_cio_metadata_excludes_sub_indicators(self):
        links = [
            {"id": "1", "driver_id": "d1", "indicator_id": "score", "role": "outcome", "report_agg": "mean"},
            {"id": "2", "driver_id": "d1", "indicator_id": "part", "role": "sub_indicator", "report_agg": None},
        ]
        with patch("src.build_analytics_tables._table_exists_with_rows", return_value=True), \
             patch("src.build_analytics_tables.fetch_all", return_value=links):
            result = _indicator_metadata("d1", Mock())
        self.assertEqual(result["id"].tolist(), ["score"])

    def test_analytics_loader_uses_schema_and_stable_order(self):
        query = MagicMock()
        query.execute.return_value = Mock(data=[])
        client = Mock()
        client.schema.return_value.table.return_value.select.return_value = query
        query.ilike.return_value = query
        query.order.return_value = query
        query.range.return_value = query
        load_data.clear()
        with patch("db.get_client", return_value=client):
            load_data("outcome_groups", "syria")
        client.schema.assert_called_once_with("analytics")
        self.assertEqual([call.args[0] for call in query.order.call_args_list],
                         ["country", "indicator_id", "month", "dimension", "group_name"])
        load_data.clear()

    def test_rebuild_uses_single_country_replacement(self):
        indicators = [{"id": "score", "level": "child", "active": True}]
        links = [{"indicator_id": "score", "role": "outcome"}]
        def fetch(client, table, **kwargs):
            expected_schema = "config" if table in ("indicators", "driver_indicators") else "data"
            self.assertEqual(kwargs.get("schema"), expected_schema)
            if table == "indicators":
                return indicators
            if table == "driver_indicators":
                return links
            if table == "summary_child_level":
                return [{"school_id": "S1", "child_id": "C1", "year_month": "2025-01", "score": 1}]
            if table == "combined_child_level":
                return [{"date_time": "2025-01", "score": 1}]
            return []
        client = Mock()
        with patch("src.build_analytics_tables.fetch_all", side_effect=fetch):
            frames = rebuild_dashboard_tables(" Syria ", client)
        client.schema.assert_called_once_with("analytics")
        name, payload = client.schema.return_value.rpc.call_args.args
        self.assertEqual(name, "replace_dashboard_analytics")
        self.assertEqual(payload["p_country"], "syria")
        self.assertEqual(payload["p_reach"][0]["children"], 1)
        self.assertEqual(payload["p_outcome_monthly"][0]["value"], 1)
        self.assertEqual(len(frames["outcome_groups"]), 0)
        client.schema.return_value.rpc.return_value.execute.assert_called_once()

    def test_cio_rebuild_uses_analytics_rpc(self):
        long_table = pd.DataFrame([{"country": "syria", "driver": "d1"}])
        cio_table = pd.DataFrame([{"country": "syria", "driver": "d1", "context": "None"}])
        client = MagicMock()
        client.schema.return_value.table.return_value.select.return_value.eq.return_value.eq.return_value.execute.return_value.data = [
            {"country": "syria", "driver": "d1", "table_name": "none",
             "narrative": "Existing narrative", "generated_at": None}
        ]
        with patch("src.build_analytics_tables.build_long_binary", return_value=long_table), \
             patch("src.build_analytics_tables.build_cio_table", return_value=cio_table):
            build_cio_results("syria", "school", "d1", client)
        client.schema.assert_any_call("analytics")
        rpc = client.schema.return_value.rpc
        self.assertEqual(rpc.call_args.args[0], "replace_analytics_cio")
        rpc.return_value.execute.assert_called_once()
        client.rpc.assert_not_called()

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

    def test_outcome_data_selects_only_needed_columns(self):
        with patch("dashboard_data.load_data", return_value=pd.DataFrame()) as loader:
            load_outcome_data("syria", "child", "score")
            self.assertEqual(loader.call_args.kwargs["columns"],
                             "date_time,score,sex,age_group,disability,displacement_status")
            self.assertEqual(loader.call_args.kwargs["not_null"], ("score",))
            load_outcome_data("syria", "child", "part", include_disaggregations=False)
            self.assertEqual(loader.call_args.kwargs["columns"], "date_time,part")
            self.assertEqual(loader.call_args.kwargs["not_null"], ("part",))

    def test_filtered_loader_paginates_and_caches(self):
        query = MagicMock()
        query.ilike.return_value = query
        query.not_.is_.return_value = query
        query.order.return_value = query
        query.range.return_value = query
        query.execute.side_effect = [Mock(data=[{"score": 1}, {"score": 2}]), Mock(data=[])]
        client = Mock()
        client.schema.return_value.table.return_value.select.return_value = query
        load_data.clear()
        with patch("db.get_client", return_value=client):
            kwargs = {
                "columns": "score", "page_size": 2, "order": "id",
                "not_null": ("score",),
            }
            rows = load_data("combined_child_level", "syria", **kwargs)
            cached = load_data("combined_child_level", "syria", **kwargs)
        self.assertEqual(rows["score"].tolist(), [1, 2])
        self.assertEqual(cached["score"].tolist(), [1, 2])
        self.assertEqual(query.execute.call_count, 2)
        self.assertEqual(client.schema.call_count, 2)
        client.schema.assert_called_with("data")
        query.not_.is_.assert_called_with("score", "null")
        query.range.assert_any_call(0, 1)
        query.range.assert_any_call(2, 3)
        load_data.clear()

    def test_configuration_loader_uses_config_schema(self):
        query = MagicMock()
        query.range.return_value = query
        query.execute.return_value = Mock(data=[])
        client = Mock()
        client.schema.return_value.table.return_value.select.return_value = query
        load_data.clear()
        with patch("db.get_client", return_value=client):
            load_data("indicators")
        client.schema.assert_called_once_with("config")
        load_data.clear()

    def test_unknown_dashboard_table_does_not_fall_back_to_public(self):
        load_data.clear()
        with patch("db.get_client") as client:
            with self.assertRaisesRegex(ValueError, "No dashboard schema"):
                load_data("unknown_table")
            client.assert_not_called()
        load_data.clear()

    def test_disaggregation_all_months_includes_all_valid_observations(self):
        frame = pd.DataFrame([
            {"date_time": "2025-01", "score": 2, "sex": " female "},
            {"date_time": "2025-03", "score": 6, "sex": "female"},
            {"date_time": "2025-03", "score": 6, "sex": "female"},
            {"date_time": "2025-03", "score": 6, "sex": "female"},
            {"date_time": "2025-03", "score": None, "sex": "male"},
        ])
        self.assertEqual(len(disaggregation_observations(frame, "score", "sex", None)), 4)
        self.assertEqual(len(disaggregation_observations(frame, "score", "sex", "2025-03")), 3)
        self.assertEqual(disaggregation(frame, "score", "sex", None).iloc[0]["value"], 5)
        self.assertEqual(disaggregation(frame, "score", "sex", "2025-03").iloc[0]["value"], 6)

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
    def test_homepage_recent_records_and_outcome_status_cards(self):
        from streamlit.testing.v1 import AppTest

        indicators = pd.DataFrame([
            {"id": name, "level": "child", "label": name.title(), "description": "", "active": True}
            for name in ("up", "flat", "down", "single", "missing")
        ])
        links = pd.DataFrame([{"indicator_id": name, "role": "outcome"} for name in indicators["id"]])
        monthly = pd.DataFrame([
            {"indicator_id": name, "month": month, "value": value, "count": 1}
            for name, old, new in (("up", 1, 2), ("flat", 2, 2), ("down", 3, 2))
            for month, value in (("2025-01", old), ("2025-02", new))
        ])
        monthly = pd.concat([monthly, pd.DataFrame([
            {"indicator_id": "single", "month": "2025-02", "value": 2, "count": 1},
        ])], ignore_index=True)
        reach = pd.DataFrame([{"schools": 1, "teachers": 2, "children": 3, "data_points": 4}])
        counts = pd.DataFrame([{"month": "2025-02", "count": 4}])
        recent = {
            "child": {"current": 3, "previous": 1},
            "teacher": {"current": 0, "previous": 2},
            "school": {"current": 1, "previous": 1},
        }
        driver_values = pd.DataFrame([
            {"school_id": "S1", "driver": "d1", "variable_level": role, "value": value}
            for role, value in (("implementation_quality", 3), ("implementation_quantity", 4))
        ])
        driver_links = pd.DataFrame([
            {"driver_id": "d1", "role": role, "indicator_id": role, "benchmark": 2}
            for role in ("implementation_quality", "implementation_quantity")
        ])
        drivers = pd.DataFrame([{"driver_id": "d1", "label": "Driver", "description": ""}])
        with patch("dashboard_data.load_config", return_value=(indicators, links)), \
             patch("dashboard_data.load_dashboard_analytics", return_value=(reach, counts, monthly)), \
             patch("dashboard_data.recent_observation_counts", return_value=recent), \
             patch("dashboard_data.load_all_drivers_data", return_value=(driver_values, driver_links, drivers)), \
             patch("dashboard_data.load_cio_data"), patch("dashboard_data.load_outcome_groups"), \
             patch("school_report.report_drivers"), patch("school_report.school_options", return_value=[]), \
             patch("streamlit.page_link"):
            app = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "src" / "pages" / "00_homepage.py"),
                default_timeout=30,
            ).run()
        self.assertFalse(app.exception)
        metrics = {metric.label: metric.value for metric in app.metric}
        self.assertEqual((metrics["Child records"], metrics["Teacher records"], metrics["School records"]),
                         ("3", "0", "1"))
        captions = [item.value for item in app.caption]
        self.assertTrue(any("Improved: +1.00 vs Jan 2025" in text for text in captions))
        self.assertTrue(any("Unchanged: +0.00 vs Jan 2025" in text for text in captions))
        self.assertTrue(any("Worsened: -1.00 vs Jan 2025" in text for text in captions))
        self.assertTrue(any("no earlier comparison" in text for text in captions))
        self.assertIn("On Track", [item.value for item in app.markdown])
        self.assertIn("No data", [item.value for item in app.markdown])

    def test_outcome_controls_preserve_lazy_detail_and_tab_selection(self):
        from streamlit.testing.v1 import AppTest

        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "label": "Score", "description": "", "active": True},
            {"id": "attendance", "level": "child", "label": "Attendance", "description": "", "active": True},
        ])
        links = pd.DataFrame([
            {"indicator_id": "score", "role": "outcome"},
            {"indicator_id": "attendance", "role": "outcome"},
        ])
        frame = pd.DataFrame([
            {"date_time": "2025-01", "school_id": "S1", "sex": "female", "age_group": "6-8",
             "disability": "no", "displacement_status": "host", "score": 2, "attendance": 0.5},
            {"date_time": "2025-03", "school_id": "S1", "sex": "female", "age_group": "6-8",
             "disability": "no", "displacement_status": "host", "score": 4, "attendance": 0.8},
        ])
        analytics = build_dashboard_tables(
            "syria", {level: pd.DataFrame() for level in ("child", "teacher", "school")},
            {"child": frame, "teacher": pd.DataFrame(), "school": pd.DataFrame()}, indicators, links,
        )
        with patch("dashboard_data.load_config", return_value=(indicators, links)), \
             patch("dashboard_data.load_dashboard_analytics", return_value=(
                 analytics["reach"], analytics["observation_counts"], analytics["outcome_monthly"])), \
             patch("dashboard_data.load_outcome_groups", side_effect=lambda country, indicator:
                   analytics["outcome_groups"].loc[analytics["outcome_groups"]["indicator_id"] == indicator]), \
             patch("dashboard_data.load_outcome_data", return_value=frame) as detail, \
             patch("dashboard_charts.disaggregation_lollipops", wraps=disaggregation_lollipops) as lollipops:
            app = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "src" / "pages" / "03_outcomes.py"),
                default_timeout=30,
            ).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "4.00")
            self.assertEqual(lollipops.call_args_list[0].args[0].iloc[0]["value"], 4)
            detail.assert_not_called()
            app.toggle[0].set_value(True).run()
            self.assertFalse(app.exception)
            self.assertEqual(lollipops.call_args_list[4].args[0].iloc[0]["value"], 3)
            detail.assert_not_called()
            app.toggle[1].set_value(True).run()
            self.assertFalse(app.exception)
            detail.assert_called_with("syria", "child", "score")
            app.session_state["outcome_tab"] = "Attendance"
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "0.80")
            self.assertTrue(app.toggle[1].value)
            detail.assert_called_with("syria", "child", "attendance")
            app.sidebar.selectbox[0].select("sudan").run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "4.00")
            self.assertTrue(app.toggle[1].value)
            detail.assert_called_with("sudan", "child", "score")

    def test_homepage_warms_page_queries_for_selected_country(self):
        from streamlit.testing.v1 import AppTest
        from dashboard_data import load_all_drivers_data, load_cio_data, load_outcome_groups
        from school_report import report_drivers, report_months, school_options

        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "label": "Score", "description": "", "active": True},
        ])
        links = pd.DataFrame([{"indicator_id": "score", "role": "outcome"}])
        reach = pd.DataFrame([{"schools": 1, "teachers": 1, "children": 1, "data_points": 1}])
        counts = pd.DataFrame([{"month": "2025-01", "count": 1}])
        monthly = pd.DataFrame([{"indicator_id": "score", "month": "2025-01", "value": 2, "count": 1}])
        query = MagicMock()
        query.ilike.return_value = query
        query.eq.return_value = query
        query.not_.is_.return_value = query
        query.order.return_value = query
        query.range.return_value = query
        query.execute.return_value = Mock(data=[
            {"school_id": "S1", "date_time": "2025-01", "driver_id": "d1",
             "driver": "d1", "label": "Driver"},
        ])
        client = Mock()
        client.schema.return_value.table.return_value.select.return_value = query
        load_data.clear()
        try:
            with patch("dashboard_data.load_config", return_value=(indicators, links)), \
                 patch("dashboard_data.load_dashboard_analytics", return_value=(reach, counts, monthly)), \
                 patch("dashboard_data.recent_observation_counts", return_value={
                     level: {"current": 0, "previous": 0} for level in ("child", "teacher", "school")
                 }), \
                 patch("dashboard_data.prepare_driver_plot_data", return_value=(None, None, None)), \
                 patch("dashboard_data.get_driver_data", return_value=(
                     pd.DataFrame([{"implementation_quality": 3, "implementation_quantity": 3}]),
                     2, 2, "", "", "Driver", "",
                 )), \
                 patch("streamlit.page_link"), \
                 patch("db.get_client", return_value=client):
                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "src" / "pages" / "00_homepage.py"),
                    default_timeout=30,
                ).run()
                self.assertFalse(app.exception)
                self.assertIn("Data for other pages prepared.", [caption.value for caption in app.caption])
                for country in ("syria", "sudan"):
                    if country == "sudan":
                        app.sidebar.selectbox[0].select(country).run()
                        self.assertFalse(app.exception)
                    completed_queries = query.execute.call_count
                    load_all_drivers_data(country)
                    load_cio_data(country)
                    load_outcome_groups(country, "score")
                    report_drivers()
                    self.assertEqual(school_options(country), ["S1"])
                    self.assertEqual(report_months(country, "S1"), ["2025-01"])
                    self.assertEqual(query.execute.call_count, completed_queries)
                self.assertIn(("country", "sudan"), [call.args for call in query.ilike.call_args_list])
        finally:
            load_data.clear()

    def test_homepage_cache_warming_failure_does_not_stop_other_loads(self):
        from streamlit.testing.v1 import AppTest

        indicators = pd.DataFrame([
            {"id": "score", "level": "child", "label": "Score", "description": "", "active": True},
        ])
        links = pd.DataFrame([{"indicator_id": "score", "role": "outcome"}])
        reach = pd.DataFrame([{"schools": 1, "teachers": 1, "children": 1, "data_points": 1}])
        counts = pd.DataFrame([{"month": "2025-01", "count": 1}])
        monthly = pd.DataFrame([{"indicator_id": "score", "month": "2025-01", "value": 2, "count": 1}])
        with patch("dashboard_data.load_config", return_value=(indicators, links)), \
             patch("dashboard_data.load_dashboard_analytics", return_value=(reach, counts, monthly)), \
             patch("dashboard_data.recent_observation_counts", return_value={
                 level: {"current": 0, "previous": 0} for level in ("child", "teacher", "school")
             }), \
             patch("streamlit.page_link"), \
             patch("dashboard_data.load_all_drivers_data", return_value=(pd.DataFrame(), None, None)) as drivers, \
             patch("dashboard_data.load_cio_data", side_effect=RuntimeError("query failed")), \
             patch("dashboard_data.load_outcome_groups"), \
             patch("school_report.report_drivers"), \
             patch("school_report.school_options", return_value=["S1"]), \
             patch("school_report.report_months") as months, \
             self.assertLogs(level="ERROR") as errors:
            app = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "src" / "pages" / "00_homepage.py"),
                default_timeout=30,
            ).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Measuring What Matters")
        self.assertIn("Some data could not be prepared in advance", app.warning[0].value)
        self.assertTrue(any("query failed" in message for message in errors.output))
        self.assertGreaterEqual(drivers.call_count, 1)
        months.assert_called_once_with("syria", "S1")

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
        analytics = build_dashboard_tables(
            "syria", summaries, {"child": frame, "teacher": pd.DataFrame(), "school": pd.DataFrame()},
            indicators, links,
        )
        load_data.clear()
        with patch("dashboard_data.load_config", return_value=(indicators, links)), \
             patch("dashboard_data.load_dashboard_analytics", return_value=(
                 analytics["reach"], analytics["observation_counts"], analytics["outcome_monthly"])), \
             patch("dashboard_data.recent_observation_counts", return_value={
                 level: {"current": 0, "previous": 0} for level in ("child", "teacher", "school")
             }), \
             patch("dashboard_data.load_all_drivers_data", return_value=(pd.DataFrame(), None, None)), \
             patch("dashboard_data.load_cio_data"), \
             patch("school_report.report_drivers", return_value=[]), \
             patch("school_report.school_options", return_value=[]), \
             patch("dashboard_data.load_outcome_groups", side_effect=lambda country, indicator:
                   analytics["outcome_groups"].loc[analytics["outcome_groups"]["indicator_id"] == indicator]), \
             patch("dashboard_data.load_outcome_data", return_value=frame) as detail_loader, \
             patch("dashboard_charts.disaggregation_lollipops", wraps=disaggregation_lollipops) as lollipops:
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
            self.assertEqual(detail_loader.call_count, 0)
            self.assertEqual(lollipops.call_args_list[0].args[0].iloc[0]["value"], 4)
            app.toggle[0].set_value(True).run()
            self.assertFalse(app.exception)
            self.assertEqual(detail_loader.call_count, 0)
            self.assertEqual(lollipops.call_args_list[4].args[0].iloc[0]["value"], 3)
            app.toggle[1].set_value(True).run()
            self.assertFalse(app.exception)
            self.assertEqual(detail_loader.call_count, 1)
            app.toggle[0].set_value(False).run()
            self.assertFalse(app.exception)
            self.assertEqual(detail_loader.call_count, 2)
            app.session_state["outcome_tab"] = "Attendance"
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[0].value, "0.80")
            self.assertNotIn("**Part**", [item.value for item in app.markdown])
            self.assertEqual(detail_loader.call_count, 3)
            with patch("school_report.school_options", return_value=["S1"]), \
                 patch("school_report.report_drivers", return_value=[("d1", "Driver")]), \
                 patch("school_report.report_months", return_value=["2025-03"]):
                app.switch_page("pages/04_school_report.py").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.title[0].value, "School snapshot")
        load_data.clear()


if __name__ == "__main__":
    unittest.main()
