// Shared building blocks: API, formatting, router, small components.
export { html, render, useState, useEffect, useMemo, useRef, useCallback } from "../vendor/htm-preact-standalone.module.js";
import { html, useState, useEffect, useRef, useMemo } from "../vendor/htm-preact-standalone.module.js";

// ---- API --------------------------------------------------------------------------------------
// Every call to the local server carries X-FMC: the server refuses API requests without it (cross-site protection).
const _fetch = window.fetch.bind(window);
window.fetch = (url, opts = {}) => (String(url).startsWith("/api/")
  ? _fetch(url, { ...opts, headers: { ...(opts.headers || {}), "X-FMC": "1" } }) : _fetch(url, opts));
export async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opts);
  const data = await r.json();
  if (!r.ok || data.error) throw new Error(data.error || r.statusText);
  return data;
}
export const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null && v !== false)).toString();

// Load once per dependency change; returns {data, error, loading, reload}.
export function useApi(path, deps = []) {
  const [st, setSt] = useState({ data: null, error: null, loading: true });
  const seq = useRef(0);
  const load = () => {
    const n = ++seq.current;
    setSt((s) => ({ ...s, loading: true }));
    api(path).then((data) => n === seq.current && setSt({ data, error: null, loading: false }),
                   (error) => n === seq.current && setSt({ data: null, error, loading: false }));
  };
  useEffect(load, [path, ...deps]);
  return { ...st, reload: load };
}

// ---- global app state (status) -------------------------------------------------------------------
const subs = new Set();
export const app = { status: null };
export function setStatus(s) { app.status = s; subs.forEach((f) => f(s)); }
export function useStatus() {
  const [s, set] = useState(app.status);
  useEffect(() => { subs.add(set); return () => subs.delete(set); }, []);
  return s;
}
export async function refreshStatus() { setStatus(await api("status")); }
// Team labels and managed names from the settings (config team_labels / names, settings.py defaults).
export const teamLabel = (s, key) => (s && s.config && s.config.team_labels && s.config.team_labels[key]) || { first: "First team", b: "B team", u18: "U18" }[key] || key;
export const managedName = (s, key) => (s && s.config && s.config.names && s.config.names[key]) || key;

// ---- router (hash) ------------------------------------------------------------------------------
export function useRoute() {
  const parse = () => {
    const [path, query = ""] = (location.hash.slice(1) || "/").split("?");
    return { path, parts: path.split("/").filter(Boolean), query: Object.fromEntries(new URLSearchParams(query)) };
  };
  const [r, setR] = useState(parse());
  useEffect(() => { const f = () => setR(parse()); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return r;
}
export const go = (path) => { location.hash = path; };

// ---- formatting ---------------------------------------------------------------------------------
export const f1 = (v) => (v == null ? "–" : (+v).toFixed(1));
export const f2 = (v) => (v == null ? "–" : (+v).toFixed(2));
export const sgn = (v) => (v == null ? "–" : (v > 0 ? "+" : "") + (+v).toFixed(2));
export const cls = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "");
export function money(gbp, perWeek = false) {
  if (gbp == null) return "–";
  const c = (app.status && app.status.config.currency) || { symbol: "£", rate: 1 };
  const v = gbp * c.rate, a = Math.abs(v);
  const s = a >= 1e6 ? (v / 1e6).toFixed(a >= 1e8 ? 0 : 1) + "M" : a >= 1e3 ? Math.round(v / 1e3) + "k" : Math.round(v);
  return c.symbol + s + (perWeek ? "/w" : "");
}
export const date = (iso) => (iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "–");
export const label = (k) => k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

// attribute 1..20 -> FM-like colour class
export const acls = (v) => (v == null ? "" : v >= 16 ? "a4" : v >= 13 ? "a3" : v >= 7 ? "a2" : "a1");
export const Av = ({ v, d = 0 }) => html`<span class="av ${acls(v)}">${v == null ? "–" : (+v).toFixed(d)}</span>`;
// Meta rating 0..100 per position (100 = best player FM allows there); bands for colour only
export const rcls = (v) => (v == null ? "" : v >= 80 ? "a4" : v >= 70 ? "a3" : v >= 55 ? "a2" : "a1");
export const MetaV = ({ v }) => html`<span class="meta-v av ${rcls(v)}">${f1(v)}</span>`;
export const Delta = ({ v }) => html`<span class="meta-v ${cls(v)}">${v == null ? "–" : (v > 0 ? "+" : "") + (+v).toFixed(1)}</span>`;

// Clubs interested in him (FM's own list, also before any bid): a tag with the names on hover.
export const Interest = ({ p }) => (p.interest && p.interest.length
  ? html` <span class="tag amber" title=${"Interested: " + p.interest.join(", ")}>${p.interest.length} club${p.interest.length === 1 ? "" : "s"} interested</span>` : null);
export function Tags({ p }) {
  return html`${p.loan_club ? html`<span class="tag blue" title="Loaned out">→ ${p.loan_club}</span>` : null}
    ${p.injury_until ? html`<span class="tag red" title="Injured in FM">injured → ${p.injury_until}</span>`
      : p.injured ? html`<span class="tag red">unavailable</span>` : null}
    ${p.team && p.team !== "First team" && p.team !== "On loan" && p.own ? html`<span class="tag">${p.team}</span>` : null}
    ${p.intl_duty ? html`<span class="tag red" title="away on international duty">Int · ${p.intl_duty}</span>` : null}
    ${p.late_bloomer ? html`<span class="tag green">late bloomer</span>` : null}
    <${Interest} p=${p}/>
    ${p.readiness_fresh === false && p.condition == null ? html`<span class="tag amber" title="FM last refreshed fitness on ${p.readiness_updated || "?"}">fitness stale</span>` : null}`;
}
export const Nat = ({ p }) => html`<span>${p.nation || "–"}${p.second_nation ? html`<span class="mute"> / ${p.second_nation}</span>` : null}</span>`;
export const PLink = ({ p }) => html`<a href="#/player/${p.uid}" onClick=${(e) => e.stopPropagation()}>${p.name}</a>`;

// ---- table with client-side sorting --------------------------------------------------------------
// cols: [{k, t, num, f:(row)=>vnode, v:(row)=>sortValue, w}]
export function Table({ cols, rows, sort: initial, onRow, rowClass, empty = "Nothing here.", serverSort }) {
  const [sort, setSort] = useState(initial || null);
  const sorted = useMemo(() => {
    if (!sort || serverSort) return rows;
    const c = cols.find((c) => c.k === sort.k);
    if (!c) return rows;
    const val = c.v || ((r) => r[c.k]);
    return [...rows].sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      const d = typeof x === "string" ? x.localeCompare(y) : x - y;
      return sort.dir === "asc" ? d : -d;
    });
  }, [rows, sort]);
  const click = (c) => {
    if (c.nosort) return;
    const next = sort && sort.k === c.k ? { k: c.k, dir: sort.dir === "asc" ? "desc" : "asc" } : { k: c.k, dir: c.num ? "desc" : "asc" };
    serverSort ? serverSort(next) : setSort(next);
  };
  const active = serverSort ? initial : sort;
  if (!rows.length) return html`<div class="tbl-wrap"><div class="empty">${empty}</div></div>`;
  return html`<div class="tbl-wrap"><table>
    <thead><tr>${cols.map((c) => html`<th class="${c.nosort ? "" : "sort"} ${c.num ? "num" : ""}" style=${c.w ? `width:${c.w}` : ""}
      title=${c.title || ""} onClick=${() => click(c)}>${c.t}${active && active.k === c.k ? html`<span class="arr">${active.dir === "asc" ? "▲" : "▼"}</span>` : null}</th>`)}</tr></thead>
    <tbody>${sorted.map((r) => html`<tr class="${onRow ? "click" : ""} ${rowClass ? rowClass(r) : ""}" onClick=${onRow ? () => onRow(r) : null}>
      ${cols.map((c) => html`<td class="${c.num ? "num" : ""} ${c.cls || ""}">${c.f ? c.f(r) : r[c.k] ?? "–"}</td>`)}</tr>`)}</tbody>
  </table></div>`;
}
// Result count, rows per page and page numbers (shown above and below a table).
export const PAGE_SIZES = [25, 50, 100, 200, 500];
export function Pager({ total, offset, limit, onChange, onLimit, noun = "players" }) {
  const pages = Math.max(1, Math.ceil(total / limit)), page = Math.floor(offset / limit) + 1;
  const go_ = (p) => onChange((Math.min(Math.max(p, 1), pages) - 1) * limit);
  const nums = [];
  for (let p = Math.max(1, page - 3); p <= Math.min(pages, page + 3); p++) nums.push(p);
  const from = total ? offset + 1 : 0, to = Math.min(offset + limit, total);
  return html`<div class="pager">
    <b>${total.toLocaleString()}</b> ${noun} found${total ? html` · showing ${from.toLocaleString()}–${to.toLocaleString()}` : null}
    ${pages > 1 ? html`<span class="pages">
      <button class="btn sm" disabled=${page === 1} onClick=${() => go_(1)} title="first page">«</button>
      <button class="btn sm" disabled=${page === 1} onClick=${() => go_(page - 1)}>‹</button>
      ${nums[0] > 1 ? html`<span class="mute">…</span>` : null}
      ${nums.map((p) => html`<button class=${"btn sm" + (p === page ? " primary" : " ghost")} onClick=${() => go_(p)}>${p}</button>`)}
      ${nums[nums.length - 1] < pages ? html`<span class="mute">… ${pages}</span>` : null}
      <button class="btn sm" disabled=${page === pages} onClick=${() => go_(page + 1)}>›</button>
      <button class="btn sm" disabled=${page === pages} onClick=${() => go_(pages)} title="last page">»</button></span>` : null}
    ${onLimit ? html`<label class="small mute" style="margin-left:auto">Rows per page
      <select value=${limit} onChange=${(e) => onLimit(+e.target.value)}>${PAGE_SIZES.map((n) => html`<option value=${n}>${n}</option>`)}</select></label>` : null}
  </div>`;
}

export const Seg = ({ value, options, onChange }) => html`<div class="seg">${options.map(([v, t]) =>
  html`<button class=${value === v ? "on" : ""} onClick=${() => onChange(v)}>${t}</button>`)}</div>`;

export const Loading = () => html`<div class="empty"><span class="spinner"></span></div>`;
export const Err = ({ e }) => html`<div class="callout">${String(e && e.message || e)}</div>`;

// ---- line chart ---------------------------------------------------------------------------------
export function LineChart({ series, xs, height = 170, width = 460, yLabel = "" }) {
  const all = series.flatMap((s) => s.values).filter((v) => v != null);
  if (!all.length) return null;
  const lo = Math.min(...all), hi = Math.max(...all), P = 30, n = Math.max(1, xs.length - 1);
  const x = (i) => P + (i * (width - 2 * P)) / n;
  const y = (v) => height - 22 - ((v - lo) / (hi - lo || 1)) * (height - 40);
  const colors = ["var(--good)", "var(--warn)", "var(--info)", "var(--acc2)"];
  return html`<svg class="chart" viewBox="0 0 ${width} ${height}" width="100%" style="max-width:${width}px">
    ${[lo, (lo + hi) / 2, hi].map((v) => html`<line class="grid" x1=${P} x2=${width - P} y1=${y(v)} y2=${y(v)}/><text x="2" y=${y(v) + 4}>${v.toFixed(1)}</text>`)}
    ${xs.map((t, i) => html`<text x=${x(i) - 8} y=${height - 5}>${t}</text>`)}
    ${series.map((s, j) => html`<polyline fill="none" stroke=${colors[j % 4]} stroke-width="2.2"
      points=${s.values.map((v, i) => (v == null ? "" : `${x(i)},${y(v)}`)).join(" ")}/>
      ${s.values.map((v, i) => (v == null ? null : html`<circle cx=${x(i)} cy=${y(v)} r="2.6" fill=${colors[j % 4]}/>`))}`)}
    ${yLabel ? html`<text x=${width - P - 60} y="12">${yLabel}</text>` : null}
    ${series.length > 1 ? series.map((s, j) => html`<text x=${P + j * 110} y="12" style="fill:${colors[j % 4]}">${s.name}</text>`) : null}
  </svg>`;
}

// ---- toast ---------------------------------------------------------------------------------------
let toastSet = null;
export function Toaster() {
  const [msg, set] = useState(null);
  toastSet = set;
  useEffect(() => { if (msg) { const t = setTimeout(() => set(null), 4500); return () => clearTimeout(t); } }, [msg]);
  return msg ? html`<div class="toast">${msg}</div>` : null;
}
export const toast = (m) => toastSet && toastSet(m);
