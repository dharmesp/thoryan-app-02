# Source dashboard notes

`public/dashboard.html` started from the standalone AmpMiner 30-day history dashboard
(`ampminer_dashboard_30DAY_HISTORY_improved.html`, kept locally and excluded from git).

What changed from the original:
- It requires a Supabase Auth session (`public/js/auth-guard.js`) and reuses the signed-in client,
  so every query runs with the user's token and is subject to RLS.
- The Supabase URL and publishable key no longer live in the HTML. The backend serves them from
  environment variables at `/js/config.js`; `public/js/config.js` is only a static fallback. The
  connection fields are read-only.
- The UI was rebuilt as a dark engineering console with a cursor model, data-quality flags, a
  3D/2D spectrum view with frame inspector, and a band-based harmonic view. See the README's
  "Dashboard guide".

The queried schema is unchanged: `public.ampminer_readings` with `device_name`, `created_at`,
`bin_00`…`bin_23`, `max_value`, `max_bin`, `average_value`, `rssi`, `snr`, `f_cnt`,
`frequency_mhz` and `gateway_id`.
