-- Install after the six summary/combined tables exist.
-- Replacing all three tables in one transaction avoids partially refreshed dashboards.
create or replace function public.replace_combined_country(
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
        where a.attrelid = format('public.%I', item.table_name)::regclass
          and a.attnum > 0 and not a.attisdropped and a.attname = key_name
          and a.attname <> 'id' and a.attgenerated = '' and a.attidentity = ''
      )
    ) then
      raise exception '% contains columns not present in the destination table', item.table_name;
    end if;

    select string_agg(quote_ident(a.attname), ', ' order by a.attnum)
    into columns_sql
    from pg_attribute a
    where a.attrelid = format('public.%I', item.table_name)::regclass
      and a.attnum > 0 and not a.attisdropped
      and a.attname <> 'id' and a.attgenerated = '' and a.attidentity = '';

    execute format('delete from public.%I where lower(btrim(country)) = $1', item.table_name)
      using p_country;
    execute format(
      'insert into public.%1$I (%2$s) select %2$s from jsonb_populate_recordset(null::public.%1$I, $1)',
      item.table_name, columns_sql
    ) using item.rows_json;
  end loop;
end;
$$;

notify pgrst, 'reload schema';
