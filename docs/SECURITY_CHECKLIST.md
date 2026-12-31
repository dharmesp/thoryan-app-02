# AmpMiner security checklist

## Before production
- [ ] Confirm the actual telemetry table name and columns (`ampminer_readings`, `device_name`, `created_at`).
- [ ] Back up production schema and data; apply migrations to staging first.
- [ ] Reconcile every device identifier into `public.devices` and assign the correct `org_id`.
- [ ] Inspect all `pg_policies` entries for `ampminer_readings`; remove any anonymous/public read policy that bypasses tenant isolation.
- [ ] Confirm only authenticated users have browser SELECT access and RLS restricts every row.
- [ ] Confirm customer-facing roles cannot INSERT, UPDATE, DELETE or change memberships/device ownership.
- [ ] Keep service-role/secret keys out of browser files, GitHub and frontend build variables.
- [ ] Use a trusted ingestion credential/service for Node-RED; test ingestion after policy changes.
- [ ] Configure Supabase Auth Site URL, exact redirect allowlist, invite templates and password reset.
- [ ] Set the Edge Function `ALLOWED_ORIGIN` to the real deployed origin.
- [ ] Enable HTTPS and use a private repository.
- [ ] Test expired session, logout, password reset and invitation acceptance.
- [ ] Test Customer A against Customer B's devices/readings through direct API calls.
- [ ] Test an org_admin cannot invite users into another organization.
- [ ] Add rate limiting/monitoring to admin workflows and review audit logs.
- [ ] Establish backup/restore and retention policies.

## Cross-tenant test matrix
Create two organizations and at least one user/device in each.

| Test | Expected result |
|---|---|
| User A selects their own device | Allowed |
| User A queries User B's device name directly | No rows |
| User A changes an organization UUID in a request | No rows / denied |
| Anonymous client reads telemetry | Denied |
| Viewer inserts telemetry | Denied |
| Viewer edits their role or org membership | Denied |
| Org admin invites into their own org | Allowed if authorized by function |
| Org admin invites into another org | Denied |
