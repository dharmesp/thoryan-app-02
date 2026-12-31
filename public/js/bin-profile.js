/* AmpMiner bin profiles: one place that knows how the device's 24 bins map to frequencies.
 *
 * Shared by dashboard.html and settings.html. Defaults live in data/bin-profiles.json; edits
 * made on the Settings page are stored per browser (localStorage) and layered on top.
 *
 * Public API: window.BinProfiles (see the `api` object at the bottom).
 */
(function (root) {
  "use strict";

  const LS_KEY = "ampminer_bin_profiles_v1";
  const BINS = 24;          // bin_00 .. bin_23 columns in ampminer_readings
  const EPS = 1e-6;
  // Profile ID: the 4-digit number sent to the device (2 bytes, big-endian) to switch its bin layout.
  const ID_MIN = 1000, ID_MAX = 9999, CUSTOM_ID_START = 2001;
  const validId = v => v !== "" && v != null && Number.isInteger(Number(v)) && Number(v) >= ID_MIN && Number(v) <= ID_MAX;

  let defaults = null;      // parsed data/bin-profiles.json
  let ov = emptyOv();       // browser overrides
  const cache = new Map();  // key -> resolved model

  function emptyOv() { return { version: 1, defaultProfile: null, deviceProfiles: {}, profiles: {} }; }
  const clone = o => JSON.parse(JSON.stringify(o));

  // ---------- formatting ----------
  const trim = x => String(+x.toFixed(2));
  const num = x => Math.round(x).toLocaleString("en-US");
  function fmtHz(v) { return v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 1 : 2) + " kHz" : Math.round(v) + " Hz"; }
  // 40–80 Hz, 990–1,500 Hz, 1.5–2.5 kHz
  function fmtBand(lo, hi) { return hi <= 1500 ? `${num(lo)}–${num(hi)} Hz` : `${trim(lo / 1000)}–${trim(hi / 1000)} kHz`; }
  // Compact form for axis labels: 40–80, 1.5–2.5k
  function fmtBandShort(lo, hi) { return hi <= 1500 ? `${Math.round(lo)}–${Math.round(hi)}` : `${trim(lo / 1000)}–${trim(hi / 1000)}k`; }
  // {f3} -> 3 x the network fundamental. Lets the plain-language text work for 50 and 60 Hz.
  function tpl(str, f0) {
    if (str == null) return "";
    f0 = Number(f0) || 60;
    return String(str).replace(/\{f(\d+)\}/g, (_, n) => trim(Number(n) * f0));
  }

  // ---------- storage ----------
  function readOv() {
    try {
      const s = JSON.parse(localStorage.getItem(LS_KEY) || "null");
      if (s && typeof s === "object") {
        return Object.assign(emptyOv(), s, {
          deviceProfiles: (s.deviceProfiles && typeof s.deviceProfiles === "object") ? s.deviceProfiles : {},
          profiles: (s.profiles && typeof s.profiles === "object") ? s.profiles : {}
        });
      }
    } catch (e) { /* storage blocked or corrupt: fall back to the shared defaults */ }
    return emptyOv();
  }
  function writeOv() {
    cache.clear();
    try { localStorage.setItem(LS_KEY, JSON.stringify(ov)); return true; } catch (e) { return false; }
  }

  async function load() {
    const r = await fetch("data/bin-profiles.json", { cache: "no-cache" });
    if (!r.ok) throw new Error("data/bin-profiles.json: HTTP " + r.status);
    defaults = await r.json();
    ov = readOv();
    cache.clear();
    assignMissingIds();
    return api;
  }
  // Profiles saved before IDs existed: edited built-ins take the document's ID, custom ones the next free ID.
  function assignMissingIds() {
    let changed = false;
    Object.keys(ov.profiles).forEach(k => {
      const p = ov.profiles[k];
      if (!p || validId(p.profileId)) return;
      const d = defaults && defaults.profiles[k];
      p.profileId = d && validId(d.profileId) ? Number(d.profileId) : nextFreeId();
      changed = true;
    });
    if (changed) writeOv();
  }
  // Re-read browser overrides (another tab saved on the Settings page).
  function reload() { ov = readOv(); cache.clear(); }

  // ---------- profile lookup ----------
  const groups = () => (defaults && defaults.groups) || {};
  const isBuiltIn = k => !!(defaults && defaults.profiles[k]);
  const isModified = k => isBuiltIn(k) && !!ov.profiles[k];
  const raw = k => ov.profiles[k] || (defaults && defaults.profiles[k]) || null;
  function keys() {
    const all = Object.assign({}, defaults ? defaults.profiles : {}, ov.profiles);
    return Object.keys(all);
  }
  function idOf(key) { const p = raw(key); return p && validId(p.profileId) ? Number(p.profileId) : null; }
  // Another profile that already uses this ID (IDs must be unique: the device switches on them).
  function idOwner(id, exceptKey) { return validId(id) ? keys().find(k => k !== exceptKey && idOf(k) === Number(id)) || null : null; }
  function nextFreeId() {
    for (let i = CUSTOM_ID_START; i <= ID_MAX; i++) if (!idOwner(i)) return i;
    for (let i = ID_MIN; i < CUSTOM_ID_START; i++) if (!idOwner(i)) return i;
    return null;
  }
  function defaultKey() {
    if (ov.defaultProfile && raw(ov.defaultProfile)) return ov.defaultProfile;
    if (defaults && raw(defaults.defaultProfile)) return defaults.defaultProfile;
    return keys()[0];
  }
  function deviceMap() {
    return Object.assign({}, (defaults && defaults.deviceProfiles) || {}, ov.deviceProfiles);
  }
  function keyForDevice(id) {
    const m = deviceMap(), k = id != null ? m[id] : null;
    return k && raw(k) ? k : defaultKey();
  }

  // ---------- model ----------
  // Turns a profile (24 bins + fundamental) into everything the views need.
  function resolve(p, key) {
    const f0 = Number(p.fundamental) || 60, G = groups();
    const bins = (p.bins || []).map((b, i) => {
      const lo = Number(b.lo), hi = Number(b.hi);
      // Orders n with lo <= n*f0 < hi
      const first = Math.max(1, Math.ceil(lo / f0 - EPS)), last = Math.ceil(hi / f0 - EPS) - 1;
      const count = Math.max(0, last - first + 1);
      return {
        i, lo, hi, width: hi - lo, center: (lo + hi) / 2, group: b.group, focus: b.focus || "",
        oFirst: count ? first : 0, oLast: count ? last : 0, oCount: count,
        oLabel: count ? (count === 1 ? "H" + first : `H${first}–H${last}`) : "",
        label: fmtBand(lo, hi), short: fmtBandShort(lo, hi), column: "bin_" + String(i).padStart(2, "0")
      };
    });

    const order = [], by = new Map();
    bins.forEach(b => {
      if (!by.has(b.group)) { by.set(b.group, []); order.push(b.group); }
      by.get(b.group).push(b.i);
    });
    const comps = order.map(k => {
      const g = G[k] || { label: k, short: k, kind: "band", plain: k };
      const bs = by.get(k).map(i => bins[i]);
      const lo = Math.min(...bs.map(b => b.lo)), hi = Math.max(...bs.map(b => b.hi));
      const wo = bs.filter(b => b.oCount);
      const oFirst = wo.length ? Math.min(...wo.map(b => b.oFirst)) : 0;
      const oLast = wo.length ? Math.max(...wo.map(b => b.oLast)) : 0;
      const oCount = wo.reduce((a, b) => a + b.oCount, 0);
      const range = fmtBand(lo, hi);
      const orders = oCount ? (oFirst === oLast ? "H" + oFirst : `H${oFirst}–H${oLast}`) : range;
      const ordersShort = oCount ? (oFirst === oLast ? "H" + oFirst : `H${oFirst}–${oLast}`) : fmtBandShort(lo, hi);
      const fill = s => tpl(String(s)
        .replaceAll("{orders_short}", ordersShort).replaceAll("{orders}", orders)
        .replaceAll("{range_short}", fmtBandShort(lo, hi)).replaceAll("{range}", range), f0);
      let note;
      if (g.kind === "fund") note = "reference";
      else if (g.kind === "supra") note = "switching band";
      else if (g.kind === "inter") note = hi <= f0 ? "below H1" : "no harmonic order";
      else note = oCount === 1 ? "isolated" : oCount > 1 ? oCount + " orders" : "no harmonic order";
      return {
        key: k, label: fill(g.label), short: fill(g.short || k), kind: g.kind || "band", plain: fill(g.plain || g.label),
        bins: by.get(k), lo, hi, note, orders, oCount,
        focus: [...new Set(bs.map(b => b.focus).filter(Boolean))]
      };
    });
    const compOfBin = bins.map(b => comps.findIndex(c => c.key === b.group));
    return {
      key, label: p.label || key, shortLabel: p.shortLabel || trim(f0) + " Hz", f0,
      acqMax: Number(p.acquisitionMaxHz) || 20000, version: p.version || "",
      bins, comps, compOfBin,
      // Bins whose range holds the fundamental (two only if it sits exactly on an edge).
      h1Bins: bins.filter(b => b.lo <= f0 + EPS && f0 <= b.hi + EPS).map(b => b.i)
    };
  }
  function model(key) {
    const k = raw(key) ? key : defaultKey();
    if (!cache.has(k)) cache.set(k, resolve(raw(k), k));
    return cache.get(k);
  }
  const modelForDevice = id => model(keyForDevice(id));

  // ---------- validation ----------
  function validate(p) {
    const errors = [], warnings = [], G = groups();
    if (p && !validId(p.profileId)) errors.push(`Profile ID must be a 4-digit number from ${ID_MIN} to ${ID_MAX}.`);
    if (!p || !Array.isArray(p.bins) || p.bins.length !== BINS) {
      errors.push(`Exactly ${BINS} bins are required (columns bin_00 to bin_${BINS - 1}).`);
      return { errors, warnings };
    }
    const f0 = Number(p.fundamental);
    if (!(f0 > 0)) errors.push("The fundamental frequency must be greater than 0 Hz.");
    else if (f0 !== 50 && f0 !== 60) warnings.push(`Fundamental is ${f0} Hz. The briefing defines 50 Hz and 60 Hz networks only.`);
    const acq = Number(p.acquisitionMaxHz) || 20000;
    let bad = false;
    p.bins.forEach((b, i) => {
      const n = i + 1, lo = Number(b.lo), hi = Number(b.hi);
      if (!Number.isFinite(lo) || !Number.isFinite(hi) || b.lo === "" || b.hi === "") { errors.push(`Bin ${n}: enter a number in both From and To.`); bad = true; return; }
      if (lo < 0) { errors.push(`Bin ${n}: From cannot be negative.`); bad = true; }
      if (hi <= lo) { errors.push(`Bin ${n}: To (${hi} Hz) must be greater than From (${lo} Hz).`); bad = true; }
      if (!G[b.group]) errors.push(`Bin ${n}: unknown group "${b.group}".`);
    });
    if (bad) return { errors, warnings };
    for (let i = 1; i < BINS; i++) {
      const a = p.bins[i - 1], b = p.bins[i], gap = Number(b.lo) - Number(a.hi);
      if (gap < -EPS) errors.push(`Bins ${i} and ${i + 1} overlap by ${trim(-gap)} Hz.`);
      else if (gap > EPS) warnings.push(`Gap of ${trim(gap)} Hz between bins ${i} and ${i + 1}: that range is not measured.`);
    }
    if (Number(p.bins[0].lo) !== 0) warnings.push(`Bin 1 starts at ${p.bins[0].lo} Hz, so DC and the lowest frequencies are not covered.`);
    const lastHi = Number(p.bins[BINS - 1].hi);
    if (Math.abs(lastHi - acq) > EPS) warnings.push(`The last bin ends at ${num(lastHi)} Hz but acquisition is set to ${num(acq)} Hz.`);
    if (f0 > 0) {
      const m = resolve(p, "draft");
      if (!m.h1Bins.length) warnings.push(`No bin contains the fundamental (${trim(f0)} Hz): the H1 reference and "% of H1" cannot be calculated.`);
      else {
        const h1 = m.comps.find(c => c.key === "H1");
        if (!h1 || !m.h1Bins.every(i => h1.bins.includes(i))) warnings.push(`The bin holding ${trim(f0)} Hz is not in group "H1", so the H1 reference is missing from the harmonic cards.`);
      }
    }
    const seen = new Set();
    p.bins.forEach((b, i) => {
      if (i && b.group !== p.bins[i - 1].group && seen.has(b.group)) warnings.push(`Group "${b.group}" is split into separate runs of bins (see bin ${i + 1}).`);
      seen.add(b.group);
    });
    return { errors, warnings };
  }

  // ---------- editing ----------
  function saveProfile(key, profile) {
    const v = validate(profile);
    if (v.errors.length) return { ok: false, errors: v.errors };
    const owner = idOwner(profile.profileId, key);
    if (owner) return { ok: false, errors: [`Profile ID ${profile.profileId} is already used by “${raw(owner).label || owner}”.`] };
    ov.profiles[key] = clone(profile);
    return { ok: writeOv(), errors: [] };
  }
  // Built-in: drop the browser edit (back to the document defaults). Custom: delete it.
  function deleteProfile(key) {
    delete ov.profiles[key];
    if (ov.defaultProfile === key && !raw(key)) ov.defaultProfile = null;
    Object.keys(ov.deviceProfiles).forEach(d => { if (ov.deviceProfiles[d] === key && !raw(key)) delete ov.deviceProfiles[d]; });
    return writeOv();
  }
  function setDefaultKey(key) { ov.defaultProfile = key; return writeOv(); }
  function setDeviceProfile(id, key) {
    const shared = defaults && defaults.deviceProfiles && defaults.deviceProfiles[id];
    if (key) ov.deviceProfiles[id] = key;
    else if (shared) ov.deviceProfiles[id] = null;       // explicit "use the default" over a shared mapping
    else delete ov.deviceProfiles[id];
    return writeOv();
  }
  function hasOverrides() {
    return !!(ov.defaultProfile || Object.keys(ov.profiles).length || Object.keys(ov.deviceProfiles).length);
  }
  function clearAll() { ov = emptyOv(); return writeOv(); }

  // Full bin-profiles.json (defaults + this browser's edits) for sharing / committing.
  function exportJson() {
    const out = clone(defaults);
    out.defaultProfile = defaultKey();
    out.deviceProfiles = deviceMap();
    Object.keys(out.deviceProfiles).forEach(d => { if (!out.deviceProfiles[d]) delete out.deviceProfiles[d]; });
    keys().forEach(k => { out.profiles[k] = clone(raw(k)); });
    return JSON.stringify(out, null, 2) + "\n";
  }
  // Accepts a file made by exportJson (or a hand-edited bin-profiles.json).
  function importJson(text) {
    let j;
    try { j = JSON.parse(text); } catch (e) { return { ok: false, errors: ["That file is not valid JSON."] }; }
    if (!j || typeof j.profiles !== "object" || !Object.keys(j.profiles).length) return { ok: false, errors: ["No profiles found in that file."] };
    const errors = [], used = new Map();
    // Older files have no IDs: built-ins take the document's ID, the rest get free ones.
    Object.entries(j.profiles).forEach(([k, p]) => {
      if (p && !validId(p.profileId) && defaults && defaults.profiles[k]) p.profileId = defaults.profiles[k].profileId;
    });
    let nextId = CUSTOM_ID_START;
    Object.values(j.profiles).forEach(p => {
      if (!p || validId(p.profileId)) return;
      while (Object.values(j.profiles).some(q => q && Number(q.profileId) === nextId)) nextId++;
      p.profileId = nextId++;
    });
    Object.entries(j.profiles).forEach(([k, p]) => {
      if (p && validId(p.profileId)) {
        if (used.has(Number(p.profileId))) errors.push(`${k}: Profile ID ${p.profileId} is also used by ${used.get(Number(p.profileId))}.`);
        used.set(Number(p.profileId), k);
      }
      const v = validate(p);
      v.errors.forEach(e => errors.push(`${k}: ${e}`));
    });
    if (errors.length) return { ok: false, errors };
    const next = emptyOv();
    Object.entries(j.profiles).forEach(([k, p]) => { next.profiles[k] = clone(p); });
    if (j.defaultProfile && j.profiles[j.defaultProfile]) next.defaultProfile = j.defaultProfile;
    if (j.deviceProfiles && typeof j.deviceProfiles === "object") {
      Object.entries(j.deviceProfiles).forEach(([d, k]) => { if (k && j.profiles[k]) next.deviceProfiles[d] = k; });
    }
    ov = next;
    return { ok: writeOv(), errors: [] };
  }

  const api = {
    BINS, STORAGE_KEY: LS_KEY, load, reload,
    ID_MIN, ID_MAX, validId, idOf, idOwner, nextFreeId,
    groups, keys, raw, isBuiltIn, isModified, defaultKey, deviceMap, keyForDevice,
    model, modelForDevice, resolve, validate,
    saveProfile, deleteProfile, setDefaultKey, setDeviceProfile, hasOverrides, clearAll, exportJson, importJson,
    fmtHz, fmtBand, fmtBandShort, tpl,
    defaults: () => defaults
  };
  root.BinProfiles = api;
})(window);
