-- DESTRUCTIVE: drops and recreates the combined tables and clears pipeline outputs.
-- Run in the Supabase SQL editor.
-- Config tables are created/synced with: python -m src.update_config <table> <csv>

drop table if exists data.summary_child_level, data.summary_teacher_level, data.summary_school_level,
  data.combined_child_level, data.combined_teacher_level, data.combined_school_level;
truncate table analytics.reach, analytics.observation_counts, analytics.outcome_monthly,
  analytics.outcome_groups, analytics.indicator_values, analytics.cio_table, analytics.narratives, config.import_log;

create table data.summary_child_level (
  _uuid text primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision
);

create table data.summary_teacher_level (
  _uuid text primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision
);

create table data.summary_school_level (
  _uuid text primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision
);

create table data.combined_child_level (
  id bigint generated always as identity primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision,
  constraint combined_child_level_key unique (country, school_id, child_id, date_time)
);

create table data.combined_teacher_level (
  id bigint generated always as identity primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision,
  constraint combined_teacher_level_key unique (country, school_id, teacher_id, date_time)
);

create table data.combined_school_level (
  id bigint generated always as identity primary key,
  country text,
  school_id text,
  date_time text,
  "admin0" text,
  "admin1" text,
  "class_id" text,
  "teacher_id" text,
  "child_id" text,
  "sex" text,
  "age" double precision,
  "age_group" text,
  "round" text,
  "year_month" text,
  "displacement_status" text,
  "disability" text,
  "literacy" double precision,
  "wellbeing" double precision,
  "perceived_safety" double precision,
  "child_attendance_rate" double precision,
  "cpd_sessions_attended" double precision,
  "teaching_quality_score" double precision,
  "class_size" double precision,
  "teacher_wellbeing" double precision,
  "pss_sessions_delivered" double precision,
  "pss_session_fidelity" double precision,
  "safety_lessons_delivered" double precision,
  "safe_environment_score" double precision,
  "caregiver_sessions_held" double precision,
  "caregiver_attendance_rate" double precision,
  "shock_intensity" double precision,
  "distance_to_school_km" double precision,
  constraint combined_school_level_key unique (country, school_id, date_time)
);

grant usage on schema data to service_role;
grant select, insert, update, delete on
  data.summary_child_level, data.summary_teacher_level, data.summary_school_level,
  data.combined_child_level, data.combined_teacher_level, data.combined_school_level
  to service_role;
grant usage, select on sequence
  data.combined_child_level_id_seq, data.combined_teacher_level_id_seq, data.combined_school_level_id_seq
  to service_role;

-- Install after the six summary/combined tables exist.
-- Replacing all three tables in one transaction avoids partially refreshed dashboards.
create or replace function data.replace_combined_country(
  p_country text, p_child jsonb, p_teacher jsonb, p_school jsonb
) returns void
language plpgsql
security invoker
as $$
declare
  item record;
  columns_sql text;
begin
  if p_country is null or btrim(p_country) = '' or p_country <> lower(btrim(p_country)) then
    raise exception 'p_country must be a non-empty, normalized country';
  end if;
  perform pg_advisory_xact_lock(hashtextextended('combined:' || p_country, 0));
  for item in
    select * from (values
      ('combined_child_level', p_child),
      ('combined_teacher_level', p_teacher),
      ('combined_school_level', p_school)
    ) as inputs(table_name, rows_json)
  loop
    if jsonb_typeof(item.rows_json) is distinct from 'array' then
      raise exception '% rows must be an array', item.table_name;
    end if;
    if exists (
      select 1 from jsonb_array_elements(item.rows_json) row_value
      where row_value->>'country' is distinct from p_country
    ) then
      raise exception '% contains a row for another country', item.table_name;
    end if;
    if exists (
      select 1
      from jsonb_array_elements(item.rows_json) row_value
      cross join lateral jsonb_object_keys(row_value) key_name
      where not exists (
        select 1 from pg_attribute a
        where a.attrelid = format('data.%I', item.table_name)::regclass
          and a.attnum > 0 and not a.attisdropped and a.attname = key_name
          and a.attname <> 'id' and a.attgenerated = '' and a.attidentity = ''
      )
    ) then
      raise exception '% contains columns not present in the destination table', item.table_name;
    end if;

    select string_agg(quote_ident(a.attname), ', ' order by a.attnum)
    into columns_sql
    from pg_attribute a
    where a.attrelid = format('data.%I', item.table_name)::regclass
      and a.attnum > 0 and not a.attisdropped
      and a.attname <> 'id' and a.attgenerated = '' and a.attidentity = '';

    execute format('delete from data.%I where lower(btrim(country)) = $1', item.table_name)
      using p_country;
    execute format(
      'insert into data.%1$I (%2$s) select %2$s from jsonb_populate_recordset(null::data.%1$I, $1)',
      item.table_name, columns_sql
    ) using item.rows_json;
  end loop;
end;
$$;

notify pgrst, 'reload schema';
