# MwM Proof of Concept V2 - Code Documentation

## Overview

This codebase implements a complete data pipeline for collecting, processing, and visualizing educational survey data from multiple countries. The system supports data ingestion from **Kobo Toolbox** (cloud-based survey platform) or local CSV/Excel files, with automatic deduplication, indicator/dimension aggregation, and interactive dashboards.

The architecture follows a **modular pipeline design** where data flows through distinct transformation stages, each handled by a separate module.

### Dashboard appearance

The CIO combinations and all-drivers pages have a Light/Dark selector in the
sidebar. The choice is shared between pages for the current Streamlit session.
Shared rules are in `src/styles/shared.css`, with colour overrides in
`src/styles/light.css` and `src/styles/dark.css`. To use them on another page,
call `select_ui_theme()` and then `apply_ui_theme(name)` from `src/theme.py`;
the latter returns the colours for Plotly charts.
For a bordered Streamlit container to use the shared card treatment, give it
a unique key beginning with `mwm_card_`.
The CIO table colours numeric text relative to the average row: red below,
neutral at, and green above, with intensity scaled within each column.
Select boxes, multi-selects and text areas use the selected appearance's
control, text, border and focus colours, including their dropdown menus.
Action buttons use panel colours and Oswald text, with themed hover and focus
states; primary actions retain a distinct border.

Dashboard queries and data preparation live in `src/dashboard_data.py`;
figure functions live in `src/dashboard_charts.py`; reusable Streamlit
presentation elements live in `src/dashboard_elements.py`. The lower-level
Supabase client and cached loader remain in `src/db.py`.

### Homepage and outcomes

The homepage counts observed schools and school-scoped teacher/child IDs across
summary observations. Reach's indicator observations are non-empty native-level
indicator values. Recent data counts summary records by child, teacher and
school level for the current UTC calendar month and compares them with the
previous month; a record can contain multiple indicator values. The recent
queries are filtered to those months and run in a parallel fragment.
Homepage sections and their KPI cards stretch to match their neighbours in each
row, while growing with their content.
Outcome snapshots and charts use monthly means from each indicator's native
combined table. Homepage status colours compare the first and latest means,
assuming higher is better; orange means no change at displayed precision.
Missing comparisons have no status colour. Changes compare overall means,
not matched individuals; missing months remain gaps. Disaggregation cards
default to the outcome's latest available month.

Outcome tabs come from `driver_indicators` rows with `role = 'outcome'` and
active indicator metadata. To show sub-indicators in future, add a
`parent_indicator_id` column to `driver_indicators` and link active indicators
with `role = 'sub_indicator'` to their parent outcome ID. Raw input columns are
not treated as sub-indicators. Expand **Performance timings** on either page for
server-side query, calculation and chart-submission timings.

After rendering the homepage, a parallel fragment warms the selected country's
driver and CIO queries, the default outcome's group means, and the school
report's driver, school and default-school month options. Pages still load data
normally if warming has not completed or the 15-minute cache has expired.
Other countries, distributions and individual report calculations remain
on-demand. Prefetching adds database traffic and requires Streamlit 1.65 or later.

Disaggregations default to the latest month with an outcome value;
**Show all months** pools all available monthly observations, weighted by
record count. Trends and headline metrics continue to cover the full history.
The page reads precomputed monthly and group means from `analytics`. Only when
**Show distributions** is enabled does it fetch the selected outcome's non-null
observations and dimensions from the native combined table. Changing the
disaggregation controls reruns only that section of the page.

### School reports

Open **School Summary**, choose a country, school, reporting month and drivers,
and build the preview. The month defaults to the latest recorded month for the
school. Each driver has outcome, quality and quantity rows,
showing the selected month's mean, change from the most recent earlier
month with data (with its date), and configured reference. Edit each generated
summary and optionally add a coach's note before preparing the self-contained
mobile HTML and A4 PDF downloads. Changing selections or notes invalidates
outdated downloads. Editing notes or preparing downloads reruns only the report
preview; changing a selector still reruns the page.

All rows use the actual native combined records in Supabase, filtered to the
chosen school and country. Small groups are included, both in the selected
month and when finding the previous observation. References configured for non-mean reporting
calculations are shown as a different basis, without an automatic comparison
to monthly means. Above/below descriptions do not presume whether higher is
better. Monthly means can involve different people; changes do not establish
causation. Downloads contain monthly means rather than raw records, but a mean
based on a small group can disclose individual values.

**Synthetic data only:** the app's login is disabled, school-level
authorization is not enforced, and the shared Supabase client may bypass RLS.
Do not deploy these reports with real school data until authentication, per-school
authorization, database permissions and appropriate disclosure controls have
been designed and verified.

### Analytics tables and migration

Review and run `config/analytics_migration.sql` in the Supabase SQL editor; it
creates `analytics`, copies the existing public CIO tables without deleting
them, and installs transactional replacement functions. The new homepage and
outcome tables start empty and must be rebuilt. Expose `analytics` in Supabase's
API settings and configure schema usage, table privileges, and RLS policies for
the dashboard reader and pipeline writer. After the function migration below,
the writer needs EXECUTE on
`analytics.replace_dashboard_analytics(text,jsonb,jsonb,jsonb,jsonb)` and
`analytics.replace_analytics_cio(text,text,jsonb,jsonb,jsonb)`; both run with
the caller's permissions. Do not expose writer credentials to the browser.
The `data` combined tables remain necessary for on-demand distributions.

After rebuilding the combined tables, run:

```python
from src.build_analytics_tables import rebuild_dashboard_tables, build_cio_results, list_drivers
from src.db import new_client

client = new_client()
frames = rebuild_dashboard_tables("syria", client=client)
for driver in list_drivers(client):
    build_cio_results("syria", "school", driver, client=client)
```

`build_dashboard_tables` returns ordinary DataFrames from input DataFrames
without requiring a database. `build_long_binary_from_frames` and
`build_cio_table` likewise calculate CIO frames from input DataFrames. Reach counts use summary observations, including
undated observations in the total; monthly counts exclude undated observations.
Monthly outcome and group means use native combined rows, including configured
sub-indicators. All-month group means are weighted by their observation counts.
Rebuild after data or configuration changes. Each replacement is atomic for its
country (or country/driver for CIO); refresh Streamlit's cache after a rebuild
or wait for its 15-minute TTL. Existing narratives are reused unless
`regenerate_narratives=True`.
Generating narratives requires `OPENAI_API_KEY` and sends CIO aggregates to
the configured OpenAI service.

### Configuration and data schemas

For an existing database with the six public summary/combined tables and the
four configuration tables plus `import_log`, back up first and run
`config/schema_migration_preflight.sql` separately. Review its output and any
external clients or dynamic SQL that it cannot discover. Update any additional
functions or clients that reference the old names before switching.

During a maintenance window, review and run `config/schema_migration.sql`.
It moves the existing tables rather than copying them, preserving rows,
constraints, indexes, table privileges, RLS settings, and attached policies.
It updates `public.replace_combined_country` for the `data` tables, grants the
pipeline's `service_role` access, and creates an empty `private` schema without
application-role access. Existing external functions containing old table names
are not automatically rewritten. The migration fails if `private` already
exists or a destination table conflicts.

After both migrations, review and run `config/move_pipeline_functions.sql`.
It moves the existing analytics replacement functions into `analytics` and
the combined-table replacement function into `data`, retaining ownership and
execute grants. The pipeline calls `analytics.replace_dashboard_analytics`,
`analytics.replace_analytics_cio`, and `data.replace_combined_country`; deploy
the updated code only after these functions have moved. The migration leaves
the old public CIO tables untouched. Review any external consumers and existing
function grants separately before removing legacy tables or broadening access.

Add `config` and `data` to Supabase's exposed schemas alongside the existing
schemas, and deploy these code changes at the same time. Do **not** expose
`private`. Existing table grants remain attached, but roles other than
`service_role` need carefully scoped schema usage and appropriate table
privileges and RLS policies before accessing the moved tables. A service role
bypasses RLS; keep its key server-side. The future school lookup needs its own
least-privilege access design and policies before it contains data; database
owners and privileged administrators can still access the private schema.

---

## System Architecture

### Data Flow Pipeline

```
INPUT
  ↓
[ingest.py] → Import from Kobo API or file, remove PII, generate UUIDs
  ↓
[aggregate.py] → Compute indicators/dimensions from config, create summary metadata
  ↓
[combine.py] → Deduplicate observations and rebuild monthly combined tables
  ↓
[build_analytics_tables.py] → Build dashboard and CIO analytics
  ↓
[app.py] → Load analytics and display interactive dashboards
```

---

## Module Reference

### 1. **ingest.py** - Data Import & Preparation

**Purpose**: Import survey data from Kobo Toolbox API or local files, with metadata extraction and privacy protection.

**Key Classes & Functions**:

- **`build_dataset()`** - Main entry point for importing data
  - Accepts Kobo API credentials OR file path
  - Extracts metadata (form ID, submission dates, country, survey level)
  - Removes recognised person and school name columns before processing
  - Generates deterministic UUIDs for each row (for deduplication)
  - Logs import to `data/import_log.csv`
  - Returns: `DataSet` object ready for aggregation

- **`DataSet`** - Container class holding raw survey data
  - `.df` - Raw response dataframe
  - `.qdf` - Question metadata (from Kobo schema)
  - `.cdf` - Choice options metadata
  - `.metadata` - Form ID, submission dates, country, level, UUID columns
  - Methods:
    - `.split_multi()` - Expand select_multiple columns into binary columns
    - `.split_group_name()` - Clean column names from repeat groups

- **Helper Functions**:
  - `add_uuid()` - Generate row UUIDs using high-entropy column combinations
  - `drop_child_name_cols()` - Remove recognised person and school name columns
  - `add_to_log()` - Parse and validate metadata, prompt for missing values
  - `update_log()` - Record final metadata to import log
  - `import_data()` - Read CSV/Excel files with delimiter detection
  - `get_kobo_data()` - Fetch data from Kobo API with repeat group handling
  - `split_multi()` - Expand space-separated multi-select values

**Example Usage**:
```python
from src.ingest import build_dataset

# From Kobo API
dataset = build_dataset(
    BASE_URL="https://kf.kobotoolbox.org/api/v2/assets/",
    ASSET_ID="abc123xyz",
    API_KEY="your_api_token",
    metadata_overrides={"country": "Kenya"}
)

# From CSV file
dataset = build_dataset(
    file_path="data/input/survey.csv",
    metadata_overrides={"level": "child", "country": "Uganda"}
)
```

---

### 2. **aggregate.py** - Indicator & Dimension Calculation

**Purpose**: Transform raw columns into indicators and dimensions using configuration files.

**Configuration-Driven Design**:
- Reads `config/<level>_config.json` (e.g., `child_config.json`)
- Reads `config/dimensions_config.json`
- Resolves which columns map to configured indicators/dimensions
- Computes derived dimensions (binning, transformations)
- Calculates indicators (sum, mean, divide, max operations)

**Key Function**:

- **`aggregates(dataset)`** - Main aggregation pipeline
  - Processes dimensions: maps columns, bins numeric values into categories
  - Processes indicators: resolves columns, computes based on agg_type
    - `simple` indicators: direct column mapping
    - `calculated` indicators: arithmetic operations (sum, mean, divide, max)
    - `aggregate` indicators: derived from multiple calculated indicators
  - Handles missing configurations gracefully (logs available/missing indicators)
  - Populates `dataset.df_short` (only indicator/dimension/UUID columns)
  - Populates `dataset.df_summary` (availability metadata)
  - Returns: Updated dataset ready for combining

**Config File Structure**:
```json
{
  "indicators": [
    {
      "id": "indicator_name",
      "type": "numeric|ordinal|categorical",
      "agg_type": "simple|calculated|aggregate",
      "columns": ["source_col"],
      "calc": {
        "op": "sum|mean|divide|max",
        "columns": ["col1", "col2"],
        "by": 5  // for divide operation
      }
    }
  ]
}
```

---

### 3. **combine.py** - Persistent Combined Datasets

**Purpose**: Persist deduplicated observations and build monthly, dashboard-ready tables in Supabase.

- Before summary upsert, every observation must have a nonblank school ID;
  child and teacher observations also require their respective ID. Recognised
  aliases are listed in `src/aggregate.py` and `config/dimensions_config.csv`.
  For child-level forms only, `uid` is used as `child_id` if no other child ID
  column is present. If an ID column exists but contains blanks, the import
  fails instead of substituting names or another column.
- Name-field removal is based on recognised column names; it cannot detect
  names entered as ID values or all possible name-field variations. Parent
  surveys and parent-level tables are not currently supported.
- `summary_child_level`, `summary_teacher_level` and `summary_school_level` contain
  observations upserted by `_uuid`.
- `combined_child_level` has one row per country, school, child and month;
  matching teacher and school data are repeated on each child row.
- `combined_teacher_level` has one row per country, school, teacher and month,
  including child aggregates and matching school data.
- `combined_school_level` has one row per country, school and month, including
  child and teacher aggregates. School rollups are computed directly from the
  summaries, so repeated higher-level values are not counted multiple times.

Joins use `teacher_id` within country, school and month. Missing higher-level
matches leave null values; rows without any native-level indicator are omitted.
Configured indicator and dimension `agg_method` values govern aggregation.
The reporting month is `year_month` (when configured and available, in `YYYY-MM`
format), otherwise `date_time`. Rows with indicators need a valid country,
school, month and, at child/teacher level, the appropriate entity ID. A child
cannot have multiple teacher IDs in one school-month.

```python
from src.combine import combine, rebuild_combined

combine(dataset, rollup=False)  # Repeat for forms in a batch
frames = rebuild_combined(dataset.metadata["country"])  # Rebuild all three once
# Alternatively, combine(dataset) persists and rebuilds immediately.
```

The schema migration above assumes these six tables already exist. The rollup
function runs with the caller's permissions and replaces all three country
tables atomically. The synthetic reset
script `synthetic_v2/schema.sql` creates the new tables and function directly;
it is destructive and must only be used for a disposable database.

---

### 4. **output.py** - Raw Data Export

**Purpose**: Write processed datasets to timestamped CSV files with deduplication and version control.

**Key Functions**:

- **`output_df(dataset)`** - Export dataset to CSV
  - Writes to `output/<country>/<level>/<form_id>_<country>_<date>.csv`
  - Checks for existing file and compares UUIDs
  - If no data loss: overwrites with updated rows
  - If data loss detected: creates timestamped backup (e.g., `..._2024-06-26_15-30-45.csv`)
  - Prints warning about missing rows

- **`add_uuid(df, hash_cols)`** - Generate row UUIDs

---

### 5. **report.py** - Visualization & Analysis

**Purpose**: Generate charts and figures for dashboard display.

**Key Functions**:

- **`classify_series(col)`** - Infer data type (categorical, numeric, ordinal)
  - Uses name and cardinality heuristics
  - Returns category and range descriptor

- **`classify_from_config(col, level, config_dir)`** - Classify using config files
  - Reads indicator/dimension types from JSON config
  - More reliable than heuristics

- **`vars_from_df(df, config_dir)`** - Extract available indicators & dimensions
  - Filters configured indicators/dimensions to those present in df
  - Used by app.py to load data from combined CSV

- **`data_map(dataset)`** - Build metadata dataframe
  - Returns columns: name, ind_type, category, range

- **`plotter(kind, plot, df, dim, ind)`** - Render single chart
  - `kind`: "static" (matplotlib) or "dynamic" (plotly)
  - `plot`: "mean_bar", "stacked_bar", "line", "scatter"
  - Returns figure object

- **`fig_list(dataset, preferred_plot=None, max_figs=10)`** - Generate indicator/dimension pairs
  - Returns DataFrame of (indicator, dimension, plot_type) combinations
  - Filters to valid chart types based on data

---

### 6. **app.py** - Streamlit Dashboard

**Purpose**: Interactive web dashboard for exploring survey data by level (child/teacher/school) and filtering by dimensions.

**Features**:
- **Dashboard Page**:
  - Three tabs (Child, Teacher, School level data)
  - Sidebar filters for geographic/categorical dimensions (admin levels, school)
  - One tab per indicator with charts showing breakdown by dimensions
  - Date range filtering for time-series data
  - Automatic chart type selection (bar, line, scatter, stacked) based on data types

- **Input/Output Page**:
  - File upload interface (CSV/Excel)
  - Kobo API connection (with asset ID and API key)
  - Real-time metadata entry forms
  - Processing status feedback

**Key Functions**:
- `load_classification_maps()` - Load indicator/dimension type mappings
- `load_data(level, country)` - Load combined data for a level/country
- `render_tab(df, summary, level, label)` - Render tab with indicators and filters
- `render_school_tab(df, summary, level, label)` - School-specific renderer

**Run**:
```bash
streamlit run src/app.py
```

---

### 7. **dashdash.py** - Plotly Dash Dashboard (Alternative)

**Purpose**: Alternative dashboard using Plotly Dash framework (similar to app.py but with Dash). **This is just a test - not really fleshed out yet**

**Features**:
- Similar layout and functionality to app.py
- Useful for production deployments or non-Streamlit environments

---

### 8. **theme.py** - Branding & Visualization

**Purpose**: Centralized color schemes and matplotlib styling for Save the Children branding.

**Key Components**:

- **`Colors`** class - Brand color palette
  - Primary: red, purple, blue, green, yellow
  - Shades: light, medium, dark variants
  - Greys: grey_100 to grey_1000

- **`get_ordinal_colors(n)`** - Return color palette for n categories (3-7)
  - Ordinal palettes range from red (low) to green (high)

- **`sc_theme()`** - Apply Save the Children matplotlib theme
  - Sets fonts, colors, gridlines, figure format
  - Used by static plotting functions

---

### 9. **utils.py** - Shared Helpers

**Purpose**: Utility functions used across modules.

**Key Functions**:

- **`find_project_root(start_path, marker_file="path_config.json")`** - Locate project root
  - Searches up directory tree for `path_config.json`

- **`get_project_context(start_path, marker_file="path_config.json")`** - Get project paths
  - Reads `path_config.json`
  - Returns: dict with `project_root`, `config_dir`, `output_dir`, `data_dir`, `input_dir`

- **`find_hash_columns(df)`** - Select columns for UUID generation
  - Chooses 3-12 columns with high uniqueness and low missing data
  - Ensures deterministic UUIDs across imports

- **`make_uuid(row, hash_cols)`** - Generate MD5 hash-based UUID
  - Concatenates hash columns with '|' separator
  - Returns hex string

---

## Configuration Files

Located in `config/`:

### **`path_config.json`**
Maps logical directory names to relative paths:
```json
{
  "config_dir": "config",
  "data_dir": "data",
  "input_dir": "data/input",
  "output_dir": "data/output"
}
```

### **`child_config.json` / `teacher_config.json` / `school_config.json`**
Defines indicators for each survey level:
```json
{
  "indicators": [
    {
      "id": "indicator_id",
      "type": "numeric|ordinal|categorical",
      "level": "child|teacher|school",
      "agg_type": "simple|calculated|aggregate",
      "columns": ["source_column"],
      "calc": {
        "op": "sum|mean|divide|max",
        "columns": ["col1", "col2"],
        "by": 5
      },
      "agg_method": "mean|sum"
    }
  ]
}
```

### **`dimensions_config.json`**
Defines dimensions (breakdowns) across all levels:
```json
{
  "dimensions": [
    {
      "id": "dimension_id",
      "type": "categorical|ordinal|numeric|derived",
      "columns": ["source_column"],
      "agg_method": "first",
      "operation": "bin",  // for derived
      "bins": [
        {"min": 0, "max": 10, "label": "Very Low"},
        {"min": 11, "max": 20, "label": "Low"}
      ]
    }
  ]
}
```

---

## Data Model

### Import Log (`data/import_log.csv`)
Tracks all imported datasets:
- `form_id`: Unique form identifier (used to link repeat imports)
- `survey_name`: Human-readable survey name
- `level`: Survey level (child/teacher/school)
- `first_submission`: Earliest response timestamp
- `last_submission`: Latest response timestamp
- `rows`: Row count
- `country`: Country name
- `_uuid_cols`: Comma-separated column names used for UUID generation
- `logged_at`: Timestamp when imported

---

## Data Privacy

### PII Protection
- Child names automatically removed during import (`drop_child_name_cols()`)
- All personally identifiable information is stripped before aggregation
- Only UUIDs retained for deduplication

### UUID-Based Deduplication
- Deterministic hash-based UUIDs ensure rows are uniquely identified across imports
- Same raw data always produces same UUID
- Enables safe merging of multiple imports without manual deduplication

---

## Workflow Examples

### Example 1: Import Kobo Data, Aggregate, and Visualize

```python
from src.ingest import build_dataset
from src.aggregate import aggregates
from src.combine import combine

# 1. Import from Kobo
dataset = build_dataset(
    BASE_URL="https://kf.kobotoolbox.org/api/v2/assets/",
    ASSET_ID="abc123xyz",
    API_KEY="your_token",
    metadata_overrides={"country": "Kenya"}
)

# 2. Compute indicators & dimensions
dataset = aggregates(dataset)

# 3. Merge into combined dataset for level/country
combined = combine(dataset)
print(f"Child-month rows: {len(combined['child'])}")

# 4. Open dashboard
# streamlit run src/app.py
```

### Example 2: Import CSV File

```python
from src.ingest import build_dataset
from src.aggregate import aggregates
from src.combine import combine

dataset = build_dataset(
    file_path="data/input/my_survey.csv",
    metadata_overrides={
        "form_id": "myform01",
        "survey_name": "School Survey Round 1",
        "level": "school",
        "country": "Uganda"
    }
)

dataset = aggregates(dataset)
combined = combine(dataset)
```

---

## Troubleshooting & Common Tasks

### Add New Indicator
1. Edit `config/<level>_config.json`
2. Add entry to `indicators` array with `id`, `type`, `agg_type`, and `calc` rule
3. Re-run `aggregates()` - new indicator will be computed automatically

### Add New Dimension
1. Edit `config/dimensions_config.json`
2. Add entry to `dimensions` array with `id`, `type`, and `columns`
3. For derived dimensions (e.g., age groups), set `type: "derived"` and `operation: "bin"` with `bins` rules

### Check Data Quality
```python
from src.combine import fetch_all
from src.db import get_client

rows = fetch_all(get_client(), "summary_child_level", country="Kenya", schema="data")
print(f"Child observations: {len(rows)}")
```

### Detect & Resolve Duplicates
- The UUID system handles duplicates automatically
- Check `data/import_log.csv` to see if same form was imported multiple times
- Each import creates new rows with same UUID if data unchanged (deduplication merges them)

### Change Aggregation Method
1. Edit `config/<level>_config.json` or `config/dimensions_config.json`
2. Change `agg_method` (e.g., "mean" → "sum")
3. Re-aggregate and re-combine data

---

## File Structure Quick Reference

```
MwM Proof of Concept V2/
├── src/                          # Python modules
│   ├── __init__.py
│   ├── app.py                    # Streamlit dashboard
│   ├── dashdash.py               # Plotly Dash dashboard
│   ├── ingest.py                 # Data import & preparation
│   ├── aggregate.py              # Indicator/dimension calculation
│   ├── combine.py                # Persist observations and rebuild monthly tables
│   ├── output.py                 # Raw data export
│   ├── report.py                 # Visualization helpers
│   ├── theme.py                  # Branding & colors
│   └── utils.py                  # Shared utilities
├── config/                       # Configuration files
│   ├── child_config.json         # Child-level indicators
│   ├── teacher_config.json       # Teacher-level indicators
│   ├── school_config.json        # School-level indicators
│   └── dimensions_config.json    # Dimension definitions
├── data/                         # Data directory
│   ├── input/                    # Raw input files
│   │   ├── aser_sample.csv
│   │   └── school_sample.csv
│   ├── output/                   # Legacy local output
│   │   └── <country>/tables/
│   │       ├── combined_child_level.csv
│   │       ├── combined_teacher_level.csv
│   │       ├── combined_school_level.csv
│   │       └── *_summary.json
│   └── import_log.csv            # Import tracking log
├── notebooks/                    # Jupyter notebooks
│   └── test_notebook.ipynb
├── path_config.json              # Path mappings
├── requirements.txt              # Python dependencies
├── README_MwM-POC_Architecture.md # Architecture overview
└── README.md                     # This file
```

---

## Dependencies

See `requirements.txt` for full list. Key packages:
- `pandas` - Data manipulation
- `streamlit` - Web dashboard
- `plotly` / `plotly-express` - Interactive charts
- `matplotlib` / `seaborn` - Static charts
- `requests` - HTTP client for Kobo API
- `openpyxl` / `xlrd` - Excel file support

---

## Next Steps for New Team Member

1. **Understand the pipeline**: Read this README and review the architecture diagram in `README_MwM-POC_Architecture.md`
2. **Explore sample data**: Check `data/input/` for example CSVs
3. **Run a test import**: Use `build_dataset()` with a sample file
4. **Review configs**: Edit a small config file to understand the structure
5. **Start the dashboard**: Run `streamlit run src/app.py`
6. **Trace code**: Follow a value through the pipeline (ingest → aggregate → combine → app)

---

## Contact & Support

For questions about specific functions, see docstrings in the source code. Each function has detailed parameter descriptions and usage notes.
