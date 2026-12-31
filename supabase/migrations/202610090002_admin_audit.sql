-- Optional platform admin and audit tables for the invite-user Edge Function.
-- Apply after the main tenant migration. Populate platform_admins only with trusted operator access.

create table if not exists public.platform_admins (
  user_id uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);

create table if not exists public.audit_logs (
  id bigint generated always as identity primary key,
  actor_user_id uuid references auth.users(id),
  action text not null,
  org_id uuid references public.organizations(id),
  target_user_id uuid references auth.users(id),
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

alter table public.platform_admins enable row level security;
alter table public.audit_logs enable row level security;

revoke all on public.platform_admins, public.audit_logs from anon, authenticated;
-- Admin function uses service role; no browser access should be granted.
