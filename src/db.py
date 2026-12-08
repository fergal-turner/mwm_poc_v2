"""Shared Supabase client and cached data loader for the Streamlit app."""

import os

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

COUNTRY_TABLES = {
    "indicator_values", "driver_values", "school_values", "cio_table", "narratives",
    "summary_child_level", "summary_teacher_level", "summary_school_level",
    "combined_child_level", "combined_teacher_level", "combined_school_level",
    "reach", "observation_counts", "outcome_monthly", "outcome_groups",
}
ANALYTICS_TABLES = {
    "indicator_values", "cio_table", "narratives", "reach", "observation_counts",
    "outcome_monthly", "outcome_groups",
}
CONFIG_TABLES = {"indicators", "dimensions", "drivers", "driver_indicators", "import_log"}
DATA_TABLES = {
    f"{kind}_{level}_level"
    for kind in ("summary", "combined")
    for level in ("child", "teacher", "school")
}
ANALYTICS_ORDER = {
    "reach": ("country",),
    "observation_counts": ("country", "month"),
    "outcome_monthly": ("country", "indicator_id", "month"),
    "outcome_groups": ("country", "indicator_id", "month", "dimension", "group_name"),
    "indicator_values": ("country", "driver", "school_id", "variable"),
    "cio_table": ("country", "driver", "context", "implementation_quality", "implementation_quantity"),
    "narratives": ("country", "driver", "table_name"),
}


def new_client():
    """Uncached client for auth calls, so user sessions are never shared across users."""
    return create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))


@st.cache_resource
def get_client():
    """Shared client for read-only data queries."""
    return new_client()


@st.cache_data(ttl=900, show_spinner=False)
def load_data(table, country=None, columns="*", page_size=1000, order=None, not_null=(), equals=(), or_filter=None):
    """Fetch a table (optionally filtered by country) selecting only `columns`."""
    if table in ANALYTICS_TABLES:
        schema = "analytics"
    elif table in CONFIG_TABLES:
        schema = "config"
    elif table in DATA_TABLES:
        schema = "data"
    else:
        raise ValueError(f"No dashboard schema configured for table {table!r}.")
    client = get_client()
    rows, start = [], 0

    while True:
        query = client.schema(schema).table(table).select(columns)
        if country is not None and table in COUNTRY_TABLES:
            query = query.ilike("country", country)
        for column, value in equals:
            query = query.eq(column, value)
        for column in not_null:
            query = query.not_.is_(column, "null")
        if or_filter:
            query = query.or_(or_filter)
        order_columns = list(dict.fromkeys(([order] if order else []) + list(ANALYTICS_ORDER.get(table, ()))))
        for column in order_columns:
            query = query.order(column)

        page = query.range(start, start + page_size - 1).execute().data
        rows.extend(page)

        if len(page) < page_size:
            break
        start += page_size

    return pd.DataFrame(rows)
