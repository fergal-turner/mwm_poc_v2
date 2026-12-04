"""Persist observations and rebuild child, teacher and school monthly tables.

The summary tables contain deduplicated observations by ``_uuid``. The combined
tables are derived from those summaries, never from other combined tables.
"""

from __future__ import annotations

import os

import pandas as pd
from supabase import create_client


UPSERT_CHUNK = 2000
LEVELS = ("child", "teacher", "school")
SCHOOL_KEYS = ["country", "school_id", "date_time"]
TEACHER_KEYS = ["country", "school_id", "teacher_id", "date_time"]
CHILD_KEYS = ["country", "school_id", "child_id", "date_time"]
ENTITY_COLUMNS = {"child_id", "teacher_id"}


def fetch_all(client, table, page_size=2000, country=None, order=None, *, schema):
    """Read all rows, optionally filtering by country and ordering for pagination."""
    rows, start = [], 0
    while True:
        query = client.schema(schema).table(table).select("*")
        if country:
            query = query.ilike("country", country)
        if order:
            query = query.order(order)
        batch = query.range(start, start + page_size - 1).execute().data
        rows.extend(batch)
        if len(batch) < page_size:
            return rows
        start += page_size


def build_agg_dict(config_df):
    return dict(zip(config_df["id"], config_df["agg_method"]))


def _country(value):
    if not isinstance(value, str) or not value.strip() or value.strip().lower() == "unknown":
        raise ValueError("A valid country is required to combine data.")
    return value.strip().lower()


def combined_df(dataset, client=None):
    """Upsert one form's deduplicated observations into its level summary."""
    if not hasattr(dataset, "df_short") or dataset.df_short is None:
        raise ValueError("dataset.df_short is not set. Run aggregates(dataset) first.")
    level = dataset.metadata.get("level")
    if level not in LEVELS:
        raise ValueError(f"Unsupported dataset level: {level!r}")
    country = _country(dataset.metadata.get("country"))
    client = client or create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

    df = dataset.df_short.copy()
    if "_uuid" not in df or df["_uuid"].isna().any() or df["_uuid"].astype(str).str.strip().eq("").any():
        raise ValueError("Every observation must have a non-empty _uuid.")
    required_ids = {"child": ("school_id", "child_id"), "teacher": ("school_id", "teacher_id"),
                    "school": ("school_id",)}[level]
    for key in required_ids:
        if key not in df:
            raise ValueError(f"{level} observations are missing required {key}.")
        missing = df[key].isna() | df[key].astype(str).str.strip().eq("")
        if missing.any():
            raise ValueError(f"{level} observations have {missing.sum()} missing or invalid {key} value(s).")
    df["_uuid"] = df["_uuid"].astype(str)
    if "country" in df:
        countries = df["country"].dropna().astype(str).str.strip().str.lower()
        if not countries.eq(country).all():
            raise ValueError("Observation country does not match the dataset country.")
    df["country"] = country
    if "date_time" not in df:
        df["date_time"] = dataset.metadata.get("first_submission")
    df = df.drop_duplicates(subset="_uuid", keep="last")
    for column in ("date_time", "year_month"):
        if column in df:
            df[column] = df[column].map(
                lambda value: None if pd.isna(value) else (
                    value.isoformat() if hasattr(value, "isoformat") else value
                )
            )
    df = df.astype(object).where(pd.notna(df), None)

    records = df.to_dict(orient="records")
    table = client.schema("data").table(f"summary_{level}_level")
    for start in range(0, len(records), UPSERT_CHUNK):
        table.upsert(records[start:start + UPSERT_CHUNK], on_conflict="_uuid").execute()
    return df


def _month(value):
    if pd.isna(value) or not str(value).strip():
        return None
    if not isinstance(value, str) and not hasattr(value, "isoformat"):
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    return None if pd.isna(parsed) else parsed.strftime("%Y-%m")


def _prepare_observations(df, level, country, indicators):
    """Select observations with indicators and normalize their reporting month."""
    if df.empty:
        return pd.DataFrame()
    df = df.copy()
    indicator_cols = [name for name in indicators if name in df.columns]
    if not indicator_cols:
        return pd.DataFrame()
    df = df.loc[df[indicator_cols].notna().any(axis=1)].copy()
    if df.empty:
        return df

    if "country" in df:
        countries = df["country"].astype(str).str.strip().str.lower()
        if not countries.eq(country).all():
            raise ValueError(f"{level} summary contains observations from a different country.")
    dates = df["date_time"] if "date_time" in df else pd.Series(None, index=df.index)
    df["_sort_date"] = dates.map(lambda value: pd.to_datetime(value, errors="coerce", utc=True))
    if "year_month" in df:
        year_month = df["year_month"]
        has_month = year_month.notna() & year_month.astype(str).str.strip().ne("")
        invalid_month = has_month & ~year_month.astype(str).str.fullmatch(r"\d{4}-\d{2}")
        if invalid_month.any():
            raise ValueError(f"{level} observations have {invalid_month.sum()} invalid year_month value(s); expected YYYY-MM.")
        dates = year_month.where(has_month, dates)
    df["date_time"] = dates.map(_month)
    df["country"] = country

    required = {"school": SCHOOL_KEYS, "teacher": TEACHER_KEYS, "child": CHILD_KEYS}[level]
    for key in required:
        if key not in df:
            raise ValueError(f"{level} observations with indicators are missing {key}.")
        missing = df[key].isna() | df[key].astype(str).str.strip().eq("")
        if missing.any():
            raise ValueError(f"{level} observations with indicators have {missing.sum()} missing or invalid {key} value(s).")
    return df.sort_values("_sort_date", kind="stable", na_position="last").drop(columns="_sort_date")


def _aggregate(df, keys, dimensions, indicators):
    if df.empty:
        return pd.DataFrame(columns=keys)
    methods = {
        name: method
        for name, method in {**dimensions, **indicators}.items()
        if name in df.columns and name not in keys
        and (name not in ENTITY_COLUMNS or name in keys)
        and (name != "class_id" or keys != SCHOOL_KEYS)
    }
    if not methods:
        return df[keys].drop_duplicates().reset_index(drop=True)
    return df.groupby(keys, as_index=False, dropna=False).agg(methods)


def _merge(left, right, keys, how="outer"):
    """Merge uniquely grouped data, preferring the left side for shared dimensions."""
    merged = left.merge(right, on=keys, how=how, suffixes=("", "__other"), validate="one_to_one" if how == "outer" else "many_to_one")
    for name in right.columns.difference(keys):
        other = f"{name}__other"
        if other in merged:
            merged[name] = merged[name].combine_first(merged[other])
            merged = merged.drop(columns=other)
    return merged


def build_combined_frames(summaries, dimensions, indicators, country):
    """Build the three monthly dataframes from observation data and configuration."""
    country = _country(country)
    dim_methods = build_agg_dict(dimensions)
    methods = {}
    for level in LEVELS:
        config = indicators.loc[indicators["level"] == level]
        methods[level] = build_agg_dict(config)
    if indicators["id"].duplicated().any():
        raise ValueError("Indicator IDs must be unique across levels.")

    data = {
        level: _prepare_observations(summaries[level], level, country, methods[level])
        for level in LEVELS
    }
    child = data["child"]
    if not child.empty and "teacher_id" in child:
        teacher_counts = child.groupby(CHILD_KEYS, dropna=False)["teacher_id"].nunique()
        if (teacher_counts > 1).any():
            raise ValueError("A child has multiple teacher IDs in the same school-month.")

    child_month = _aggregate(child, CHILD_KEYS, dim_methods, methods["child"])
    # Teacher is a relationship on child rows, not a child grouping key.
    if not child.empty and "teacher_id" in child:
        relationships = child.groupby(CHILD_KEYS, as_index=False, dropna=False)["teacher_id"].first()
        child_month = child_month.merge(relationships, on=CHILD_KEYS, validate="one_to_one")
    else:
        child_month["teacher_id"] = pd.Series(dtype="object")

    teacher_month = _aggregate(data["teacher"], TEACHER_KEYS, dim_methods, methods["teacher"])
    child_with_teacher = child
    if not child.empty:
        if "teacher_id" in child:
            child_with_teacher = child.loc[child["teacher_id"].notna() & child["teacher_id"].astype(str).str.strip().ne("")]
        else:
            child_with_teacher = child.iloc[0:0]
    child_teacher = _aggregate(child_with_teacher, TEACHER_KEYS, dim_methods, methods["child"])
    teacher_combined = _merge(teacher_month, child_teacher, TEACHER_KEYS)

    school_month = _aggregate(data["school"], SCHOOL_KEYS, dim_methods, methods["school"])
    child_school = _aggregate(child, SCHOOL_KEYS, dim_methods, methods["child"])
    teacher_school = _aggregate(data["teacher"], SCHOOL_KEYS, dim_methods, methods["teacher"])
    school_combined = _merge(_merge(school_month, teacher_school, SCHOOL_KEYS), child_school, SCHOOL_KEYS)

    # Use only native higher-level indicators when enriching lower-level rows.
    teacher_context = teacher_month
    child_combined = _merge(child_month, teacher_context, TEACHER_KEYS, how="left")
    child_combined = _merge(child_combined, school_month, SCHOOL_KEYS, how="left")
    teacher_combined = _merge(teacher_combined, school_month, SCHOOL_KEYS, how="left")
    return {"child": child_combined, "teacher": teacher_combined, "school": school_combined}


def rebuild_combined(country, client=None):
    """Atomically replace all three combined tables for one country."""
    country = _country(country)
    client = client or create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    dimensions = pd.DataFrame(fetch_all(client, "dimensions", schema="config"))
    indicators = pd.DataFrame(fetch_all(client, "indicators", schema="config"))
    for frame, required, name in [
        (dimensions, {"id", "agg_method"}, "dimensions"),
        (indicators, {"id", "level", "agg_method"}, "indicators"),
    ]:
        if not required.issubset(frame.columns):
            raise ValueError(f"{name} configuration is missing {sorted(required - set(frame.columns))}.")
    summaries = {
        level: pd.DataFrame(fetch_all(client, f"summary_{level}_level", country=country, order="_uuid", schema="data"))
        for level in LEVELS
    }
    frames = build_combined_frames(summaries, dimensions, indicators, country)
    records = {
        level: frame.astype(object).where(pd.notna(frame), None).to_dict(orient="records")
        for level, frame in frames.items()
    }
    client.schema("data").rpc("replace_combined_country", {
        "p_country": country,
        "p_child": records["child"],
        "p_teacher": records["teacher"],
        "p_school": records["school"],
    }).execute()
    return frames


def school_combined(dataset=None, country=None, rollup=True):
    """Compatibility wrapper: persist an optional school form and rebuild all levels."""
    if dataset is not None:
        if dataset.metadata.get("level") != "school":
            raise ValueError("school_combined expects a school dataset.")
        combined_df(dataset)
        country = country or dataset.metadata.get("country")
    if rollup:
        return rebuild_combined(country)
    return None


def combine(dataset, rollup=True):
    """Persist observations; optionally rebuild all levels for the form's country."""
    client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    combined_df(dataset, client=client)
    if rollup:
        return rebuild_combined(dataset.metadata.get("country"), client=client)
    return None
