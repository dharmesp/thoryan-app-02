-- Record which bin profile the device used for each reading.
--
-- The device firmware switches its 24-bin layout when it receives a Profile ID downlink
-- (4-digit ID, 2 bytes big-endian on the profile FPort). From that point on the same bin_00..bin_23
-- numbers mean different frequency ranges, so every uplink must also carry the Profile ID it was
-- measured with, and Node-RED must store it here. NULL = not reported (older firmware / older rows).
--
-- Safe to run on the live table: adding a nullable column is instant; the check is added NOT VALID
-- (no scan of existing rows) and the index is built normally (seconds on ~1M rows).

alter table public.ampminer_readings
  add column if not exists profile_id smallint;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'ampminer_readings_profile_id_chk') then
    alter table public.ampminer_readings
      add constraint ampminer_readings_profile_id_chk
      check (profile_id is null or profile_id between 1000 and 9999) not valid;
  end if;
end $$;

comment on column public.ampminer_readings.profile_id is
  'Bin-profile ID (1000-9999) the device used for this reading, reported in the uplink. NULL = not reported.';

create index if not exists ampminer_readings_device_profile_idx
  on public.ampminer_readings (device_name, profile_id);
