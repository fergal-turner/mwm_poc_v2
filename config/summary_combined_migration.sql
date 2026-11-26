-- One-time migration from the old three-table layout. Back up the database first.
-- Run in the Supabase SQL editor, then run config/combined_rollup.sql.
-- The old child and teacher tables contain observations, not monthly rollups.
-- School observations were not retained: re-import school forms after migration.
--
-- This transaction deliberately stops if existing column types conflict, monthly
-- keys are duplicated, or the database is not in the expected original layout.
begin;

do $$
begin
  if to_regclass('public.combined_child_level') is null
     or to_regclass('public.combined_teacher_level') is null
     or to_regclass('public.combined_school_level') is null
     or to_regclass('public.summary_child_level') is not null
     or to_regclass('public.summary_teacher_level') is not null
     or to_regclass('public.summary_school_level') is not null then
    raise exception 'Expected the original three combined tables and no summary tables; migration not applied';
  end if;
  if to_regclass('public.dimensions') is null or to_regclass('public.indicators') is null then
    raise exception 'Load the dimensions and indicators configuration before migrating';
  end if;
end;
$$;

alter table public.combined_child_level rename to summary_child_level;
alter table public.combined_teacher_level rename to summary_teacher_level;

-- Explicit names avoid colliding with primary-key indexes retained by the
-- renamed tables.
create table public.summary_school_level (_uuid text primary key);
create table public.combined_child_level (
  id bigint generated always as identity,
  constraint combined_child_monthly_pkey primary key (id)
);
create table public.combined_teacher_level (
  id bigint generated always as identity,
  constraint combined_teacher_monthly_pkey primary key (id)
);

alter table public.summary_school_level enable row level security;
alter table public.combined_child_level enable row level security;
alter table public.combined_teacher_level enable row level security;

-- A service-role key bypasses RLS but still requires table privileges.
grant select, insert, update, delete on public.summary_school_level,
  public.combined_child_level, public.combined_teacher_level to service_role;
grant usage, select on sequence public.combined_child_level_id_seq,
  public.combined_teacher_level_id_seq to service_role;

-- Copy the union of existing data columns to all six tables. The code can
-- enrich any combined level with indicators from the other levels. Do not
-- guess how to convert incompatible pre-existing types.
do $$
declare
  col record;
  target text;
  conflict record;
begin
  select a.attname, string_agg(distinct format_type(a.atttypid, a.atttypmod), ', ') as types
    into conflict
  from pg_attribute a
  where a.attrelid in ('public.summary_child_level'::regclass,
                       'public.summary_teacher_level'::regclass,
                       'public.combined_school_level'::regclass)
    and a.attnum > 0 and not a.attisdropped and a.attname not in ('id', '_uuid')
  group by a.attname
  having count(distinct format_type(a.atttypid, a.atttypmod)) > 1
  limit 1;
  if found then
    raise exception 'Column % has inconsistent types (%); reconcile them before migrating',
      conflict.attname, conflict.types;
  end if;

  for col in
    select distinct a.attname, format_type(a.atttypid, a.atttypmod) as type_name
    from pg_attribute a
    where a.attrelid in ('public.summary_child_level'::regclass,
                         'public.summary_teacher_level'::regclass,
                         'public.combined_school_level'::regclass)
      and a.attnum > 0 and not a.attisdropped and a.attname not in ('id', '_uuid')
  loop
    foreach target in array array['summary_child_level', 'summary_teacher_level',
      'summary_school_level', 'combined_child_level', 'combined_teacher_level', 'combined_school_level']
    loop
      execute format('alter table public.%I add column if not exists %I %s',
                     target, col.attname, col.type_name);
    end loop;
  end loop;
end;
$$;

-- Include fields from the actual Supabase configuration even if no previous
-- table had them. Ordinal dimensions such as age and grade are numeric; time
-- dimensions and categorical/derived dimensions are text.
do $$
declare
  col record;
  target text;
begin
  if exists (select 1 from public.dimensions d join public.indicators i on d.id = i.id) then
    raise exception 'Dimension and indicator IDs overlap; resolve the configuration before migrating';
  end if;
  for col in
    select d.id as name,
      case when d.type = 'ordinal' and d.id not in ('date_time', 'year_month')
           then 'double precision' else 'text' end as type_name
    from public.dimensions d
    union all
    select i.id,
      case when i.type = 'categorical' and i.agg_method in ('first', 'last')
           then 'text' else 'double precision' end
    from public.indicators i
    union all
    select unnest(array['country', 'school_id', 'child_id', 'teacher_id', 'date_time', 'year_month', 'uid']), 'text'
  loop
    if col.name is null or btrim(col.name) = '' or col.name in ('id', '_uuid') then
      raise exception 'Invalid or reserved configured column name: %', col.name;
    end if;
    foreach target in array array['summary_child_level', 'summary_teacher_level',
      'summary_school_level', 'combined_child_level', 'combined_teacher_level', 'combined_school_level']
    loop
      execute format('alter table public.%I add column if not exists %I %s',
                     target, col.name, col.type_name);
    end loop;
  end loop;
end;
$$;

-- Monthly dates are strings such as 2025-01. Numeric aggregates cannot be
-- written to boolean or text columns, even if an old table used those types.
do $$
declare
  bad record;
begin
  select c.relname, a.attname, format_type(a.atttypid, a.atttypmod) as type_name
    into bad
  from pg_attribute a
  join pg_class c on c.oid = a.attrelid
  where c.oid in ('public.summary_child_level'::regclass, 'public.summary_teacher_level'::regclass,
                  'public.summary_school_level'::regclass, 'public.combined_child_level'::regclass,
                  'public.combined_teacher_level'::regclass, 'public.combined_school_level'::regclass)
    and a.attname = 'date_time' and a.attnum > 0 and not a.attisdropped
    and a.atttypid <> 'text'::regtype
  limit 1;
  if found then
    raise exception '%.% must be text for observation dates and monthly periods (currently %)',
      bad.relname, bad.attname, bad.type_name;
  end if;

  select c.relname, a.attname, format_type(a.atttypid, a.atttypmod) as type_name
    into bad
  from public.indicators i
  join pg_attribute a on a.attname = i.id and a.attnum > 0 and not a.attisdropped
  join pg_class c on c.oid = a.attrelid
  where c.oid in ('public.combined_child_level'::regclass, 'public.combined_teacher_level'::regclass,
                  'public.combined_school_level'::regclass)
    and ((i.agg_method in ('mean', 'median', 'std', 'var')
          and a.atttypid not in ('numeric'::regtype, 'real'::regtype, 'double precision'::regtype))
         or (i.agg_method = 'sum'
             and a.atttypid not in ('smallint'::regtype, 'integer'::regtype, 'bigint'::regtype,
                                    'numeric'::regtype, 'real'::regtype, 'double precision'::regtype)))
  limit 1;
  if found then
    raise exception '%.% has an incompatible aggregate type (%) for the configured method; convert it first',
      bad.relname, bad.attname, bad.type_name;
  end if;
end;
$$;

-- Unique indexes supply PostgREST's conflict targets and reject duplicate
-- existing rows rather than silently discarding them.
create unique index summary_child_uuid_upsert_key on public.summary_child_level (_uuid);
create unique index summary_teacher_uuid_upsert_key on public.summary_teacher_level (_uuid);
create unique index combined_child_monthly_key on public.combined_child_level (country, school_id, child_id, date_time);
create unique index combined_teacher_monthly_key on public.combined_teacher_level (country, school_id, teacher_id, date_time);
create unique index combined_school_monthly_key on public.combined_school_level (country, school_id, date_time);

commit;
notify pgrst, 'reload schema';
