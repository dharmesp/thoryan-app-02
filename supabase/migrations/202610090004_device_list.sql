-- Device list for the dashboard selector: every device that has readings, with its
-- newest reading time. One grouped query instead of scanning rows in the browser
-- (the Data API caps responses at 1000 rows, which hid devices).
-- security invoker: RLS on ampminer_readings decides which devices a user sees.
-- Registered devices with no readings yet come from public.devices.

create or replace function public.ampminer_device_list()
returns table (device_name text, last_seen timestamptz)
language sql stable security invoker
set search_path = ''
as $$
  select r.device_name, max(r.created_at) as last_seen
  from public.ampminer_readings r
  where r.device_name is not null
  group by r.device_name
  order by r.device_name;
$$;

revoke all on function public.ampminer_device_list() from public, anon;
grant execute on function public.ampminer_device_list() to authenticated;
