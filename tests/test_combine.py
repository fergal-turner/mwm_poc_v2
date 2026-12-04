import unittest
from types import SimpleNamespace

import pandas as pd
from postgrest.exceptions import APIError

from src.combine import build_combined_frames, combine, combined_df, fetch_all
from src.aggregate import aggregates, calculate_dims
from unittest.mock import MagicMock, patch

from src.ingest import add_to_log, build_dataset, drop_child_name_cols
from src.update_config import build_create_sql, table_exists
from src.utils import ensure_table

DIMENSIONS = pd.DataFrame([
    {"id": "round", "agg_method": "first"},
    {"id": "class_id", "agg_method": "first"},
    {"id": "teacher_id", "agg_method": "first"},
    {"id": "child_id", "agg_method": "first"},
    {"id": "year_month", "agg_method": "last"},
])
INDICATORS = pd.DataFrame([
    {"id": "child_score", "level": "child", "agg_method": "mean"},
    {"id": "teacher_score", "level": "teacher", "agg_method": "mean"},
    {"id": "school_score", "level": "school", "agg_method": "sum"},
])


def observation(**values):
    return {"country": "Example", "school_id": "S1", "date_time": "2025-01-01", **values}


class CombinedFramesTests(unittest.TestCase):
    def build(self, children=(), teachers=(), schools=()):
        return build_combined_frames(
            {"child": pd.DataFrame(children), "teacher": pd.DataFrame(teachers),
             "school": pd.DataFrame(schools)},
            DIMENSIONS, INDICATORS, "Example",
        )

    def test_monthly_grains_and_unweighted_higher_level_values(self):
        children = [
            observation(child_id=f"C{i}", teacher_id="T1", child_score=i,
                        year_month="2025-02", round="baseline")
            for i in range(20)
        ]
        children += [observation(child_id="C20", teacher_id="T2", child_score=40,
                                 year_month="2025-02")]
        teachers = [
            observation(teacher_id="T1", teacher_score=10, year_month="2025-02"),
            observation(teacher_id="T2", teacher_score=30, year_month="2025-02"),
        ]
        schools = [observation(school_score=5, year_month="2025-02")]
        frames = self.build(children, teachers, schools)

        child = frames["child"].set_index("child_id")
        self.assertEqual(len(child), 21)
        self.assertEqual(child.loc["C0", "teacher_score"], 10)
        self.assertEqual(child.loc["C19", "school_score"], 5)
        self.assertEqual(child.loc["C20", "teacher_score"], 30)
        teacher = frames["teacher"].set_index("teacher_id")
        self.assertEqual(teacher.loc["T1", "child_score"], 9.5)
        self.assertEqual(teacher.loc["T2", "child_score"], 40)
        self.assertEqual(teacher.loc["T2", "school_score"], 5)
        school = frames["school"].iloc[0]
        self.assertEqual(school["teacher_score"], 20)
        self.assertEqual(school["school_score"], 5)
        self.assertEqual(school["date_time"], "2025-02")
        self.assertEqual(school["round"], "baseline")

    def test_missing_context_and_missing_teacher_observation(self):
        children = [
            observation(child_id="C1", teacher_id=None, child_score=1),
            observation(child_id="C2", teacher_id="T1", child_score=2),
        ]
        frames = self.build(children)
        child = frames["child"].set_index("child_id")
        self.assertEqual(len(child), 2)
        self.assertNotIn("school_score", child.columns)
        self.assertEqual(frames["teacher"].iloc[0]["child_score"], 2)
        self.assertEqual(frames["school"].iloc[0]["child_score"], 1.5)

    def test_multiple_forms_and_months_are_aggregated(self):
        children = [
            observation(child_id="C1", teacher_id="T1", child_score=2, year_month="2025-02"),
            observation(child_id="C1", teacher_id="T1", child_score=4, year_month="2025-02"),
            observation(child_id="C1", teacher_id="T1", child_score=8, year_month=None),
        ]
        child = self.build(children)["child"].set_index("date_time")
        self.assertEqual(child.loc["2025-02", "child_score"], 3)
        self.assertEqual(child.loc["2025-01", "child_score"], 8)

    def test_context_is_scoped_by_school_and_month(self):
        children = [
            observation(child_id="C1", teacher_id="T1", child_score=1, class_id="Class1"),
            observation(child_id="C2", teacher_id="T1", child_score=2, school_id="S2"),
            observation(child_id="C3", teacher_id="T1", child_score=3, year_month="2025-02"),
        ]
        teachers = [observation(teacher_id="T1", teacher_score=10, class_id="Class1")]
        schools = [observation(school_score=5)]
        frames = self.build(children, teachers, schools)
        child = frames["child"].set_index("child_id")
        self.assertEqual(child.loc["C1", "class_id"], "Class1")
        self.assertEqual(child.loc["C1", "school_score"], 5)
        self.assertTrue(pd.isna(child.loc["C2", "teacher_score"]))
        self.assertTrue(pd.isna(child.loc["C3", "school_score"]))
        self.assertNotIn("class_id", frames["school"].columns)

    def test_first_and_last_use_observation_date(self):
        dimensions = pd.concat([DIMENSIONS, pd.DataFrame([{"id": "age", "agg_method": "last"}])])
        children = [
            observation(child_id="C1", child_score=1, age=10, date_time="2025-01-20"),
            observation(child_id="C1", child_score=3, age=9, date_time="2025-01-05"),
        ]
        frames = build_combined_frames(
            {"child": pd.DataFrame(children), "teacher": pd.DataFrame(), "school": pd.DataFrame()},
            dimensions, INDICATORS, "example",
        )
        self.assertEqual(frames["child"].iloc[0]["age"], 10)

    def test_invalid_key_or_month_is_reported(self):
        with self.assertRaisesRegex(ValueError, "invalid year_month"):
            self.build([observation(child_id="C1", child_score=1, year_month="invalid")])
        with self.assertRaisesRegex(ValueError, "invalid date_time"):
            self.build([observation(child_id="C1", child_score=1, date_time="invalid")])
        with self.assertRaisesRegex(ValueError, "child_id"):
            self.build([observation(child_score=1)])
        with self.assertRaisesRegex(ValueError, "multiple teacher"):
            self.build([
                observation(child_id="C1", teacher_id="T1", child_score=1),
                observation(child_id="C1", teacher_id="T2", child_score=2),
            ])

    def test_empty_and_dimension_only_observations_do_not_create_rows(self):
        frames = self.build([observation(child_id="C1", child_score=None)])
        self.assertTrue(all(frame.empty for frame in frames.values()))


class FakeQuery:
    def __init__(self, client, table):
        self.client, self.name = client, table
        self.country = None
        self.start, self.end = 0, None
        self.records = None

    def select(self, columns):
        return self

    def ilike(self, column, value):
        self.country = value
        return self

    def order(self, column):
        return self

    def range(self, start, end):
        self.start, self.end = start, end
        return self

    def upsert(self, records, on_conflict):
        self.records = records
        return self

    def execute(self):
        rows = self.client.tables.setdefault(self.name, [])
        if self.records is not None:
            for row in self.records:
                rows[:] = [old for old in rows if old["_uuid"] != row["_uuid"]]
                rows.append(row)
            return SimpleNamespace(data=self.records)
        if self.country:
            rows = [row for row in rows if row["country"].lower() == self.country.lower()]
        return SimpleNamespace(data=rows[self.start:self.end + 1])


class FakeClient:
    def __init__(self):
        self.tables = {
            "dimensions": DIMENSIONS.to_dict("records"),
            "indicators": INDICATORS.to_dict("records"),
        }
        self.calls = []
        self.schema_calls = []

    def schema(self, name):
        self.schema_calls.append(name)
        client = self

        class Schema:
            def table(self, table_name):
                expected = "config" if table_name in ("dimensions", "indicators") else "data"
                if name != expected:
                    raise AssertionError(f"{table_name} queried in {name}, expected {expected}")
                return FakeQuery(client, table_name)

            def rpc(self, rpc_name, params):
                if name != "data":
                    raise AssertionError(f"{rpc_name} queried in {name}, expected data")
                client.calls.append((rpc_name, params))
                return SimpleNamespace(execute=lambda: SimpleNamespace(data=None))

        return Schema()


class CombinePipelineTests(unittest.TestCase):
    def test_kobo_child_uid_and_school_alias_reach_summary_without_names(self):
        data = pd.DataFrame([{
            "_uuid": "submission-1", "uid": "C1", "school_code": "S1",
            "Child Name": "Child", "school_name": "School", "child_score": 4,
        }])
        config = [
            {"id": "school_id", "type": "categorical", "columns": "school_id,school_name"},
            {"id": "child_id", "type": "categorical", "columns": "child_id"},
        ]
        client = MagicMock()
        client.schema.return_value.table.return_value.select.return_value.eq.return_value.execute.return_value.data = config
        with patch("src.ingest.get_kobo_data", return_value=(data, pd.DataFrame())), \
             patch("src.ingest.add_to_log", return_value={
                 "level": "child", "country": "Example", "form_id": "f1",
             }), \
             patch("src.ingest.update_log"), \
             patch("src.aggregate.create_client", return_value=client), \
             patch("src.aggregate.calculate_indicators", side_effect=lambda df, metadata:
                   (df, ["child_score"], [])):
            dataset = build_dataset(BASE_URL="kobo", ASSET_ID="form", API_KEY="token")
            aggregates(dataset)
        database = FakeClient()
        combined_df(dataset, database)
        self.assertEqual(database.tables["summary_child_level"], [{
            "_uuid": "submission-1", "country": "example", "school_id": "S1",
            "child_id": "C1", "child_score": 4, "date_time": None,
        }])
        self.assertNotIn("Child Name", dataset.df.columns)
        self.assertNotIn("school_name", dataset.df.columns)

    def test_name_fields_are_removed_without_dropping_ids_or_other_dimensions(self):
        names = ["Child Name", "TEACHER_NAME", "parent_full_name", "school_name",
                 "name", "last_name", "surname", "learnerFullName", "name_of_respondent"]
        row = {name: "Example" for name in names}
        row.update({"child_id": "C1", "school_id": "S1", "programme_name": "Programme"})
        dataset = SimpleNamespace(df=pd.DataFrame([row]))
        result = drop_child_name_cols(dataset).df
        self.assertEqual(list(result.columns), ["child_id", "school_id", "programme_name"])

    def test_id_aliases_prefer_ids_and_never_resolve_school_names(self):
        config = [
            {"id": "school_id", "type": "categorical", "columns": "school_name,school_id"},
            {"id": "teacher_id", "type": "categorical", "columns": "teacher_id"},
            {"id": "child_id", "type": "categorical", "columns": "child_id"},
        ]
        client = MagicMock()
        client.schema.return_value.table.return_value.select.return_value.eq.return_value.execute.return_value.data = config
        with patch("src.aggregate.create_client", return_value=client):
            frame = pd.DataFrame({
                "school_name": ["School"], "school_code": ["S1"], "teacher_code": ["T1"],
                "uid": ["C1"], "child_id": ["C2"],
            })
            result, available, _ = calculate_dims(frame, {"level": "child"})
            self.assertEqual((result.loc[0, "school_id"], result.loc[0, "teacher_id"],
                              result.loc[0, "child_id"]), ("S1", "T1", "C2"))
            self.assertEqual(set(available), {"school_id", "teacher_id", "child_id"})
            frame["school_id"] = "S2"
            result, _, _ = calculate_dims(frame, {"level": "child"})
            self.assertEqual(result.loc[0, "school_id"], "S2")
            frame = pd.DataFrame({"school_name": ["School"], "uid": ["C1"]})
            result, available, missing = calculate_dims(frame, {"level": "child"})
            self.assertEqual(result.loc[0, "child_id"], "C1")
            self.assertIn("school_id", missing)
            self.assertNotIn("school_id", result.columns)
            _, available, missing = calculate_dims(frame, {"level": "teacher"})
            self.assertIn("child_id", missing)

    def test_child_uid_is_persisted_as_child_id_not_a_separate_column(self):
        frame = pd.DataFrame({"uid": ["C1"], "child_id": ["C1"], "school_id": ["S1"], "_uuid": ["u1"]})
        dataset = SimpleNamespace(df=frame, metadata={"level": "child", "form_id": "f1"})
        client = MagicMock()
        with patch("src.aggregate.create_client", return_value=client), \
             patch("src.aggregate.calculate_dims", return_value=(frame, ["school_id", "child_id"], [])), \
             patch("src.aggregate.calculate_indicators", return_value=(frame, [], [])):
            result = aggregates(dataset)
        self.assertEqual(result.df_short.columns.tolist(), ["school_id", "child_id", "_uuid"])
        self.assertEqual(result.df_short.loc[0, "child_id"], "C1")

    def test_missing_ids_are_rejected_before_upsert(self):
        cases = [
            ("child", {"school_id": "S1"}, "child_id"),
            ("child", {"school_id": "S1", "child_id": "  "}, "child_id"),
            ("teacher", {"school_id": "S1", "teacher_id": None}, "teacher_id"),
            ("school", {"school_id": ""}, "school_id"),
        ]
        for level, ids, missing in cases:
            with self.subTest(level=level, missing=missing, ids=ids):
                client = MagicMock()
                dataset = SimpleNamespace(
                    metadata={"level": level, "country": "Example"},
                    df_short=pd.DataFrame([{"_uuid": "u1", **ids}]),
                )
                with self.assertRaisesRegex(ValueError, missing):
                    combined_df(dataset, client)
                client.schema.assert_not_called()
        client = MagicMock()
        dataset = SimpleNamespace(
            metadata={"level": "child", "country": "Example"},
            df_short=pd.DataFrame([
                {"_uuid": "u1", "school_id": "S1", "child_id": "C1"},
                {"_uuid": "u2", "school_id": "S1", "child_id": None},
            ]),
        )
        with self.assertRaisesRegex(ValueError, "child_id"):
            combined_df(dataset, client)
        client.schema.assert_not_called()

    def test_fetch_all_requires_an_explicit_schema(self):
        with self.assertRaises(TypeError):
            fetch_all(MagicMock(), "indicators")

    def test_ensure_table_uses_explicit_schema_and_surfaces_permission_errors(self):
        client = MagicMock()
        schema = client.schema.return_value
        query = schema.table.return_value.select.return_value.limit.return_value.execute
        query.side_effect = APIError({"code": "PGRST205", "message": "missing", "details": None, "hint": None})
        ensure_table(client, "indicators", "create table ...", schema="config")
        client.schema.assert_called_with("config")
        schema.rpc.assert_called_once_with("execute_sql", {"sql": "create table ..."})
        query.side_effect = APIError({"code": "42501", "message": "denied", "details": None, "hint": None})
        with self.assertRaises(APIError):
            ensure_table(client, "indicators", "create table ...", schema="config")
        self.assertEqual(schema.rpc.call_count, 1)

    def test_import_log_read_surfaces_schema_errors(self):
        client = MagicMock()
        client.schema.return_value.table.return_value.select.return_value.execute.side_effect = RuntimeError("unavailable")
        with patch("src.ingest.create_client", return_value=client):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                add_to_log(pd.DataFrame())
        client.schema.assert_called_once_with("config")

    def test_config_sync_targets_config_schema(self):
        client = MagicMock()
        self.assertTrue(table_exists(client, "indicators"))
        client.schema.assert_called_once_with("config")
        self.assertIn('create table config."indicators"', build_create_sql(
            "indicators", pd.DataFrame(columns=["id", "active"])
        ))

    def test_aggregation_retains_configured_reporting_month(self):
        config = [
            {"id": "date_time", "type": "ordinal", "columns": "_submission_time"},
            {"id": "year_month", "type": "ordinal", "columns": "year_month,reporting_month"},
        ]
        query = SimpleNamespace(
            select=lambda columns: SimpleNamespace(
                eq=lambda column, value: SimpleNamespace(
                    execute=lambda: SimpleNamespace(data=config)
                )
            )
        )
        with patch("src.aggregate.create_client", return_value=SimpleNamespace(
            schema=lambda schema: SimpleNamespace(table=lambda name: query) if schema == "config" else None
        )):
            result, available, _ = calculate_dims(
                pd.DataFrame({"reporting_month": ["2025-02"]}),
                {"first_submission": "2025-01-01"},
            )
        self.assertIn("year_month", available)
        self.assertEqual(result.loc[0, "year_month"], "2025-02")

    def test_batch_upserts_summaries_and_rebuilds_all_levels(self):
        client = FakeClient()
        def dataset(level, row):
            return SimpleNamespace(metadata={"level": level, "country": "Example"},
                                   df_short=pd.DataFrame([row]))
        child = dataset("child", observation(_uuid="c", child_id="C1", teacher_id="T1", child_score=1))
        teacher = dataset("teacher", observation(_uuid="t", teacher_id="T1", teacher_score=2))
        school = dataset("school", observation(_uuid="s", school_score=3))
        with patch("src.combine.create_client", return_value=client):
            combine(child, rollup=False)
            child.df_short.loc[0, "child_score"] = 4
            combine(child, rollup=False)
            combine(teacher, rollup=False)
            frames = combine(school)
        self.assertEqual(len(client.tables["summary_child_level"]), 1)
        self.assertEqual(len(client.calls), 1)
        self.assertIn("config", client.schema_calls)
        self.assertIn("data", client.schema_calls)
        self.assertEqual(client.calls[0][0], "replace_combined_country")
        self.assertEqual(client.calls[0][1]["p_country"], "example")
        self.assertEqual(frames["child"].iloc[0]["child_score"], 4)
        self.assertEqual(frames["child"].iloc[0]["teacher_score"], 2)
        self.assertEqual(frames["child"].iloc[0]["school_score"], 3)


if __name__ == "__main__":
    unittest.main()
