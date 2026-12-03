import json
import os
import numpy as np
import pandas as pd
from datetime import datetime, timezone

from dotenv import load_dotenv
from postgrest.exceptions import APIError
from supabase import create_client

if __package__:
    from .combine import fetch_all
else:
    from combine import fetch_all

load_dotenv()

NORMAL_AGGS = ["mean", "sum", "max", "min", "first", "last"]
LEVELS = ("child", "teacher", "school")
DISAGGREGATIONS = ("sex", "age_group", "disability", "displacement_status")


def reporting_month(frame):
    dates = frame.get("date_time", pd.Series(None, index=frame.index, dtype="object"))
    months = frame.get("year_month", pd.Series(None, index=frame.index, dtype="object"))
    present = months.notna() & months.astype(str).str.strip().ne("")
    return pd.to_datetime(months.where(present, dates), errors="coerce",
                          format="mixed", utc=True).dt.strftime("%Y-%m")


def _entity_keys(frames, entity):
    pieces = []
    for frame in frames:
        if {"school_id", entity}.issubset(frame.columns):
            part = frame[["school_id", entity]].dropna().astype(str).apply(lambda col: col.str.strip())
            pieces.append(part.loc[part["school_id"].ne("") & part[entity].ne("")])
    return len(pd.concat(pieces, ignore_index=True).drop_duplicates()) if pieces else 0


def _observation_counts(frame, ids, level):
    missing = set(ids).difference(frame.columns)
    if missing:
        raise ValueError(f"{level} summary is missing indicator columns: {sorted(missing)}")
    values = frame[ids].notna()
    for column in frame[ids].select_dtypes(include=["object", "string"]):
        values[column] &= frame[column].astype("string").str.strip().ne("").fillna(False)
    return values.sum(axis=1)


def build_reach_tables(country, summaries, indicators):
    """Count distinct observed entities and native-level indicator observations."""
    schools = set()
    total = 0
    monthly = []
    for level in LEVELS:
        frame = summaries[level]
        if frame.empty:
            continue
        schools.update(frame["school_id"].dropna().astype(str).str.strip().loc[lambda s: s.ne("")])
        ids = indicators.loc[(indicators["active"] == True) & (indicators["level"] == level), "id"].tolist()
        counts = _observation_counts(frame, ids, level)
        total += int(counts.sum())
        months = reporting_month(frame)
        monthly.append(pd.DataFrame({"month": months, "count": counts}).loc[counts.gt(0)])
    reach = pd.DataFrame([{
        "country": country, "schools": len(schools),
        "teachers": _entity_keys([summaries["child"], summaries["teacher"]], "teacher_id"),
        "children": _entity_keys([summaries["child"]], "child_id"),
        "data_points": total,
    }])
    if monthly:
        counts = pd.concat(monthly).dropna(subset=["month"]).groupby("month", as_index=False)["count"].sum()
        counts.insert(0, "country", country)
    else:
        counts = pd.DataFrame(columns=["country", "month", "count"])
    return reach, counts


def outcome_series(frame, indicator):
    """Monthly means at the indicator's native combined-table grain."""
    if frame.empty:
        return pd.DataFrame(columns=["month", "value", "count"])
    if indicator not in frame or "date_time" not in frame:
        raise ValueError(f"Combined data is missing {indicator} or date_time.")
    data = frame[["date_time", indicator]].copy()
    data["month"] = pd.to_datetime(data["date_time"], format="%Y-%m", errors="coerce")
    data["value"] = pd.to_numeric(data[indicator], errors="coerce")
    if (data[indicator].notna() & data["value"].isna()).any():
        raise ValueError(f"Outcome {indicator} contains non-numeric values.")
    if (data[indicator].notna() & data["month"].isna()).any():
        raise ValueError(f"Outcome {indicator} contains invalid reporting months.")
    data = data.dropna(subset=["month", "value"])
    if data.empty:
        return pd.DataFrame(columns=["month", "value", "count"])
    series = data.groupby("month")["value"].agg(["mean", "count"]).rename(columns={"mean": "value"})
    series = series.reindex(pd.date_range(series.index.min(), series.index.max(), freq="MS"))
    return series.rename_axis("month").reset_index()


def build_outcome_tables(country, combined, indicators, links):
    """Build monthly outcome and disaggregation means for configured indicators."""
    if not {"id", "level", "active"}.issubset(indicators.columns) or not {"indicator_id", "role"}.issubset(links.columns):
        raise ValueError("Indicator or driver configuration is missing required columns.")
    ids = links.loc[links["role"].isin(["outcome", "sub_indicator"]), "indicator_id"].drop_duplicates()
    config = indicators.loc[indicators["id"].isin(ids) & (indicators["active"] == True)]
    if config["id"].duplicated().any() or set(config["id"]) != set(ids) or not config["level"].isin(LEVELS).all():
        raise ValueError("An outcome or sub-indicator has missing, inactive, duplicate, or unsupported metadata.")
    series_rows, group_rows = [], []
    for indicator in config.itertuples():
        frame = combined[indicator.level]
        series = outcome_series(frame, indicator.id).dropna(subset=["value"])
        for row in series.itertuples(index=False):
            series_rows.append({"country": country, "indicator_id": indicator.id,
                                "month": row.month.strftime("%Y-%m"),
                                "value": float(row.value), "count": int(row.count)})
        if frame.empty:
            continue
        for dimension in DISAGGREGATIONS:
            if dimension not in frame:
                continue
            data = frame[["date_time", indicator.id, dimension]].copy()
            data["month"] = pd.to_datetime(data["date_time"], format="%Y-%m", errors="coerce").dt.strftime("%Y-%m")
            data["group"] = data[dimension].astype("string").str.strip()
            data["value"] = pd.to_numeric(data[indicator.id], errors="coerce")
            data = data.dropna(subset=["month", "group", "value"])
            data = data.loc[data["group"].ne("")]
            grouped = data.groupby(["month", "group"], as_index=False)["value"].agg(value="mean", count="size")
            for row in grouped.itertuples(index=False):
                group_rows.append({"country": country, "indicator_id": indicator.id,
                                   "month": row.month, "dimension": dimension,
                                   "group_name": row.group, "value": float(row.value), "count": int(row.count)})
    return (pd.DataFrame(series_rows, columns=["country", "indicator_id", "month", "value", "count"]),
            pd.DataFrame(group_rows, columns=["country", "indicator_id", "month", "dimension", "group_name", "value", "count"]))


def build_dashboard_tables(country, summaries, combined, indicators, links):
    reach, counts = build_reach_tables(country, summaries, indicators)
    outcomes, groups = build_outcome_tables(country, combined, indicators, links)
    return {"reach": reach, "observation_counts": counts,
            "outcome_monthly": outcomes, "outcome_groups": groups}


def rebuild_dashboard_tables(country, client=None):
    """Build portable frames and atomically replace one country's dashboard aggregates."""
    if not isinstance(country, str) or not country.strip() or country.strip().lower() == "unknown":
        raise ValueError("A valid country is required to build analytics.")
    country = country.strip().lower()
    database = client or create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    indicators = pd.DataFrame(fetch_all(database, "indicators", order="id", schema="config"))
    links = pd.DataFrame(fetch_all(database, "driver_indicators", schema="config"))
    summaries = {level: pd.DataFrame(fetch_all(database, f"summary_{level}_level",
                                              country=country, order="_uuid", schema="data")) for level in LEVELS}
    combined = {level: pd.DataFrame(fetch_all(database, f"combined_{level}_level",
                                             country=country, order="id", schema="data")) for level in LEVELS}
    frames = build_dashboard_tables(country, summaries, combined, indicators, links)
    database.schema("analytics").rpc("replace_dashboard_analytics", {
        "p_country": country,
        **{f"p_{name}": _upsert_records(frame) for name, frame in frames.items()},
    }).execute()
    return frames


#--------------------Aggregation helpers--------------------#

def calc_change_or_mean(g, column):
    vals = g[column].dropna()

    if len(vals) == 0:
        return np.nan

    if len(vals) == 1:
        return vals.iloc[0]

    temp = (
        g.loc[g[column].notna(), ["date_time", column]]
        .sort_values("date_time")
    )

    if temp["date_time"].nunique() <= 1:
        return temp[column].mean()

    return temp[column].iloc[-1] - temp[column].iloc[0]


def calc_change(g, column):
    vals = g[column].dropna()

    if len(vals) <= 1:
        return np.nan

    temp = (
        g.loc[g[column].notna(), ["date_time", column]]
        .sort_values("date_time")
    )

    if temp["date_time"].nunique() <= 1:
        return np.nan

    return temp[column].iloc[-1] - temp[column].iloc[0]


def end_minus_base(g, column):
    vals = g[column].dropna()

    if len(vals) == 0:
        return np.nan

    temp = (
        g.loc[g[column].notna(), ["round", column]]
        .sort_values("round")
    )

    if "baseline" not in temp["round"].values or "endline" not in temp["round"].values:
        return np.nan

    return (
        temp.loc[temp["round"] == "endline", column].mean()
        - temp.loc[temp["round"] == "baseline", column].mean()
    )


#--------------------Build CIO Tables--------------------#

def _split_pipe(value):
    if value is None or pd.isna(value):
        return []
    return [part.strip() for part in str(value).split("|") if part.strip()]


def _table_exists_with_rows(database, table):
    try:
        return bool(database.schema("config").table(table).select("*").limit(1).execute().data)
    except APIError as error:
        if error.code in ("42P01", "PGRST205"):
            return False
        raise


def list_drivers(database):
    """Driver ids from the drivers table (empty list if it is not populated)."""
    rows = fetch_all(database, "drivers", order="driver_id", schema="config")
    return sorted(r["driver_id"] for r in rows if r.get("driver_id"))


def _indicator_metadata(driver_id, database):
    # driver_indicators is the source of truth; fall back to the pipe lists on indicators
    if _table_exists_with_rows(database, "driver_indicators"):
        links = pd.DataFrame(fetch_all(database, "driver_indicators", order="id", schema="config"))
        links = links.loc[
            (links["driver_id"] == driver_id)
            & links["role"].isin(["context", "implementation_quality", "implementation_quantity", "outcome"])
        ]
        if links.empty:
            raise ValueError(f"No indicators found for driver '{driver_id}'")
        links = links.drop(columns=["id"], errors="ignore").rename(
            columns={"indicator_id": "id", "role": "driver_level"}
        )
        return links[["id", "driver_level", "report_agg"]].reset_index(drop=True)

    all_indicators = pd.DataFrame(fetch_all(database, "indicators", order="id", schema="config"))
    required = {"id", "driver_id", "driver_level", "report_agg"}
    missing = required.difference(all_indicators.columns)
    if missing:
        raise ValueError(f"Indicator metadata is missing required columns: {sorted(missing)}")

    # driver_id and driver_level are pipe-separated lists ("d_01|d_02") matched by position
    rows = []
    for row in all_indicators.itertuples(index=False):
        drivers = _split_pipe(row.driver_id)
        levels = _split_pipe(row.driver_level)
        if not drivers and not levels:
            continue
        if len(drivers) != len(levels):
            raise ValueError(
                f"Indicator '{row.id}' has {len(drivers)} driver_id value(s) "
                f"({row.driver_id!r}) but {len(levels)} driver_level value(s) ({row.driver_level!r})"
            )
        if driver_id in drivers:
            rows.append({
                "id": row.id,
                "driver_level": levels[drivers.index(driver_id)],
                "report_agg": row.report_agg,
            })

    if not rows:
        raise ValueError(f"No indicators found for driver '{driver_id}'")
    return pd.DataFrame(rows, columns=["id", "driver_level", "report_agg"])


def _build_value_table(country, level, driver_id, indicators, source):
    if level == "school":
        indicator_ids = indicators["id"].tolist()
        required_columns = {"country", "school_id", "round", "date_time", *indicator_ids}
        missing = required_columns.difference(source.columns)
        if missing:
            raise ValueError(
                f"Combined school data is missing required columns: {sorted(missing)}"
            )
        if source.empty:
            raise ValueError(f"No combined school data found for driver '{driver_id}'")

        source = source.loc[
            :, ["country", "school_id", "round", "date_time", *indicator_ids]
        ].copy()
        source["school_id"] = source["school_id"].astype("string")
        source["date_time"] = pd.to_datetime(source["date_time"], errors="coerce")
        source["country"] = source["country"].replace("unknown", country)
        source = source.loc[source["country"].astype(str).str.lower() == str(country).lower()].copy()
        source["country"] = str(country).lower()
        if source.empty:
            raise ValueError(f"No combined school data found for country '{country}'")

        aggregations = indicators.set_index("id")["report_agg"].to_dict()
        unsupported = {
            indicator: operation
            for indicator, operation in aggregations.items()
            if operation not in NORMAL_AGGS + ["change_from_baseline", "end_minus_base"]
        }
        if unsupported:
            raise ValueError(f"Unsupported CMO aggregation methods: {unsupported}")

        normal_aggs = {
            indicator: operation
            for indicator, operation in aggregations.items()
            if operation in NORMAL_AGGS
        }
        # first/last aggregations rely on chronological order
        source = source.sort_values("date_time", kind="stable")
        groups = source.groupby(["country", "school_id"])
        if normal_aggs:
            school_values = groups.agg(normal_aggs)
        else:
            school_values = groups.size().to_frame("_row_count").drop(columns="_row_count")

        for indicator, operation in aggregations.items():
            if operation == "change_from_baseline":
                school_values[indicator] = groups.apply(
                    lambda group: calc_change_or_mean(group, indicator)
                )
            elif operation == "end_minus_base":
                school_values[indicator] = groups.apply(
                    lambda group: end_minus_base(group, indicator)
                )

        school_values = school_values.reset_index()
        average_row = {"country": country, "school_id": "average"}
        for indicator in indicator_ids:
            average_row[indicator] = pd.to_numeric(
                school_values[indicator], errors="coerce"
            ).mean()
        school_values = pd.concat(
            [pd.DataFrame([average_row]), school_values],
            ignore_index=True,
        )
        school_values["driver"] = driver_id
        return school_values


def build_long_binary(country, level, driver_id, client):
    if level != "school":
        raise ValueError(f"Unsupported CIO level: {level!r}")
    indicators = _indicator_metadata(driver_id, client)
    source = pd.DataFrame(fetch_all(client, f"combined_{level}_level", order="id", schema="data"))
    return build_long_binary_from_frames(country, level, driver_id, indicators, source)


def build_long_binary_from_frames(country, level, driver_id, indicators, source):
    """Calculate school indicator values and binary classifications without a database."""
    if level != "school":
        raise ValueError(f"Unsupported CIO level: {level!r}")
    levels = indicators.set_index("id")["driver_level"].to_dict()
    for required_level in ("implementation_quality", "implementation_quantity", "outcome"):
        if required_level not in levels.values():
            raise ValueError(f"Driver '{driver_id}' has no '{required_level}' indicators")

    values = _build_value_table(
        country, level, driver_id, indicators, source
    )
    long_table = values.melt(
        id_vars=["country", "school_id", "driver"],
        value_vars=indicators["id"].tolist(),
        var_name="variable",
        value_name="value",
    )
    long_table["value"] = pd.to_numeric(long_table["value"], errors="raise")
    long_table["variable_level"] = long_table["variable"].map(levels)

    outcome_rows = long_table["variable_level"] == "outcome"
    binary_rows = ~outcome_rows
    long_table["value_binary"] = long_table["value"].map(
        lambda value: str(value) if pd.notna(value) else None
    )

    schools = long_table["school_id"] != "average"
    binary_data = long_table.loc[binary_rows & schools, ["variable", "value"]].copy()
    binary_data["_numeric_value"] = pd.to_numeric(
        binary_data["value"], errors="coerce"
    )
    medians = (
        binary_data
        .groupby("variable")["_numeric_value"]
        .median()
    )
    to_bin = binary_rows & schools
    for index in long_table.index[to_bin]:
        value = pd.to_numeric(pd.Series([long_table.at[index, "value"]]), errors="coerce").iloc[0]
        median = medians.get(long_table.at[index, "variable"], np.nan)
        if pd.notna(value) and pd.notna(median):
            long_table.at[index, "value_binary"] = "High" if value > median else "Low"
        else:
            long_table.at[index, "value_binary"] = np.nan
    return long_table


def build_cio_table(long_table):
    required = {
        "country", "school_id", "driver", "variable", "variable_level", "value", "value_binary"
    }
    missing = required.difference(long_table.columns)
    if missing:
        raise ValueError(f"Long indicator table is missing required columns: {sorted(missing)}")

    variable_levels = long_table.groupby("variable")["variable_level"].first().to_dict()
    quality_variables = [
        variable for variable, level in variable_levels.items()
        if level == "implementation_quality"
    ]
    quantity_variables = [
        variable for variable, level in variable_levels.items()
        if level == "implementation_quantity"
    ]
    outcome_variables = [
        variable for variable, level in variable_levels.items() if level == "outcome"
    ]
    if not quality_variables or not quantity_variables or not outcome_variables:
        raise ValueError("Long indicator table must include quality, quantity, and outcome indicators")

    wide = long_table.pivot(
        index=["country", "school_id", "driver"],
        columns="variable",
        values="value_binary",
    ).reset_index()
    wide.columns.name = None
    wide["implementation_quality"] = wide[quality_variables[0]]
    wide["implementation_quantity"] = wide[quantity_variables[0]]
    outcomes = (
        long_table.loc[long_table["variable_level"] == "outcome"]
        .groupby(["country", "school_id", "driver"], as_index=False)["value"]
        .mean()
        .rename(columns={"value": "outcome"})
    )
    wide = wide.merge(outcomes, on=["country", "school_id", "driver"], how="left")

    context_columns = [
        variable for variable, level in variable_levels.items() if level == "context"
    ]
    # Schools with no quality or quantity classification cannot be placed in a CIO cell
    schools = wide.loc[
        (wide["school_id"] != "average")
        & wide["implementation_quality"].notna()
        & wide["implementation_quantity"].notna()
    ]

    grouped_tables = []
    base = (
        schools.groupby(
            ["country", "driver", "implementation_quality", "implementation_quantity"],
            dropna=False,
        )
        .agg(outcome=("outcome", "mean"), schools=("school_id", "count"))
        .reset_index()
    )
    base["context"] = "None"
    grouped_tables.append(base)

    for variable in context_columns:
        context_rows = schools.loc[schools[variable].isin(["High", "Low"])].copy()
        context_rows["context"] = context_rows.apply(
            lambda row: f"{variable}_{str(row[variable]).lower()}",
            axis=1,
        )
        grouped = (
            context_rows.groupby(
                [
                    "country", "driver", "context",
                    "implementation_quality", "implementation_quantity",
                ],
                dropna=False,
            )
            .agg(outcome=("outcome", "mean"), schools=("school_id", "count"))
            .reset_index()
        )
        grouped_tables.append(grouped)

    columns = [
        "country", "driver", "context", "implementation_quality",
        "implementation_quantity", "outcome", "schools",
    ]
    return pd.concat(grouped_tables, ignore_index=True).loc[:, columns]


#--------------------Narratives--------------------#

def generate_narrative(cio_table):
    from openai import OpenAI

    if cio_table.empty or "outcome" not in cio_table:
        raise ValueError("CIO table must contain outcome rows before generating narratives")

    baseline = cio_table.loc[cio_table["context"] == "None"]
    if baseline.empty:
        raise ValueError("CIO table must contain the base context 'None'")

    combination_means = {}
    for quality in ("High", "Low"):
        for quantity in ("High", "Low"):
            rows = baseline.loc[
                (baseline["implementation_quality"] == quality)
                & (baseline["implementation_quantity"] == quantity),
                "outcome",
            ]
            combination_means[f"{quality} Quality + {quantity} Quantity"] = rows.mean()

    prompt = f"""
    You are analysing Context-Implementation-Outcome (CIO) data for an education dashboard.
    Write one narrative for every context value in the provided records. Each narrative must
    contain at most two sentences, use cautious non-causal language, avoid exact averages,
    and mention small subgroup sizes (one or two schools) as unreliable patterns.
    Compare outcomes with the overall averages for the four implementation combinations.
    The value "None" is the base case with no context variable considered.

    Overall outcome average: {baseline["outcome"].mean()}
    Implementation-combination averages: {combination_means}
    Data: {cio_table.to_dict(orient="records")}

    Return a JSON object in exactly this shape:
    {{"narratives": [{{"table_name": "context_name", "narrative": "..."}}]}}
    Use each context value lowercased as table_name (for example, "None" becomes "none").
    """
    response = OpenAI(api_key=os.getenv("OPENAI_API_KEY")).responses.create(
        model="gpt-5-mini",
        input=prompt,
        text={"format": {"type": "json_object"}},
    )
    if not response.output_text:
        raise ValueError("Narrative generation returned an empty response")
    return response.output_text


def narrative_table(cio_table, driver):
    data = json.loads(generate_narrative(cio_table))
    narratives = data.get("narratives") if isinstance(data, dict) else None
    if not isinstance(narratives, list):
        raise ValueError("Narrative response must contain a 'narratives' list")
    result = pd.DataFrame(narratives)
    if not {"table_name", "narrative"}.issubset(result.columns):
        raise ValueError("Each narrative must contain 'table_name' and 'narrative'")

    result["table_name"] = result["table_name"].astype(str).str.lower()
    expected = set(cio_table["context"].astype(str).str.lower().unique())
    actual = set(result["table_name"])
    if actual != expected:
        raise ValueError(
            "Narrative contexts do not match the CIO table "
            f"(missing: {sorted(expected - actual)}, unexpected: {sorted(actual - expected)})"
        )
    if result["table_name"].duplicated().any():
        raise ValueError("Narrative response contains duplicate context names")

    countries = cio_table["country"].dropna().unique()
    if len(countries) != 1:
        raise ValueError("CIO table must contain exactly one country for narrative generation")
    result["driver"] = driver
    result["country"] = countries[0]
    result["generated_at"] = datetime.now(timezone.utc).isoformat()
    return result



#--------------------Run end to end--------------------#

def _upsert_records(table):
    records = table.astype(object).where(pd.notna(table), None)
    return records.to_dict(orient="records")


def build_cio_results(country, level, driver_id, client, regenerate_narratives=False):
    if not isinstance(country, str) or not country.strip() or country.strip().lower() == "unknown":
        raise ValueError("A valid country is required to build CIO analytics.")
    country = country.strip().lower()
    database = client
    long_table = build_long_binary(country, level, driver_id, client=database)
    cio_table = build_cio_table(long_table)
    if cio_table.empty:
        raise ValueError(f"No CIO combinations are available for {country} and {driver_id}.")

    existing = pd.DataFrame(
        database.schema("analytics").table("narratives").select("*")
        .eq("country", cio_table["country"].iloc[0]).eq("driver", driver_id)
        .execute().data
    )
    if not existing.empty and not regenerate_narratives:
        print(f"Narratives already exist for {driver_id}; skipping generation.")
        narratives = existing[["country", "driver", "table_name", "narrative", "generated_at"]]
    else:
        narratives = narrative_table(cio_table, driver_id)
    database.schema("analytics").rpc("replace_analytics_cio", {
        "p_country": country,
        "p_driver": driver_id,
        "p_indicators": _upsert_records(long_table),
        "p_cio": _upsert_records(cio_table),
        "p_narratives": _upsert_records(narratives),
    }).execute()
    return long_table, cio_table, narratives


