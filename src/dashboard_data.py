"""Data queries and transformations shared by dashboard pages."""

import pandas as pd
import streamlit as st

from db import load_data
from build_analytics_tables import build_reach_tables, outcome_series, reporting_month


LEVELS = ("child", "teacher", "school")
DISAGGREGATIONS = (
    ("sex", "Sex"),
    ("age_group", "Age group"),
    ("disability", "Disability"),
    ("displacement_status", "Displacement status"),
)


def load_config():
    indicators = load_data("indicators", columns="id,level,label,description,active")
    links = load_data("driver_indicators")
    if indicators.empty:
        indicators = pd.DataFrame(columns=["id", "level", "label", "description", "active"])
    if links.empty:
        links = pd.DataFrame(columns=["indicator_id", "role"])
    return indicators, links


def load_summaries(country, indicators):
    results = {}
    for level in LEVELS:
        ids = indicators.loc[(indicators["active"] == True) & (indicators["level"] == level), "id"].tolist()
        columns = list(dict.fromkeys(["school_id", "teacher_id", "child_id", "date_time", "year_month"] + ids))
        results[level] = load_data(
            f"summary_{level}_level", country, columns=",".join(columns), order="_uuid",
        )
    return results


def load_combined_level(country, level, indicators):
    ids = indicators.loc[(indicators["active"] == True) & (indicators["level"] == level), "id"].tolist()
    columns = list(dict.fromkeys(
        ["school_id", "date_time"] + [name for name, _ in DISAGGREGATIONS] + ids
    ))
    return load_data(f"combined_{level}_level", country, columns=",".join(columns), order="id")


def load_outcome_data(country, level, indicator, include_disaggregations=True):
    columns = ["date_time", indicator]
    if include_disaggregations:
        columns += [name for name, _ in DISAGGREGATIONS]
    return load_data(
        f"combined_{level}_level", country, columns=",".join(dict.fromkeys(columns)),
        order="id", not_null=(indicator,),
    )


def load_dashboard_analytics(country):
    reach = load_data("reach", country)
    counts = load_data("observation_counts", country, order="month")
    outcomes = load_data("outcome_monthly", country, order="month")
    return reach, counts, outcomes


def recent_observation_counts(country, now):
    """Count summary records by level for the current and previous UTC months."""
    current = pd.Timestamp(now).to_period("M")
    previous = current - 1
    start = (previous.start_time - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    end = ((current + 1).start_time + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    date_filter = (
        f"year_month.in.({previous},{current}),"
        f"and(date_time.gte.{start},date_time.lt.{end})"
    )
    result = {}
    for level in LEVELS:
        rows = load_data(
            f"summary_{level}_level", country, columns="date_time,year_month",
            order="_uuid", or_filter=date_filter,
        )
        months = reporting_month(rows)
        result[level] = {
            "current": int(months.eq(str(current)).sum()),
            "previous": int(months.eq(str(previous)).sum()),
        }
    return result


def analytics_reach(reach, counts, now):
    if len(reach) != 1:
        raise ValueError("Dashboard reach is missing or has duplicate country rows; rebuild analytics.")
    previous = (pd.Timestamp(now).to_period("M") - 1).strftime("%Y-%m")
    result = reach.iloc[0].to_dict()
    result["previous_month"] = previous
    result["last_month_points"] = int(counts.loc[counts["month"] == previous, "count"].sum()) if not counts.empty else 0
    result["latest_month"] = counts["month"].max() if not counts.empty else None
    return result


def analytics_series(outcomes, indicator):
    if outcomes.empty:
        return pd.DataFrame(columns=["month", "value", "count"])
    data = outcomes.loc[outcomes["indicator_id"] == indicator, ["month", "value", "count"]].copy()
    if data.empty:
        return pd.DataFrame(columns=["month", "value", "count"])
    data["month"] = pd.to_datetime(data["month"], format="%Y-%m", errors="raise")
    data = data.set_index("month").sort_index()
    data = data.reindex(pd.date_range(data.index.min(), data.index.max(), freq="MS"))
    return data.rename_axis("month").reset_index()


def load_outcome_groups(country, indicator):
    return load_data("outcome_groups", country, order="month", equals=(("indicator_id", indicator),))


def analytics_disaggregation(groups, dimension, month):
    if groups.empty:
        return pd.DataFrame(columns=["group", "value", "count"])
    data = groups.loc[groups["dimension"] == dimension].copy()
    if month is not None:
        data = data.loc[data["month"] == month]
    if data.empty:
        return pd.DataFrame(columns=["group", "value", "count"])
    data["weighted_value"] = data["value"] * data["count"]
    result = data.groupby("group_name", as_index=False).agg(
        weighted_value=("weighted_value", "sum"), count=("count", "sum")
    )
    result["value"] = result["weighted_value"] / result["count"]
    return result.rename(columns={"group_name": "group"})[["group", "value", "count"]]


def load_all_drivers_data(country):
    indicators = load_data(
        "indicator_values", country, columns="school_id,driver,variable_level,value",
    )
    links = load_data("driver_indicators", columns="driver_id,role,indicator_id,benchmark")
    drivers = load_data("drivers", columns="driver_id,label,description")
    return indicators, links, drivers


def load_cio_data(country):
    indicators = load_data(
        "indicator_values", country,
        columns="school_id,driver,variable,variable_level,value,value_binary",
    )
    cio = load_data(
        "cio_table", country,
        columns="driver,context,implementation_quantity,implementation_quality,outcome,schools",
    )
    narratives = load_data("narratives", country, columns="driver,table_name,narrative")
    return indicators, cio, narratives


@st.cache_data(ttl=3600)
def load_driver_info():
    rows = load_data("drivers", columns="driver_id,label,description").to_dict("records")
    return {row["driver_id"]: row for row in rows}


def prepare_driver_plot_data(indicator_table, driver_indicators, drivers):
    plot_df = (
        indicator_table.groupby(["driver", "variable_level", "school_id"])["value"]
        .first().unstack("variable_level").reset_index()
    )
    bench = (driver_indicators.drop_duplicates(["driver_id", "role"])
             .set_index(["driver_id", "role"])[["benchmark", "indicator_id"]])
    driver_meta = drivers.drop_duplicates("driver_id").set_index("driver_id")
    return plot_df, bench, driver_meta


def outcome_config(links, indicators):
    """Return one row per configured outcome, with its native level and label."""
    required_links = {"role", "indicator_id"}
    required_indicators = {"id", "level", "label", "description", "active"}
    if not required_links.issubset(links.columns) or not required_indicators.issubset(indicators.columns):
        raise ValueError("Outcome configuration is missing required columns.")
    outcomes = links.loc[links["role"] == "outcome", ["indicator_id"]].drop_duplicates()
    metadata = indicators.loc[indicators["active"] == True, ["id", "level", "label", "description"]]
    outcomes = outcomes.merge(metadata, left_on="indicator_id", right_on="id", how="left", validate="one_to_one")
    if outcomes["level"].isna().any() or not outcomes["level"].isin(LEVELS).all():
        raise ValueError("An outcome has missing, inactive, or unsupported indicator metadata.")
    outcomes["label"] = outcomes["label"].fillna("").astype(str).str.strip()
    outcomes["label"] = outcomes["label"].where(outcomes["label"].ne(""), outcomes["indicator_id"])
    outcomes["description"] = outcomes["description"].fillna("")
    return outcomes.reset_index(drop=True)


def configured_sub_indicators(links, outcome_id):
    """Find explicitly linked sub-indicators; never infer them from raw columns."""
    sub = links.loc[links["role"] == "sub_indicator"]
    if sub.empty:
        return []
    if ("parent_indicator_id" not in sub.columns or sub["parent_indicator_id"].isna().any()
            or sub["parent_indicator_id"].astype(str).str.strip().eq("").any()):
        raise ValueError("Sub-indicators require parent_indicator_id in driver_indicators.")
    return sub.loc[sub["parent_indicator_id"] == outcome_id, "indicator_id"].drop_duplicates().tolist()


def reach_metrics(summaries, indicators, now):
    reach, counts = build_reach_tables("", summaries, indicators)
    result = analytics_reach(reach, counts, now)
    result.pop("country")
    return result


def disaggregation_observations(frame, indicator, dimension, month):
    if frame.empty or dimension not in frame:
        return pd.DataFrame(columns=["group", "value"])
    rows = frame["date_time"] == month if month is not None else pd.Series(True, index=frame.index)
    data = frame.loc[rows, [dimension, indicator]].copy()
    data["value"] = pd.to_numeric(data[indicator], errors="coerce")
    data["group"] = data[dimension].astype("string").str.strip()
    data = data.dropna(subset=["group", "value"])
    data = data.loc[data["group"].ne("")]
    return data[["group", "value"]]


def disaggregation(frame, indicator, dimension, month):
    data = disaggregation_observations(frame, indicator, dimension, month)
    return (data.groupby("group", as_index=False)["value"]
            .agg(value="mean", count="size").sort_values("group"))


@st.cache_data
def get_driver_data(driver, plot_df, bench, driver_meta):
    driver_df = plot_df[plot_df['driver'] == driver]
    quality_benchmark, quality_label = bench.loc[(driver, "implementation_quality")]
    quantity_benchmark, quantity_label = bench.loc[(driver, "implementation_quantity")]
    quality_label = quality_label.replace("_", " ").title()
    quantity_label = quantity_label.replace("_", " ").title()
    driver_name = driver_meta.at[driver, 'label']
    driver_description = driver_meta.at[driver, 'description']
    return driver_df, quality_benchmark, quantity_benchmark, quality_label, quantity_label, driver_name, driver_description


@st.cache_data
def wide_table(table, level, binary = False):
    if binary == False:
        wide = table.pivot(index=level, columns="variable", values = "value")
    else:
       wide = table.pivot(index=level, columns = "variable", values="value_binary")

    level_dict = dict(zip(table["variable"], table["variable_level"]))

    suffix_dict = {
        "outcome": " \n(Outcome)",
        "context": " \n(Context)",
        "implementation_quality": " \n(Quality)",
        "implementation_quantity": " \n(Quantity)"
    }

    rename_dict = {
        col: f"{col}\n{suffix_dict[level_dict[col]]}"
        for col in wide.columns
        if col in level_dict
    }

    wide = wide.rename(columns=rename_dict)

    order = {
    " \n(Context)": 0,
    " \n(Quality)": 1,
    " \n(Quantity)": 2,
    " \n(Outcome)": 3
    }

    sorted_cols = sorted(
        wide.columns,
        key=lambda c: next(
            (v for k, v in order.items() if c.endswith(k)),
            999  # columns without a suffix go last
        )
    )

    wide = wide[sorted_cols]

    wide.columns = wide.columns.str.replace("_", " ").str.title()
    wide = wide.round(2)

    return wide


def average_first(df):
    schools = sorted(i for i in df.index if i != "average")
    return df.loc[[i for i in ["average"] if i in df.index] + schools]
