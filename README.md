# AmpMiner Spectral Telemetry Dashboard

A secure, multi-tenant web dashboard for AmpMiner LoRaWAN spectrum sensors. Telemetry flows
ChirpStack → Node-RED → Supabase. A small Python (FastAPI) backend serves a dark
"engineering console" dashboard with Supabase sign-in, 3D/2D spectrum views, harmonic
analysis and data-quality checks.

## Status (2026-10-09)

| Item | State |
|---|---|
| Live site | **https://thoryan-app-dev01.fly.dev/** (Fly.io release v5, healthy) |
| Source | **https://github.com/dharmesp/thoryan-app-dev01** (branch `main`) |
| Local dev | Works: `.venv\Scripts\python -m backend --reload` → http://localhost:8080 (currently stopped) |
| Supabase project | `ljpwequerqqqnovjlmhy` (us-west-2, Oregon) |
| Database migrations | **Not applied yet.** The readings table is still publicly readable. See [Supabase setup](#supabase-setup). |
| Sensors | Both devices **stopped reporting**: `ampminer-node-1` last reading 2026-10-01, `ampminer-node-2` 2026-09-29 |
| Power-quality verdict | Parked; needs answers. See [Parked](#parked-power-quality-verdict-needs-answers). |

**To do before real users sign in:** see [Next steps](#next-steps).

---

## Quick start (local)

Double-click **`run.bat`** (or run it from a terminal). It creates `.venv` and `.env` on first use,
keeps dependencies in sync with `requirements.txt`, stops any earlier copy of the server and frees the
port, then starts the backend with auto-reload. Manual equivalent:

```powershell
cd <project folder>
python -m venv .venv                                   # first time only
.venv\Scripts\python -m pip install -r requirements.txt # first time only
copy .env.example .env                                 # first time only, then fill it in
.venv\Scripts\python -m backend --reload
```

Open http://localhost:8080 and sign in with a Supabase user (Authentication → Users → Add user →
tick *Auto Confirm User*). Stop the server with **Ctrl+C**.

- Health check: http://localhost:8080/api/health
- API docs: http://localhost:8080/api/docs
- Add `http://localhost:8080/index.html` to Supabase Auth → URL Configuration → Redirect URLs.

## Architecture

```
Sensor → ChirpStack → Node-RED → Supabase (ampminer_readings)
                                      ▲
Browser ── sign-in (Supabase Auth) ───┤  Data API + RLS: users only see their org's devices
   │                                  │
   └── FastAPI backend (Fly.io) ──────┘  serves the pages, browser config, /api/invite-user
```

- The **browser** reads telemetry directly from Supabase with the signed-in user's token. Row
  Level Security (RLS) decides what each user can see.
- The **backend** is stateless. It serves `public/`, generates `/js/config.js` from environment
  variables (public values only), and runs the admin invitation API using the server-only secret key.
- **Ingestion** (Node-RED) is separate and must write with a trusted server-side key, never the
  browser key.

## Project layout

| Path | Purpose |
|---|---|
| `backend/main.py` | FastAPI app: static files, `/js/config.js`, `/api/health`, security headers, CORS |
| `backend/invite.py` | `POST /api/invite-user`: Python port of the invite Edge Function |
| `backend/settings.py`, `backend/clients.py` | Config from `.env` / environment; cached Supabase clients |
| `backend/__main__.py` | `python -m backend` entry point (uvicorn; `--reload` for dev) |
| `public/index.html` | Sign-in, password reset and invite-acceptance page (drafting-sheet design) |
| `public/dashboard.html` | The dashboard (single file: CSS, markup, JS) |
| `public/settings.html` | **Bin map settings:** edit the frequency range of each of the 24 bins, choose 50/60 Hz profiles per device, see what each range means |
| `public/js/bin-profile.js` | Shared module: loads/validates/resolves bin profiles (used by the dashboard and the settings page) |
| `public/data/bin-profiles.json` | **Shared default bin maps** (50 Hz and 60 Hz) from the JPU 24-bin briefing, plus group definitions |
| `public/js/auth-guard.js` | Redirects to sign-in when there is no session |
| `public/js/config.js` | Static fallback config (publishable key only). The backend overrides it from env. |
| `public/data/harmonic-meanings.json` | Plain-language text for harmonic tooltips (editable) |
| `public/data/readout-guide.json` | Plain-language statuses, thresholds and tooltips for the readout tiles (editable) |
| `supabase/migrations/2026100900{01..04}_*.sql` | Tenancy/RLS, admin audit, performance + realtime, device list |
| `supabase/functions/invite-user/index.ts` | Deno Edge Function version of the invite API (optional; the backend replaces it) |
| `Dockerfile`, `.dockerignore`, `fly.toml` | Fly.io deployment |
| `docs/SECURITY_CHECKLIST.md` | Pre-production and cross-tenant test checklist |
| `docs/JPU_24_Bin_Monitoring_Briefing_Oct 25.pdf` | **Blueprint for the bin map:** 50/60 Hz 24-bin layouts, 0–20 kHz rationale, measurement conditions |
| `requirements.txt` | Pinned Python dependencies |

Not in git (see `.gitignore`): `.env`, `.venv/`, and the original standalone
`ampminer_dashboard_30DAY_HISTORY_improved.html`.

## Configuration

| Variable | Local (`.env`) | Fly.io | Notes |
|---|---|---|---|
| `SUPABASE_URL` | ✅ | Secret ✅ | `https://ljpwequerqqqnovjlmhy.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | ✅ | Secret ✅ | `sb_publishable_…`; safe for browsers |
| `SUPABASE_SECRET_KEY` | optional | Secret (not set) | **Server-only.** Needed only for `/api/invite-user` (503 without it). |
| `ALLOWED_ORIGINS` | `http://localhost:8080,http://127.0.0.1:8080` | Secret ✅ `https://thoryan-app-dev01.fly.dev` | Comma-separated. The first entry is the default invite redirect origin. |
| `TELEMETRY_TABLE` | `ampminer_readings` | `fly.toml [env]` | |
| `HOST` / `PORT` | `127.0.0.1` / `8080` | `fly.toml [env]`: `0.0.0.0` / `8080` | |

On Fly.io, **Secrets are environment variables** that are stored encrypted. Non-sensitive settings
live in `fly.toml [env]`. Never set the same variable in both places.

## Dashboard guide

**Layout (Grafana-style):** a **☰** button and breadcrumb (*Dashboards › Spectral telemetry ›
<device>*) at the top left, a **left sidebar**, and the dashboard as **collapsible rows**.

- **Sidebar, Devices:** *All devices* is pinned at the top. Below it, a fixed-height list (about
  4½ rows, with its own scroll and a "+N more" hint) shows each device with a status dot (green live
  < 5 min, amber < 1 h, grey offline / no data) and its last-seen age. Search box plus filter chips
  with counts (*All · Live · < 1 h · Offline*). Sorted live → recent → offline, then by natural
  name order. The selected device is scrolled into view.
- **Sidebar, Sections:** jump links (the current section is highlighted while scrolling) and
  *expand · collapse* all.
- **Docking:** docked by default on wide screens (☰ hides it). The dock button undocks it into an
  auto-hiding overlay. Under 1200 px it is always an overlay (click outside or press Esc to close).
- **Rows:** Time window · Current reading · Spectrum & harmonics · Spectral trends · Spectrum over
  time · Radio link health · Raw data. Click a row header to collapse or expand it.
- Row state, sidebar mode and the 3D/2D choice are remembered per browser. Layout adapts to the
  **content width** (window minus sidebar), not the window.

**Top bar:** link light (green OK / red error), **LAST RX** (time since the selected device's
newest reading; amber > 5 min, red > 1 h), local and UTC clocks, auto-refresh switch, user, sign out.

**Context bar** (stays visible while scrolling): **● LIVE** (green) or **◼ HISTORICAL** (amber),
device, time window, cursor time and frame, reading count, and **data-quality flags**:
- `CLIPPING n%`: readings at the 255 ceiling; the true magnitude is unknown
- `H1 REF WEAK n%`: the 60 Hz reference bins are below 8/255, so % of H1 ratios are suppressed
- `PKT LOSS n%`: uplinks missing, from LoRaWAN frame-counter gaps
- `DATA OK` / `NO DATA`

**Time window:** devices are picked in the sidebar. The list comes from the `devices` registry plus
the `ampminer_device_list()` RPC, with a fallback that is not limited by the API's 1000-row cap
(it does one query per device, up to 200; apply migration 0004 for large fleets). The history
slider covers 30 days; the day grid shows reading counts per day; click a bar on the 24-hour
activity timeline to analyse that exact hour (the selected hour is highlighted in amber).

**Cursor model:** one cursor frame drives the readout tiles, spectrum, harmonic snapshot and frame
inspector. Move it by dragging the scrubber or clicking the 2D spectrogram. In LIVE mode it follows
the newest reading; titles say "Latest reading" or "At cursor · <time>".

**Readouts (infographic tiles):** each tile shows the number, a small visual and a plain-language
status; **hover a tile** for what it means.

| Tile | Visual | Example status |
|---|---|---|
| Peak | 0–255 bar, red ceiling mark | Maxed out / Strong / Moderate / Quiet |
| Dominant band | mini 24-band spectrum, strongest lit | 120 Hz hum, High-pitch switching… |
| Average | 0–255 bar | Busy / Moderate / Low overall |
| Crest | bar on 1–24 | Very peaky / Peaky / Even spread |
| H1 level | bar with a shaded "expected" zone | Strong mains / Mains weak / Mains barely there |
| RSSI, SNR | phone-style signal bars | Good / Fair / Weak signal; Clear / Fair / Noisy |
| Packet loss | delivery ring, "n of n arrived" | All delivered / Some lost / Many lost |
| Interval | pulse line, reading count | Every 7.6s |
| Frame | receiving gateway | Message #10737 |

Electrical tiles describe what the sensor sees (values are uncalibrated); radio tiles use common
LoRaWAN ranges (RSSI better than −100 dBm good, −100 to −115 fair; SNR above 0 dB clear, below −10 noisy).

**Spectrum at cursor:** 24-bin bar chart; clipped bins are red.

**Harmonic snapshot:** H1–H5 cards, each with a 0–255 level bar and a plain status (H1: Strong /
Present / Weak / Barely there; H2–H5: Maxed out / Elevated / Low / Near zero; plus "n% of H1" when the
reference is valid), and an **Even ÷ Odd** balance gauge (odd ◄ 1.0 ► even; *Symmetric* or *Lopsided
wave*). A one-line warning appears when the 60 Hz reference is too weak (hover for why). Below: a
component bar chart and an orders & bands table, side by side when the panel is wide enough. A status dot per row
(▲ elevated, ● clipped, ▼ unusually low, ✓ healthy). **Hover any row or card** for a plain-language
explanation.

**Spectral trends** (*what the sensor measured*): peak & average level, component levels (H1–H5,
bands, supraharmonics) and even ÷ odd balance (1.0 = balanced) over the hour.

**Spectrum over time:** **3D waterfall (default)** or **2D spectrogram** (the choice is remembered
per browser). Beside it, the **frame inspector** lists all 24 bins of the cursor frame; **hover a bin**
for its band, harmonic orders, level and meaning.

**Radio link health** (*the wireless connection, not the power quality*): RSSI and SNR, each with
good / fair / weak background bands (thresholds from `readout-guide.json`), and **message delivery**:
seconds between readings plus red bars for lost messages (frame-counter jumps).

**Raw data:** latest 100 readings.

### Harmonic model (how bins map to harmonics)

The device sends 24 bins (`bin_00` … `bin_23`). Their frequency ranges come from
**`public/data/bin-profiles.json`**, which holds the 50 Hz layout from the JPU briefing in
`docs/` and a log-spaced 60 Hz layout. (The earlier "log-spaced 30 Hz–20 kHz" assumption is gone.) The briefing numbers bins from 1;
the database columns start at `bin_00`, so briefing bin N is column `bin_(N-1)`. Each bin covers
`From ≤ f < To`. 60 Hz profile:

| Component | Columns | Range | Notes |
|---|---|---|---|
| H1 fundamental | 00 | 50–61 Hz | the H1 reference |
| Interharmonic | 01–03 | 61–114 Hz | no 60 Hz harmonic |
| H2 | 04 | 114–140 Hz | |
| Interharmonic | 05 | 140–172 Hz | no 60 Hz harmonic |
| H3 … H6 | 06–09 | 172–392 Hz | one harmonic per bin |
| H7–H8, H9 | 10, 11 | 392–482, 482–592 Hz | |
| H10–H14, H15–H27 | 12–13, 14–16 | 592–893, 893–1,656 Hz | harmonic bands |
| Lower switching | 17–20 | 1.66–3.77 kHz | |
| Switching & sidebands | 21–23 | 3.77–7 kHz | |

This log-spaced 50–7000 Hz layout replaces the briefing's 60 Hz layout. The 50 Hz profile still follows the briefing
(0–20 kHz, H1 = 30–70 Hz, …). Orders inside each bin are computed from the edges and
the fundamental, never stored. Bins that share a *group* are reported together using their highest level.

Which profile applies is a **declared** setting (default plus per-device override on the Settings page),
never inferred from the spectrum. The dashboard shows it in the context bar, axis titles and tooltips, and
flags `MIXED PROFILES` when one view contains devices on different maps. The H1 reference is the bin that holds
the fundamental (no more "stronger of two bins").

Values are uncalibrated 0–255 levels, so this is a screening and trend tool, not a THD, watts or compliance
measurement. The briefing is a **proposal for the beta**: confirm the deployed firmware really sends this layout.

### Settings page: changing the bin map

Open **⚙ BIN MAP** (top bar) or **Settings › Bin map & profiles** in the sidebar. It opens in the dashboard's main
area (the sidebar stays); `/settings.html` still works on its own. You can:
- choose the **default profile** and a **per-device profile** (50 vs 60 Hz);
- **edit any bin's From/To range, group and monitoring-emphasis text** (neighbouring edges stay joined unless you untick it);
  checks block saving on overlaps, wrong bin count, unknown groups or a fundamental outside the H1 bin, and warn about gaps;
- **create a custom profile** (copy of the current one), delete it, or reset a built-in profile to the document defaults;
- read **what each range means** (generated from your edits), plus a summary of the briefing.

Saved edits live in the **browser's local storage** (`ampminer_bin_profiles_v1`), so they are per browser. To make a change the shared
default: **Export** → replace `public/data/bin-profiles.json` with the file → commit → deploy. Org-wide storage would need a
Supabase table (not built). An open dashboard re-labels itself when settings are saved in another tab.

### Settings: where values come from

All server settings are editable from the dashboard (**Settings › Server connection** and **Settings › ChirpStack
server**) and shared by everyone:

| Group | Settings |
|---|---|
| Supabase | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY` (write-only), `TELEMETRY_TABLE` |
| Access | `ALLOWED_ORIGINS`, `SETTINGS_ADMINS` (emails allowed to change settings; empty = any signed-in user) |
| ChirpStack | `CHIRPSTACK_ADDRESS`, `CHIRPSTACK_API_KEY` (write-only), `CHIRPSTACK_APPLICATION_ID`, `CHIRPSTACK_TLS`, `CHIRPSTACK_PROFILE_FPORT` |

- **Defaults** are environment variables: `.env` locally, **Fly secrets** / `fly.toml [env]` in production.
- **Saved from a page:** locally written into `.env`; on Fly into `/data/settings.json` on the **volume**
  (`DATA_DIR=/data`, `[mounts]` in `fly.toml`), which survives deploys and overrides the defaults. Changes apply at once
  (cached settings, Supabase clients and CORS refresh; no restart).
- **Safety:** Supabase changes must pass a live test before they are saved (a wrong URL/key would stop sign-in);
  admins cannot remove their own email; secret keys are never returned to the browser. `HOST`/`PORT` stay
  environment-only.
- **Recovery** if a saved value breaks the site on Fly: `fly ssh console -a thoryan-app-dev01 -C "rm /data/settings.json"`,
  then restart the machine; the Fly secrets apply again.
- A volume belongs to one machine, so the app runs **one machine** (`fly scale count 1`).

### Settings › ChirpStack server, and bin-profile uploads (downlinks)

**The only downlink the dashboard can send is a bin-profile ID** (2 bytes). There is no free-form message endpoint.

**Settings › ChirpStack server:** address (`host:port`; `https://` turns TLS on), API key, application ID and the
**profile FPort** (default 11). Saved **on the server** as `CHIRPSTACK_*` in `.env`; the API key is write-only (the page
shows `…abcd` only). **Test connection** lists the application's devices and which ones match a dashboard device. On
Fly.io (files reset on deploy) the page is read-only: set the same names as Fly secrets.

**Downlink** row on the dashboard: pick a device (follows the sidebar selection). The backend
(`backend/chirpstack.py`, gRPC `DeviceService.Enqueue`) looks the DevEUI up by the device's **ChirpStack name**, so names
must match `device_name` in the readings table. The panel shows the ChirpStack queue (auto-refreshes while items wait;
**Clear queue** flushes it) and the uploads made from the dashboard (`logs/downlinks.jsonl`, not in git), with status
queued → sent (or cancelled when the queue was cleared).

**Profile IDs.** Every bin profile has a **4-digit Profile ID** (1000–9999, unique): built-ins `60hz` = **1060**, `50hz` =
**1050** (`profileId` in `bin-profiles.json`); new custom profiles get the next free ID from 2001 (editable in the bin map
editor). Settings › Bin map & profiles starts with a **Profiles & IDs** table: ID, name, network, range, type, devices
using it, and the bytes sent.

**Device bin profile** (card on the right of the Downlink panel, shown when a device is selected): choose the
device's profile (the same per-device mapping as the Bin map settings, stored in this browser; the dashboard
re-labels at once), then **Upload profile to device**. The **Profile ID is sent as 2 bytes, big-endian** on the
**profile FPort** (`CHIRPSTACK_PROFILE_FPORT`, default 11), queued in ChirpStack and delivered in the device's next
downlink window. Examples: 1060 → `04 24`, 1050 → `04 1A`, 2001 → `07 D1`. 2 bytes fit every US915 data rate.

Firmware side (sketch):

```c
// LoRaWAN downlink handler
if (fport == PROFILE_FPORT && len == 2) {
  uint16_t profile_id = (payload[0] << 8) | payload[1];
  switch (profile_id) {
    case 1060: use_bin_layout_60hz(); break;
    case 1050: use_bin_layout_50hz(); break;
    default:   /* unknown ID: keep the current layout */ break;
  }
}
```

**Expected on the air** (in the card): the plaintext the device receives (e.g. `04 1A` for 1050 on FPort 11) and the
encrypted `frm_payload` ChirpStack's frame log should show for the device's **next** downlink counter (LoRaWAN encrypts
the payload with the device's AppSKey, so the log never shows `04 1A`). **Check frame**: paste `f_cnt` and
`frm_payload` from the frame log; the backend decrypts it and says whether it matches the last upload. Session keys
are read from ChirpStack on the server and never sent to the browser.

The card shows the last upload and a state: NOT UPLOADED, QUEUED, AWAITING ACK, ON DEVICE (transmitted by
ChirpStack), or OUT OF DATE (the assigned profile's ID differs from the last upload). Tick *Confirmed* in the message
form for an acknowledged upload.

**Access:** any signed-in user can send for now. Once migrations 0001/0002 are applied, limit this to
`org_admin` / `technician` and consider per-org ChirpStack servers in a Supabase table.

### Editing the plain-language text

`public/data/readout-guide.json`: readout tiles. Per tile: `what`, `scale`, and `levels`
(checked top to bottom; the first `min` ≤ value wins), each with `label` (`{v}` = value), `tone`
(ok/warn/bad) and hover `text`. RSSI/SNR also have `bars` thresholds. Text can use `{f3}` (= 3 × the network
fundamental) so it reads correctly for 50 and 60 Hz. The dominant band's plain name is the group's `plain` field in
`bin-profiles.json`.

`public/data/harmonic-meanings.json`: per component, `meaning`, `when_high`, optional `when_low`
and `high_is_normal`. `levels.elevated` (default 32) is the threshold for the "when high" line.
Component keys are the group keys from `bin-profiles.json` (`sub`, `H1`…`H9`, `hb1`…`hb3`, `sw1`…`sw4`).
`kinds` is the fallback; `indicators.even_odd` holds the Even ÷ Odd tooltip and `labels`;
`indicators.ref_warning_short` is the one-line warning; `card_levels` sets the H1–H5 card status
words (`fund` for H1, `default` for the rest). No code change needed.

## Backend API

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | `{"ok", "supabase_configured", "invite_enabled"}` |
| `GET /js/config.js` | Browser config from env (URL, publishable key, table). Never contains the secret key. |
| `POST /api/invite-user` | Body `{email, org_id, role, redirect_to?}` with `Authorization: Bearer <user access token>`. Caller must be a `platform_admins` row or an `org_admin` of that org. Existing accounts are added to the org instead of re-invited. Redirects must match an `ALLOWED_ORIGINS` origin exactly. |
| `GET/PUT /api/chirpstack/settings` | ChirpStack settings (no key returned; blank key on PUT keeps the saved one). Signed-in user. |
| `POST /api/chirpstack/test` | Body `{settings?}`: connect, return application name and devices. |
| `GET /api/chirpstack/devices` | Devices in the configured application. |
| `POST /api/chirpstack/profile` | Body `{device, profile_code, profile?, profile_name?, confirmed?}`: enqueue the 2-byte Profile ID on the profile FPort. The only downlink. |
| `GET /api/chirpstack/expected?device=&profile_code=` | Plaintext + encrypted `frm_payload` expected for the device's next downlink. |
| `POST /api/chirpstack/verify` | Body `{device, f_cnt, frm_payload}`: decrypt a frame-log payload, compare with the last upload. |
| `GET/DELETE /api/chirpstack/queue?device=` | Device queue + dashboard send history / flush the queue. |
| `GET/PUT /api/settings/server` | Server settings (Supabase, origins, admins). PUT needs a settings admin; secrets write-only. |
| `POST /api/settings/server/test` | Live check of Supabase URL / keys / table before saving. |
| `GET /api/docs` | Interactive API docs |

## Supabase setup

### 1. Users and Auth URLs
- **Users:** Authentication → Users → Add user → Create new user (tick *Auto Confirm User*).
  Direct link: https://supabase.com/dashboard/project/ljpwequerqqqnovjlmhy/auth/users
- **URL configuration:** add both redirect URLs, and set the Site URL to the production one:
  - `http://localhost:8080/index.html`
  - `https://thoryan-app-dev01.fly.dev/index.html`
- Keep public sign-up disabled if all accounts are created by an admin.

### 2. Migrations (not applied yet)

Apply in order, in the SQL Editor (staging first if possible):

| File | What it does |
|---|---|
| `…0001_ampminer_multitenant.sql` | `organizations`, `org_members`, `devices`; RLS so users only see their org's devices and readings; blocks browser writes |
| `…0002_admin_audit.sql` | `platform_admins`, `audit_logs` (used by the invite API) |
| `…0003_readings_performance.sql` | Indexes, `ampminer_reading_counts()` RPC (one query for the day/hour counts), adds the table to Realtime |
| `…0004_device_list.sql` | `ampminer_device_list()` RPC (devices + last seen in one query) |

**Before applying 0001, check these:**
1. **Ingestion will break** if Node-RED inserts with the publishable/anon key. Switch Node-RED to
   the **secret key** first.
2. Remove any existing policy that lets everyone read `ampminer_readings` (permissive policies
   are OR-combined). Today the table **is** publicly readable.
3. `ampminer_readings` must exist. `devices.external_device_id` must equal `device_name`.

The dashboard works without 0003/0004 (it falls back to slower queries).

### 3. Bootstrap data (after 0001/0002)

```sql
insert into public.organizations (name, slug) values ('Thoryan', 'thoryan') returning id;

insert into public.devices (org_id, external_device_id, name) values
  ('<org-uuid>', 'ampminer-node-1', 'AmpMiner node 1'),
  ('<org-uuid>', 'ampminer-node-2', 'AmpMiner node 2');

-- After the user exists (Auth → Users → copy the UUID):
insert into public.org_members (org_id, user_id, role) values ('<org-uuid>', '<user-uuid>', 'org_admin');
insert into public.platform_admins (user_id) values ('<user-uuid>');
```

Without an `org_members` row, a signed-in user sees **no data** once RLS is on.

## Deployment (Fly.io)

**Current setup:** app `thoryan-app-dev01`, region **`lax`** (Los Angeles), 2 × shared-cpu-1x
256 MB machines, **scale to zero** (`auto_stop_machines = 'stop'`, `min_machines_running = 0`).
No volume: the app is stateless. The first request after idle takes a few seconds while a machine boots.
Public IPs: shared IPv4 `66.241.124.74` (free) + IPv6 (free). Secrets set: `SUPABASE_URL`,
`SUPABASE_PUBLISHABLE_KEY`, `ALLOWED_ORIGINS`. Measured cold start: about 6 s for the first request
after idle, then about 0.1 s per page.

### Release history

| Release | Commit | What changed |
|---|---|---|
| v1 | `7be6369` (+ Fly's `fly.toml` commit `9e85795`) | First launch from the Fly dashboard; public IPs allocated by hand afterwards |
| v2 | `ce70b7e` | Frame inspector: hover a bin to see what its level means |
| v3 | `ff6f42d` | Readout tiles as infographics; fix for duplicated readings from overlapping loads; README rewrite |
| v4 | `00c88d8` | Harmonic H1–H5 cards as infographics, Even ÷ Odd balance gauge, one-line reference warning |
| v5 | `df8796f` | Grafana-style shell: sidebar with scalable device list, collapsible rows; Spectral trends / Radio link health split |

### Deploying a change
1. Commit and push to `main` on GitHub.
2. Deploy, either way:
   - Fly dashboard → app → **Deploy**, or
   - CLI: `& "$env:USERPROFILE\.fly\bin\flyctl.exe" deploy --remote-only -a thoryan-app-dev01`
     (Fly builds the image remotely; Docker isn't needed locally)
3. Check: `https://thoryan-app-dev01.fly.dev/api/health` → `"supabase_configured": true`.

Pushing to GitHub does **not** redeploy automatically with the current setup.

### Useful CLI commands
`flyctl.exe` is installed at `%USERPROFILE%\.fly\bin\` and signed in as dharmesp83@gmail.com.

```powershell
$fly = "$env:USERPROFILE\.fly\bin\flyctl.exe"
& $fly status   -a thoryan-app-dev01
& $fly logs     -a thoryan-app-dev01 --no-tail
& $fly releases -a thoryan-app-dev01
& $fly secrets list -a thoryan-app-dev01
& $fly scale count 1 -a thoryan-app-dev01   # optional: one machine instead of two
```

### Files
`Dockerfile` (Python 3.13 slim, non-root, `python -m backend`, port 8080), `.dockerignore`
(keeps `.env`, `.venv`, `supabase/`, docs out of the image), `fly.toml`. **Fly's dashboard may
commit its own edits to `fly.toml` on GitHub** (it did at launch), so pull before pushing if a
push is rejected.

## Git and GitHub

- Remote: `https://dharmesp@github.com/dharmesp/thoryan-app-dev01.git`. The username is pinned so
  Git Credential Manager uses the **dharmesp** login.
- This PC also has a saved GitHub login for **dpatel444** (left untouched). Without the pinned
  username, pushes use that account and fail with "Repository not found".
- Repo-local identity: `dharmesp <dharmesp83@gmail.com>`.

## Data findings (as of 2026-10-09)

- **73,109 readings, 2 devices.**
  - `ampminer-node-1`: data Sep 30–Oct 1, last reading 2026-10-01 22:40 UTC.
  - `ampminer-node-2`: data Sep 25–29, last reading 2026-09-29 19:45 UTC.
  - **Neither is reporting now.** Check the sensors and Node-RED.
- **node-1:** every reading hits **255 (clipped)** in bin 05 (~107–142 Hz, H2/120 Hz), with bin 04
  (81–107 Hz, interharmonic) around 150. Almost nothing near 60 Hz. Even ÷ odd ≈ 38.
- **node-2:** energy only in the 17–20 kHz band (supraharmonic); no measurable 60 Hz.
- Packet loss 0% in the windows checked (~7.6 s between readings, two gateways).
- **Interpretation is blocked by the device spec:** with a near-zero 60 Hz fundamental and constant
  clipping, the assumed bin mapping and/or the sensor gain are likely wrong for this hardware.
- **Update (2026-11-09):** the findings above were written under the *old* log-spaced assumption (the "H2" and
  "interharmonic" labels, Even ÷ odd ≈ 38 and "17–20 kHz" belong to it). The JPU briefing's 60 Hz layout reads the same
  columns differently: `bin_05` = 270–330 Hz (**H5, 300 Hz**), `bin_04` = 210–270 Hz (H4), the 17–20 kHz energy of
  node-2 falls in `bin_22`/`bin_23` (16–20 kHz **upper switching band**), and `bin_01` (40–80 Hz) is the H1 reference.
  A strong H5 fits a drive or 3-phase rectifier, and node-2's upper-band energy fits switching electronics, which is more
  plausible than the old reading. This **depends on the deployed firmware really using the briefing's layout**; the numbers
  were not recomputed here. The clipping on node-1 still points to sensor gain.

## Security notes

- Only the **publishable** key ever reaches the browser. The secret key is server-only (`.env` /
  Fly Secrets) and is excluded from git and the Docker image.
- The invite API verifies the caller's token, checks platform-admin / org-admin rights for the
  target org, compares redirect origins exactly (a prefix check would accept `…com.evil.com`), and
  writes an audit log.
- The backend sends `X-Content-Type-Options`, `X-Frame-Options: DENY` and `Referrer-Policy` headers,
  and restricts CORS to `ALLOWED_ORIGINS`.
- **Open risk:** until migration 0001 is applied, anyone with the publishable key can read all
  telemetry. Run `docs/SECURITY_CHECKLIST.md` before onboarding customers.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `*.fly.dev` doesn't resolve after a dashboard launch | The app had no public IPs. `fly ips list`; if empty: `fly ips allocate-v4 --shared` and `fly ips allocate-v6`. Then `ipconfig /flushdns`. |
| Fly logs show "health check failed" right after start | Normal for ~3 s while Python starts; it turns to passing. |
| Push rejected "fetch first" | Fly committed to `fly.toml`. `git pull --rebase origin main`, then push. |
| Push "Repository not found" | Wrong GitHub account; keep `dharmesp@` in the remote URL. |
| Signed in but dashboard empty | No data in the selected hour (both sensors stopped), or after RLS: user has no `org_members` row. |
| "Setup required: edit config.js" | Backend not running or `.env` missing. |
| Device missing from the list | Fixed: the list no longer reads raw rows (the 1000-row cap hid `ampminer-node-2`). |
| 3D view blank | Fixed: the renderer created while hidden now resizes correctly when shown. |

## Next steps

1. **Supabase Auth:** add `https://thoryan-app-dev01.fly.dev/index.html` to Redirect URLs and set it as the Site URL.
2. **Sensors:** find out why both devices stopped (node-2 Sep 29, node-1 Oct 1).
3. **Node-RED → secret key**, then apply migrations 0001–0004 and bootstrap the org, devices and users.
4. **Device spec:** the bin mapping now follows the JPU briefing (see Harmonic model); still to confirm with the firmware
   owner that the deployed devices send that layout, plus scaling and gain (fixes clipping).
5. Answer the **parked verdict questions** below.
6. Optional: `fly scale count 1`; a custom domain (add it to `ALLOWED_ORIGINS` and the Supabase URLs).
7. Backlog ("Pass B"): shared cursor line on the trend charts, CSV export, a collapsible navigation strip.
8. Backlog: an admin page to call `/api/invite-user` (the API exists; there's no UI yet).

## Parked: power-quality verdict (needs answers)

**Status:** on hold (parked 2026-10-09). Nothing below is built yet.

**Idea:** a short verdict at the top of the harmonic panel, three lines at most:

1. Status and headline, e.g. `⚠ WATCH: strong 120 Hz (H2) content, waveform likely asymmetric`
2. Evidence: the two or three numbers behind it
3. Confidence and next step

Statuses: **NORMAL · WATCH · ACTION · INCONCLUSIVE**. Rule: never show green when the data cannot be trusted.

**How it would be decided, in order:**

1. **Data trust:** clipping, missing 60 Hz reference, too few readings or high packet loss, unconfirmed bin mapping → INCONCLUSIVE, with the reason.
2. **Signature rules:**
   - even ÷ odd > 1 → asymmetry
   - H3/H9 → single-phase electronics
   - H5/H7 → drives or rectifiers
   - supraharmonic → switching electronics or noise
   - interharmonic → a source not locked to the grid
3. **Change vs this device's own normal** (a baseline over about 7 days). This works even with uncalibrated 0–255 data.
4. **Persistence:** percentiles over the window, not single frames.

Rules and wording would live in a JSON file, like `public/data/harmonic-meanings.json`.

**What each verdict level needs:**

| Level | Can say | Needs |
|---|---|---|
| Screening (buildable now) | Data trust, signature, change vs baseline | Nothing new |
| Relative PQ | % of H1, THD-like index, real thresholds | Confirmed bin mapping and amplitude scaling; sensor gain adjusted so it stops clipping |
| Compliance (IEEE 519 / EN 50160) | Pass/fail | Calibrated A or V; synchronous FFT to H50; current vs voltage measurement; site max demand current and short-circuit ratio; 10-min aggregation with weekly 95th percentiles |

**Current data would read as INCONCLUSIVE:**

- **ampminer-node-1 (data Sep 30–Oct 1):** sensor clipped 100%; no measurable 60 Hz; energy at 120 Hz (H2) and 81–107 Hz.
- **ampminer-node-2 (data Sep 25–29):** no measurable 60 Hz; energy only at 17–20 kHz. The two devices show different signatures.

### Open questions (answer here)

1. **Who reads the verdict?** An operator ("OK / check this") or an engineer (evidence-level detail)?
   - Answer:
2. **What does the AmpMiner measure?** Current through a CT, voltage, or vibration/acoustic?
   - Answer:
3. **Device spec:** bin edges or the bin→frequency mapping, sample rate and FFT size, amplitude scaling (linear or dB), and gain. Is the 0–255 ceiling being hit by design? Who owns the firmware?
   - Answer:
4. **Site context per device:** what is connected (motors, VFDs, solar inverter, LED lighting, EV chargers), the CT rating, and nominal load current?
   - Answer:
5. **Ingestion check:** both devices have stopped (node-2 on 2026-09-29, node-1 on 2026-10-01). Are Node-RED and the sensors still running?
   - Answer:

## Changelog

### 2026-11-12
- **Settings open in place:** Bin map & profiles, Supabase connection and ChirpStack server are views in the main area;
  the sidebar and top bar stay. Back/forward work (`#binmap`, `#supabase`, `#chirpstack`).
- **Supabase connection settings** (per browser) and **ChirpStack server settings** (server-side, key write-only).
- **Send message** row: LoRaWAN downlinks via ChirpStack, queue view, clear queue, send history.
- **Device list fix:** without migrations 0003/0004 the device scan hit the statement timeout and the sidebar stayed on
  "Loading devices…"; it now keeps the devices found so far.
- `X-Frame-Options` is `SAMEORIGIN` (the dashboard embeds `settings.html`); `run.bat` added; auto-reload watches `backend/` only.

### 2026-11-09
- **Bin map from the JPU briefing:** the dashboard no longer assumes log-spaced 30 Hz–20 kHz bins. Frequency ranges, groups and the
  briefing's monitoring-emphasis text live in `public/data/bin-profiles.json` (50 Hz and 60 Hz profiles, 0–20 kHz).
- **New `settings.html`:** edit each bin's range/group/emphasis with live validation and a picture of the bands, 50/60 Hz default and
  per-device profile, custom profiles, export/import, and a "what each range means" reference.
- **Dashboard:** harmonic model, H1 reference (one bin now), cards, table, trends (H1/H2/H3/H5, harmonic bands, four switching
  groups), spectrum chart, 2D spectrogram rows, 3D axis labels, inspector and tooltips are all driven by the active profile.
  Context bar shows the profile; `MIXED PROFILES` flag; plain-language text templated with `{f3}` for 50 vs 60 Hz.
- `auth-guard.js` / `index.html`: sign-in returns to `settings.html` when that is where you came from (whitelisted).
- 3D axis labels are now disposed on rebuild (they leaked canvas textures on every refresh).

### 2026-10-09
- **Backend:** FastAPI app (serves `public/`, config from env, health, security headers), Python
  invite API with fixes (exact-origin redirect check, removed a dead check, existing users added to
  the org instead of failing).
- **Fixes:** read-only connection fields; a single count query for the day/hour activity
  (`ampminer_reading_counts`); debounced live reloads; device list not capped at 1000 rows;
  timeline click highlights the bar immediately, keeps the selected day, and maps clicks exactly;
  removed a duplicate function; 3D canvas sizing when shown after being hidden.
- **Design:** dark engineering console theme (Inter + JetBrains Mono), sticky top bar with link
  light, last-RX timer and clocks; login page as a drafting sheet with grid, frame, zones and title block.
- **Analysis:** cursor model with a LIVE/HISTORICAL context bar; data-quality flags; 10 readouts;
  3D waterfall (default) / 2D spectrogram toggle with frame inspector; band-based harmonic model
  with Even ÷ Odd; hover explanations from `harmonic-meanings.json` on cards, table rows and
  inspector bins.
- **Supabase:** migrations 0003 (performance, counts RPC, Realtime) and 0004 (device list RPC).
- **Deploy:** Dockerfile, `.dockerignore`, `fly.toml`; pushed to GitHub; launched on Fly.io
  (public IPs allocated manually); releases v1–v5 (see Release history).
- **Grafana-style layout:** dockable / auto-hiding sidebar with devices (status dots, filters, search,
  fixed-height scroll for large fleets) and section links; collapsible, remembered rows; layout by
  content width. "Trend analysis" split into **Spectral trends** (sensor measurements) and **Radio
  link health** (RSSI/SNR with good/fair/weak bands plus a message-delivery chart).
- **Readout infographics:** tiles now show a visual and a plain status with hover explanations
  (`readout-guide.json`). Fixed overlapping data loads appending duplicate readings (it showed as a
  0.0s interval and doubled reading counts after quick clicks).
- **Harmonic cards as infographics:** level bars and status words on H1–H5, an Even ÷ Odd balance
  gauge, and a one-line reference warning with the full explanation on hover.
