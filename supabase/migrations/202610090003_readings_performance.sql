-- Dashboard performance and live updates for public.ampminer_readings.
-- Apply after 202610090001_ampminer_multitenant.sql.

-- The dashboard filters by device and time window on every request.
create index if not exists ampminer_readings_device_created_idx
  on public.ampminer_readings (device_name, created_at);
create index if not exists ampminer_readings_created_idx
  on public.ampminer_readings (created_at);

-- One grouped query replaces the dashboard's 24 hourly / 30 daily count requests.
-- security invoker: the caller's RLS policies still decide which rows are counted.
create or replace function public.ampminer_reading_counts(
  p_start timestamptz,
  p_end timestamptz,
  p_bucket interval,
  p_device text default null
)
returns table (bucket_start timestamptz, reading_count bigint)
language sql stable security invoker
set search_path = ''
as $$
  select date_bin(p_bucket, r.created_at, p_start) as bucket_start,
         count(*)::bigint as reading_count
  from public.ampminer_readings r
  where r.created_at >= p_start
    and r.created_at < p_end
    and p_end - p_start <= interval '32 days'
    and p_bucket >= interval '1 minute'
    and (p_device is null or r.device_name = p_device)
  group by 1
  order by 1;
$$;

revoke all on function public.ampminer_reading_counts(timestamptz, timestamptz, interval, text) from public, anon;
grant execute on function public.ampminer_reading_counts(timestamptz, timestamptz, interval, text) to authenticated;

-- Realtime INSERT events for the live view. Realtime applies the table's RLS per subscriber.
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime')
     and not exists (
       select 1 from pg_publication_tables
       where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'ampminer_readings'
     ) then
    alter publication supabase_realtime add table public.ampminer_readings;
  end if;
end $$;
