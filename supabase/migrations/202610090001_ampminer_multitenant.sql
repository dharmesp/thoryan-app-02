-- AmpMiner multi-tenant access layer.
-- Review and test against a staging copy before production.
-- Assumptions about the existing telemetry table:
--   public.ampminer_readings(device_name text, created_at timestamptz, ...)
-- If your schema differs, adjust the final policy to use the actual device key/time column.
-- IMPORTANT: PostgreSQL permissive policies are OR-combined. Review existing policies on
-- ampminer_readings and remove any anonymous/public SELECT policy that would bypass tenancy.
-- Keep ingestion writes on a trusted server-side credential; never put service_role in browser JS.

create extension if not exists pgcrypto;

create table if not exists public.organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  slug text unique,
  created_at timestamptz not null default now()
);

create table if not exists public.org_members (
  org_id uuid not null references public.organizations(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'viewer'
    check (role in ('org_admin','technician','viewer')),
  created_at timestamptz not null default now(),
  primary key (org_id, user_id)
);

create table if not exists public.devices (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references public.organizations(id) on delete restrict,
  external_device_id text not null unique,
  name text not null,
  created_at timestamptz not null default now()
);

create index if not exists devices_org_id_idx on public.devices(org_id);
create index if not exists org_members_user_id_idx on public.org_members(user_id);

create or replace function public.is_org_member(target_org uuid)
returns boolean
language sql stable security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.org_members m
    where m.org_id = target_org and m.user_id = (select auth.uid())
  );
$$;

create or replace function public.has_org_role(target_org uuid, allowed_roles text[])
returns boolean
language sql stable security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.org_members m
    where m.org_id = target_org
      and m.user_id = (select auth.uid())
      and m.role = any(allowed_roles)
  );
$$;

revoke all on function public.is_org_member(uuid) from public, anon;
revoke all on function public.has_org_role(uuid, text[]) from public, anon;
grant execute on function public.is_org_member(uuid) to authenticated;
grant execute on function public.has_org_role(uuid, text[]) to authenticated;

alter table public.organizations enable row level security;
alter table public.org_members enable row level security;
alter table public.devices enable row level security;

drop policy if exists "org_member_read_organization" on public.organizations;
create policy "org_member_read_organization"
on public.organizations for select to authenticated
using (public.is_org_member(id));

drop policy if exists "member_read_own_membership" on public.org_members;
create policy "member_read_own_membership"
on public.org_members for select to authenticated
using (
  user_id = (select auth.uid())
  or public.has_org_role(org_id, array['org_admin']::text[])
);

drop policy if exists "org_member_read_devices" on public.devices;
create policy "org_member_read_devices"
on public.devices for select to authenticated
using (public.is_org_member(org_id));

-- Keep these tables read-only to browser clients. Admin writes go through trusted functions.
revoke insert, update, delete on public.organizations, public.org_members, public.devices
from anon, authenticated;
grant select on public.organizations, public.org_members, public.devices to authenticated;

-- Existing telemetry tenant policy. The external_device_id value must match device_name.
-- First reconcile all existing device_name values into public.devices and assign each to one org.
alter table public.ampminer_readings enable row level security;

drop policy if exists "org_member_read_ampminer_readings" on public.ampminer_readings;
create policy "org_member_read_ampminer_readings"
on public.ampminer_readings for select to authenticated
using (
  exists (
    select 1
    from public.devices d
    where d.external_device_id = public.ampminer_readings.device_name
      and public.is_org_member(d.org_id)
  )
);

-- Browser customers must never read without a signed-in identity or write telemetry directly.
-- This assumes ingestion uses a trusted server-side service credential or a separate restricted API.
revoke all on public.ampminer_readings from anon;
revoke insert, update, delete on public.ampminer_readings from authenticated;
grant select on public.ampminer_readings to authenticated;

-- IMPORTANT:
-- 1. Inspect pg_policies for ampminer_readings after this migration.
-- 2. Remove any legacy anon/public SELECT policies, because permissive policies OR together.
-- 3. Use service_role only in trusted ingestion services; never in browser code.
-- 4. Verify the device_name type/format and created_at column before applying this migration.
