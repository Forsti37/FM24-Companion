import { html, useState, useEffect, useStatus, refreshStatus, toast, api, qs, Table, Pager, Loading, Err, Tags, Nat, PLink, MetaV, money, date, go, Seg } from "../lib.js";

// ---- all fields (column chooser + AND/OR filter), cached once ----------------------------------------
let FIELDS = null;
export function useFields() {
  const [f, setF] = useState(FIELDS);
  useEffect(() => { if (!FIELDS) api("fields").then((x) => { FIELDS = x; setF(x); }); }, []);
  return f;
}
export const store = { get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} } };
const OPS = [">=", "<=", "=", "!=", ">", "<", "contains"];
const groupsOf = (fields) => fields.reduce((m, f) => ((m[f.group] = m[f.group] || []).push(f), m), {});

function FieldSelect({ fields, value, onChange }) {
  return html`<select value=${value} onChange=${(e) => onChange(e.target.value)}>${Object.entries(groupsOf(fields)).map(([g, fs]) =>
    html`<optgroup label=${g}>${fs.map((f) => html`<option value=${f.key}>${f.label}</option>`)}</optgroup>`)}</select>`;
}

export function Advanced({ fields, where, setWhere }) {
  const conds = where.conds;
  const upd = (i, k, v) => setWhere({ ...where, conds: conds.map((c, j) => (j === i ? { ...c, [k]: v } : c)) });
  return html`<div class="card" style="margin-top:10px;padding:10px 12px">
    <div class="row" style="gap:8px;margin-bottom:6px"><b class="small">Advanced filter</b>
      <${Seg} value=${where.op} onChange=${(v) => setWhere({ ...where, op: v })} options=${[["and", "all (AND)"], ["or", "any (OR)"]]}/>
      <button class="btn sm" type="button" onClick=${() => setWhere({ ...where, conds: [...conds, { f: "pace", o: ">=", v: "" }] })}>+ condition</button>
      <span class="small mute">Fields marked * are computed by the model and are slower on large lists. Press Search to apply.</span></div>
    ${conds.map((c, i) => html`<div class="row" style="gap:6px;margin:4px 0">
      <${FieldSelect} fields=${fields} value=${c.f} onChange=${(v) => upd(i, "f", v)}/>
      <select value=${c.o} onChange=${(e) => upd(i, "o", e.target.value)}>${OPS.map((o) => html`<option>${o}</option>`)}</select>
      <input style="width:110px" value=${c.v} onInput=${(e) => upd(i, "v", e.target.value)}/>
      ${(fields.find((f) => f.key === c.f) || {}).computed ? html`<span class="mute">*</span>` : null}
      <button class="btn sm ghost" type="button" onClick=${() => setWhere({ ...where, conds: conds.filter((_, j) => j !== i) })}>✕</button></div>`)}
  </div>`;
}

// Saved filters (config filter_presets[page][name] = {f, where, cols}); shared by Player search and Transfer upgrades.
export function Presets({ page, current, onLoad }) {
  const s = useStatus();
  const all = (s.config.filter_presets || {});
  const mine = all[page] || {};
  const [pick, setPick] = useState("");
  const write = async (next) => { await api("config", { filter_presets: { ...all, [page]: next } }); await refreshStatus(); };
  const saveAs = async () => { const n = prompt("Name of this filter:", pick || ""); if (n) { await write({ ...mine, [n]: current() }); setPick(n); toast("Filter saved."); } };
  const del = async () => { if (pick && confirm(`Delete filter "${pick}"?`)) { const { [pick]: _, ...rest } = mine; await write(rest); setPick(""); } };
  return html`<span class="row" style="gap:6px">
    <select value=${pick} onChange=${(e) => { setPick(e.target.value); if (mine[e.target.value]) onLoad(mine[e.target.value]); }}>
      <option value="">Saved filters…</option>${Object.keys(mine).sort().map((n) => html`<option>${n}</option>`)}</select>
    <button class="btn sm" type="button" onClick=${saveAs}>Save filter</button>
    ${pick ? html`<button class="btn sm ghost" type="button" onClick=${del}>Delete</button>` : null}</span>`;
}

function ColumnChooser({ fields, cols, setCols, onClose }) {
  const toggle = (k) => setCols(cols.includes(k) ? cols.filter((c) => c !== k) : [...cols, k]);
  return html`<div class="card" style="margin-top:10px;padding:10px 12px">
    <div class="row" style="margin-bottom:6px"><b class="small">Extra columns</b>
      <button class="btn sm ghost" type="button" onClick=${() => setCols([])}>none</button>
      <button class="btn sm ghost" type="button" style="margin-left:auto" onClick=${onClose}>Close</button></div>
    <div class="grid g4">${Object.entries(groupsOf(fields)).map(([g, fs]) => html`<div><div class="small mute" style="margin:6px 0 2px">${g}</div>
      ${fs.map((f) => html`<label class="switch small" style="display:flex"><input type="checkbox" checked=${cols.includes(f.key)} onChange=${() => toggle(f.key)}/>${f.label}${f.computed ? " *" : ""}</label>`)}</div>`)}</div>
  </div>`;
}

const POS = ["", "GK", "DL", "DC", "DR", "WBL", "WBR", "DM", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST"];
const BLANK = { q: "", min_age: "", max_age: "", pos: "", nation: "", club: "", min_ca: "", min_pa: "", min_peak: "",
  min_meta: "", max_value: "", contract_before: "", only: "", own: "" };

export function Players({ query }) {
  const s = useStatus();
  const [f, setF] = useState({ ...BLANK, ...query });
  const [applied, setApplied] = useState({ ...BLANK, ...query });
  const [sort, setSort] = useState({ k: query.sort || "peak", dir: "desc" });
  const [offset, setOffset] = useState(0);
  const [res, setRes] = useState({ loading: true });
  const fields = useFields();
  const [extra, setExtraState] = useState(store.get("fmc.players.cols", []));
  const setExtra = (c) => { setExtraState(c); store.set("fmc.players.cols", c); };
  const [where, setWhere] = useState(store.get("fmc.players.where", { op: "and", conds: [] }));
  const [appliedWhere, setAppliedWhere] = useState(where);
  const [panel, setPanel] = useState(where.conds.length ? "filter" : "");
  const [limit, setLimitState] = useState(store.get("fmc.players.limit", 50));
  const setLimit = (n) => { setLimitState(n); store.set("fmc.players.limit", n); setOffset(0); };
  useEffect(() => {
    setRes((r) => ({ ...r, loading: true }));
    const rate = (s.config.currency || {}).rate || 1;
    const w = appliedWhere.conds.filter((c) => c.v !== "").length ? JSON.stringify(appliedWhere) : "";
    const p = { ...applied, max_value: applied.max_value ? (applied.max_value * 1e6) / rate : "", sort: sort.k, dir: sort.dir, offset, limit,
      where: w, cols: extra.join(",") };
    api("players?" + qs(p)).then((data) => setRes({ data }), (error) => setRes({ error }));
  }, [applied, appliedWhere, sort, offset, limit, extra.join(",")]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? (e.target.checked ? "1" : "") : e.target.value });
  const apply = (e) => { e && e.preventDefault(); setOffset(0); setApplied({ ...f }); setAppliedWhere(where); store.set("fmc.players.where", where); };
  const reset = () => { setF(BLANK); setOffset(0); setApplied(BLANK); const w = { op: "and", conds: [] }; setWhere(w); setAppliedWhere(w); store.set("fmc.players.where", w); };
  const S = useStatus();
  const myNation = (S && S.alerts && S.alerts.nation) || "";
  const onlyNation = () => { const n = { ...f, nation: myNation }; setF(n); setOffset(0); setApplied(n); };
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (p) => html`<${PLink} p=${p}/><${Tags} p=${p}/>` },
    { k: "age", t: "Age", num: true },
    { k: "club", t: "Club", f: (p) => p.club_id ? html`<a href="#/club/${p.club_id}" onClick=${(e) => e.stopPropagation()}>${p.club}</a>` : html`<span class="mute">free</span>` },
    { k: "nation", t: "Nation", nosort: true, f: (p) => html`<${Nat} p=${p}/>` },
    { k: "positions", t: "Pos", nosort: true, f: (p) => p.positions.join(" ") },
    { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true }, { k: "cap", t: "Cap", num: true, title: "CA where his growth stops: PA, or lower under FM's hidden development ceiling (1-5)", f: (r) => html`${r.cap ?? "–"}${r.dev_ceiling ? html`<span class=${"small " + (r.dev_ceiling <= 2 ? "neg" : "mute")}> ·${r.dev_ceiling}</span>` : null}` },
    { k: "meta", t: "Meta", num: true, f: (p) => html`<${MetaV} v=${p.meta}/>` },
    { k: "peak", t: "Peak", num: true, f: (p) => html`<${MetaV} v=${p.peak}/> <span class="mute small">${p.peak_pos || ""}</span>` },
    { k: "contract", t: "Contract", f: (p) => date(p.contract_expires) },
    { k: "value", t: "Value", num: true, f: (p) => money(p.value) },
    ...extra.map((k) => {
      const fd = (fields || []).find((x) => x.key === k) || { label: k, kind: "num" };
      const rating = k === "matchday" || k.startsWith("rating_");
      return { k, t: fd.label, num: fd.kind === "num", f: (p) => (rating ? html`<${MetaV} v=${p[k]}/>` : p[k] ?? "–") };
    }),
  ];
  const lists = s.shortlists || [];
  return html`
    <form class="card" style="margin-bottom:14px" onSubmit=${apply}>
      <div class="toolbar" style="margin:0">
        <label class="f grow">Name<input value=${f.q} onInput=${set("q")} placeholder="search by name"/></label>
        <label class="f">Age<div class="row"><input style="width:56px" value=${f.min_age} onInput=${set("min_age")} placeholder="min"/>
          <input style="width:56px" value=${f.max_age} onInput=${set("max_age")} placeholder="max"/></div></label>
        <label class="f">Natural at<select value=${f.pos} onChange=${set("pos")}>${POS.map((p) => html`<option value=${p}>${p || "any"}</option>`)}</select></label>
        <label class="f">Nation<input style="width:130px" value=${f.nation} onInput=${set("nation")} placeholder="incl. 2nd nation"/></label>
        <label class="f">Club<input style="width:140px" value=${f.club} onInput=${set("club")}/></label>
        <label class="f">Min CA<input style="width:64px" value=${f.min_ca} onInput=${set("min_ca")}/></label>
        <label class="f">Min PA<input style="width:64px" value=${f.min_pa} onInput=${set("min_pa")}/></label>
        <label class="f" title="Projected peak Meta">Min peak<input style="width:64px" value=${f.min_peak} onInput=${set("min_peak")}/></label>
        <label class="f">Min Meta<input style="width:64px" value=${f.min_meta} onInput=${set("min_meta")}/></label>
        <label class="f">Contract until<input type="date" value=${f.contract_before} onInput=${set("contract_before")}/></label>
        <label class="f">List<select value=${f.only} onChange=${set("only")}>
          <option value="">all players</option><option value="targets">transfer targets</option><option value="shortlists">all shortlists</option>
          ${lists.map((n) => html`<option value=${"list:" + n}>shortlist: ${n}</option>`)}</select></label>
        <label class="switch"><input type="checkbox" checked=${f.own === "1"} onChange=${set("own")}/>incl. my club</label>
      </div>
      <div class="row" style="margin-top:10px">
        <button class="btn primary" type="submit">Search</button>
        ${myNation ? html`<button class="btn" type="button" onClick=${onlyNation}>${myNation} only</button>` : null}
        <button class="btn ghost" type="button" onClick=${reset}>Reset</button>
        <${Presets} page="players" current=${() => ({ f, where, cols: extra })}
          onLoad=${(p) => { setF({ ...BLANK, ...p.f }); setWhere(p.where || { op: "and", conds: [] }); setAppliedWhere(p.where || { op: "and", conds: [] }); if (p.cols) setExtra(p.cols); setOffset(0); setApplied({ ...BLANK, ...p.f }); }}/>
        <button class=${"btn" + (panel === "filter" ? " primary" : "")} type="button" onClick=${() => setPanel(panel === "filter" ? "" : "filter")}>Advanced filter${where.conds.length ? " (" + where.conds.length + ")" : ""}</button>
        <button class=${"btn" + (panel === "cols" ? " primary" : "")} type="button" onClick=${() => setPanel(panel === "cols" ? "" : "cols")}>Columns${extra.length ? " (+" + extra.length + ")" : ""}</button>
        <span class="small mute">Transfer value is unreadable for most players on this build (shown as –).</span>
      </div>
      ${fields && panel === "filter" ? html`<${Advanced} fields=${fields} where=${where} setWhere=${setWhere}/>` : null}
      ${fields && panel === "cols" ? html`<${ColumnChooser} fields=${fields} cols=${extra} setCols=${setExtra} onClose=${() => setPanel("")}/>` : null}
    </form>
    ${res.error ? html`<${Err} e=${res.error}/>` : !res.data ? html`<${Loading}/>` : html`
      <${Pager} total=${res.data.total} offset=${offset} limit=${limit} onChange=${setOffset} onLimit=${setLimit}/>
      <${Table} cols=${cols} rows=${res.data.rows} sort=${sort} serverSort=${(n) => { setOffset(0); setSort(n); }}
        onRow=${(p) => go("/player/" + p.uid)} empty="No player matches."/>
      <${Pager} total=${res.data.total} offset=${offset} limit=${limit} onChange=${setOffset} onLimit=${setLimit}/>`}`;
}
