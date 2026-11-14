import { html, useState, useEffect, useStatus, managedName, api, qs, Table, Pager, Loading, Err, PLink, Tags, Interest, MetaV, Delta, money, go, f2, sgn, cls, Seg } from "../lib.js";
import { useFields, store, Advanced, Presets } from "./players.js";

const BLANK = { sort: "upgrade", min_age: "", max_age: "", nation: "", club: "", max_value_m: "", only: "", mode: "now" };

function EngineBox({ job, onPoll }) {
  useEffect(() => {
    if (!job || job.status !== "running") return;
    const t = setTimeout(async () => onPoll(await api("engine")), 2000);
    return () => clearTimeout(t);
  }, [job]);
  if (!job) return null;
  return html`<div class="card" style="margin-bottom:14px"><h3>FM24 engine test ${job.name ? "— " + job.name : ""}</h3>
    ${job.status === "running" ? html`<p class="small"><span class="spinner"></span> simulating your next match… ${(job.log || []).slice(-2).join(" · ")}</p>` : null}
    ${job.status === "error" ? html`<div class="callout">${job.error}</div>` : null}
    ${job.status === "done" && job.result ? html`<table><thead><tr><th>Slot</th><th>Replaces</th><th class="num">Δ pts/season</th><th class="num">± SE</th></tr></thead>
      <tbody>${job.result.options.map((o) => html`<tr><td>${o.slot}</td><td>${o.replaces}</td><td class="num ${cls(o.delta_season_pts)}">${sgn(o.delta_season_pts)}</td>
        <td class="num">${f2(o.se)}</td></tr>`)}</tbody></table>` : null}
    <p class="note">Puts him into your next match in place of the starter (FM-24-Match-Harness, paired seeds). FM24 must be idle on the pre-match screen.</p></div>`;
}

// The two FM shortlists the app keeps filled (squadplan.shortlist_plan; written by memory/writer.shortlist_set).
function ManagedLists() {
  const S = useStatus();
  const [st, setSt] = useState(null);
  const call = async (apply) => {
    setSt({ busy: true });
    try {
      const r = await fetch("/api/write/shortlists", { method: "POST", body: JSON.stringify({ apply }) }).then((x) => x.json());
      if (r.error) throw new Error(r.error);
      setSt(apply ? { results: r.results } : { plan: r });
    } catch (e) { setSt({ error: String(e.message || e) }); }
  };
  const body = !st ? html`<button class="btn" onClick=${() => call(false)}>Show what goes on them…</button>`
    : st.busy ? html`<span class="mute small">Working…</span>`
    : st.error ? html`<span class="neg small">${st.error}</span>`
    : st.plan ? html`<div class="small">${Object.values(st.plan.lists).map((l) => html`<div style="margin-bottom:6px"><b>${l.name}</b>: ${l.players.length} players —
        ${l.players.slice(0, 8).map((x) => x.name + " (" + x.age + ", +" + x.upgrade.toFixed(1) + ")").join(", ")}${l.players.length > 8 ? " …" : ""}</div>`)}
        <button class="btn primary" onClick=${() => call(true)}>Write into FM</button> <button class="btn" onClick=${() => setSt(null)}>Cancel</button>
        <div class="mute">Each list keeps at most as many players as it holds now — fill it once in FM with placeholders. ${st.plan.note}.</div></div>`
    : html`<div class="small">${st.results.map((r) => html`<div class=${r.error ? "neg" : "pos"}>${r.name}: ${r.error || r.set + " of " + r.room + " places set" + (r.truncated ? ", " + r.truncated + " didn't fit" : "") + (r.missing.length ? ", " + r.missing.length + " not found" : "")}</div>`)}</div>`;
  return html`<div class="card" style="margin-bottom:14px"><h3>Managed shortlists in FM</h3>
    <div class="small mute" style="margin-bottom:6px">${managedName(S, "shortlist_youth")}: under-19s from other clubs whose peak upgrades your XI · ${managedName(S, "shortlist_upgrades")}: upgrades today, or at their peak at 20–23 · ${managedName(S, "shortlist_bargains")}: release clause or asking price within your budget, or a contract ending soon. Refilled after every read when switched on in Settings.</div>${body}</div>`;
}

export function Transfers() {
  const s = useStatus();
  const [f, setF] = useState({ ...BLANK, ...store.get("fmc.targets.filters", {}) });
  const [applied, setApplied] = useState(f);
  const [res, setRes] = useState({});
  const [offset, setOffset] = useState(0);
  const [limit, setLimitState] = useState(store.get("fmc.targets.limit", 50));
  const setLimit = (n) => { setLimitState(n); store.set("fmc.targets.limit", n); setOffset(0); };
  const fields = useFields();
  const [where, setWhere] = useState(store.get("fmc.targets.where", { op: "and", conds: [] }));
  const [appliedWhere, setAppliedWhere] = useState(where);
  const [showAdv, setShowAdv] = useState(where.conds.length > 0);
  const [job, setJob] = useState(null);
  const engine = async (r) => {
    try { setJob({ ...(await api("engine/transfer", { uid: r.uid })), name: r.name }); }
    catch (e) { setJob({ status: "error", error: e.message, name: r.name }); }
  };
  useEffect(() => {
    setRes((r) => ({ ...r, loading: true }));
    const rate = (s.config.currency || {}).rate || 1;
    const w = appliedWhere.conds.filter((c) => c.v !== "").length ? JSON.stringify(appliedWhere) : "";
    const p = { ...applied, max_value_m: applied.max_value_m ? applied.max_value_m / rate : "", where: w, offset, limit };
    api("targets?" + qs(p)).then((data) => setRes({ data }), (error) => setRes({ error }));
  }, [applied, appliedWhere, offset, limit]);
  const apply = (e, next) => {
    e && e.preventDefault();
    const n = next || f;
    setOffset(0); setApplied({ ...n }); setAppliedWhere(where);
    store.set("fmc.targets.filters", n); store.set("fmc.targets.where", where);
  };
  const reset = () => { setF(BLANK); const w = { op: "and", conds: [] }; setWhere(w); setOffset(0); setApplied(BLANK); setAppliedWhere(w);
    store.set("fmc.targets.filters", BLANK); store.set("fmc.targets.where", w); };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (r) => html`<${PLink} p=${r}/><${Interest} p=${r}/>` },
    { k: "age", t: "Age", num: true }, { k: "club", t: "Club" }, { k: "slot", t: "Slot", f: (r) => html`${r.slot}${r.retrain ? html` <span class="tag" title=${"rated as if he had learned " + r.retrain + " (familiarity 18, after FM's one-off retraining cut); ~" + r.learn_matches + " matches to learn"}>learn ~${r.learn_matches}</span>` : null}` },
    { k: "meta", t: f.mode === "peak" ? "Peak in slot" : "Rating in slot", num: true, f: (r) => html`<${MetaV} v=${r.meta}/>`,
      title: f.mode === "peak" ? "the rating he can reach in that slot: growth to his cap after a move to you; young players in a slot they'd learn" : "his rating in that slot today" },
    { k: "upgrade", t: f.mode === "peak" ? "Upgrade at peak" : "Upgrade", num: true, f: (r) => html`<${Delta} v=${r.upgrade}/>`,
      title: "rating points over your weakest starter in that slot today" },
    { k: "cap_if_signed", t: "Cap if signed", num: true, title: "Expected CA where his growth stops after a move to your club (FM re-rolls the hidden development ceiling at your training facilities)",
      f: (r) => html`${r.cap_if_signed ?? "–"}<span class="small mute" title=${"PA " + r.pa + " · ceiling now " + (r.dev_ceiling ?? "?") + " → cap " + r.cap_now}> / ${r.pa ?? "–"}</span>` },
    { k: "headroom", t: "Room", num: true, title: "Cap if signed − CA" },
    { k: "why", t: "Drivers", nosort: true, f: (r) => html`<span class="small mute">${r.why.map(([k, v]) => k.replace(/_/g, " ") + " " + (v > 0 ? "+" : "") + v).join(" · ")}</span>` },
    { k: "flags", t: "", nosort: true, f: (r) => html`${r.flags.length ? html`<span class="flag" title=${r.flags.join("\n")}>⚑ ${r.flags.length}</span>` : null}
      ${s.experiments ? html`<button class="btn sm ghost" title="Test him in FM24's engine" onClick=${(e) => { e.stopPropagation(); engine(r); }}>engine test</button>` : null}` },
  ];
  return html`
    <${ManagedLists}/>
    <form class="card" style="margin-bottom:14px" onSubmit=${apply}><div class="toolbar" style="margin:0">
      <label class="f">Rate by<${Seg} value=${f.mode} onChange=${(v) => { const n = { ...f, mode: v }; setF(n); apply(null, n); }} options=${[["now", "Now"], ["peak", "Peak"]]}/></label>
      <label class="f">Sort<select value=${f.sort} onChange=${set("sort")}><option value="upgrade">Upgrade to XI</option><option value="meta">Meta</option>
        <option value="efficiency">Rating per 100 CA</option></select></label>
      <label class="f">Age<div class="row"><input style="width:56px" value=${f.min_age} onInput=${set("min_age")} placeholder="min"/>
        <input style="width:56px" value=${f.max_age} onInput=${set("max_age")} placeholder="max"/></div></label>
      <label class="f">Nation<input style="width:120px" value=${f.nation} onInput=${set("nation")} placeholder="incl. 2nd nation"/></label>
      <label class="f">Club<input style="width:130px" value=${f.club} onInput=${set("club")}/></label>
      <label class="f">Max value (M)<input style="width:70px" value=${f.max_value_m} onInput=${set("max_value_m")}/></label>
      <label class="f">List<select value=${f.only} onChange=${set("only")}><option value="">all players</option><option value="targets">transfer targets</option>
        <option value="shortlists">all shortlists</option>${(s.shortlists || []).map((n) => html`<option value=${"list:" + n}>shortlist: ${n}</option>`)}</select></label>
      <button class="btn primary" type="submit">Rank</button>
      <button class="btn ghost" type="button" onClick=${reset}>Reset</button>
      <${Presets} page="transfers" current=${() => ({ f, where })}
        onLoad=${(p) => { const n = { ...BLANK, ...p.f }; setF(n); setWhere(p.where || { op: "and", conds: [] }); setOffset(0); setApplied(n); setAppliedWhere(p.where || { op: "and", conds: [] }); }}/>
      <button class=${"btn" + (showAdv ? " primary" : "")} type="button" onClick=${() => setShowAdv(!showAdv)}>Advanced filter${where.conds.length ? " (" + where.conds.length + ")" : ""}</button>
      <span class="small mute">${f.mode === "peak"
        ? "Peak: the rating he can reach in each slot (his growth cap after a move to you; young players also in slots they'd learn), against your weakest starter there today."
        : "Players natural (≥ 18) in a slot of your formation (young ones also where they'd learn), ranked by how much they would add over your weakest starter there."}</span>
    </div>
    ${fields && showAdv ? html`<${Advanced} fields=${fields} where=${where} setWhere=${setWhere}/>` : null}</form>
    <${EngineBox} job=${job} onPoll=${(j) => setJob({ ...j, name: job.name })}/>
    ${res.error ? html`<${Err} e=${res.error}/>` : !res.data ? html`<${Loading}/>` : html`
      <${Pager} total=${res.data.total} offset=${offset} limit=${limit} onChange=${setOffset} onLimit=${setLimit}/>
      ${res.loading ? html`<${Loading}/>` : html`<${Table} cols=${cols} rows=${res.data.rows} onRow=${(r) => go("/player/" + r.uid)} empty="Nobody matches these filters."/>`}
      <${Pager} total=${res.data.total} offset=${offset} limit=${limit} onChange=${setOffset} onLimit=${setLimit}/>`}
    <p class="note">Candidates are players whose rating comes close to your weakest starter (young ones a little further below);
      unfiltered the 2,500 best of them are ranked, so a filter can show more results than no filter.
      Ratings are Meta on a 0–100 scale per position: 0 = every attribute 1, 100 = the best player FM allows there (CA ≤ 200).
      Rating per 100 CA is the price view: CA drives value and wages, Meta drives results.</p>`;
}
