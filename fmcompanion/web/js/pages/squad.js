import { html, useState, useApi, useStatus, api, refreshStatus, toast, Table, Seg, Loading, Err, Tags, Nat, PLink, MetaV, f1, date, money, go } from "../lib.js";

const MORALE = (v) => (v == null ? "–" : v >= 18 ? "Superb" : v >= 15 ? "Very good" : v >= 12 ? "Good" : v >= 9 ? "Okay" : v >= 6 ? "Poor" : "Very poor");

export async function toggleUnavailable(uid, status) {
  const cur = new Set(status.config.unavailable || []);
  cur.has(uid) ? cur.delete(uid) : cur.add(uid);
  await api("config", { unavailable: [...cur] });
  await refreshStatus();
  toast(cur.has(uid) ? "Marked unavailable — excluded from Best XI." : "Available again.");
}

export function Squad({ query }) {
  const s = useStatus();
  const [scope, setScope] = useState(query.scope || "first");
  const { data, error, loading, reload } = useApi("squad?scope=" + scope, [s.config.unavailable && s.config.unavailable.length]);
  const cols = [
    { k: "name", t: "Player", f: (p) => html`<${PLink} p=${p}/><${Tags} p=${p}/>`, cls: "name" },
    { k: "age", t: "Age", num: true },
    { k: "positions", t: "Pos", f: (p) => p.positions.join(" "), v: (p) => p.positions[0] || "" },
    { k: "nation", t: "Nation", f: (p) => html`<${Nat} p=${p}/>` },
    { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true }, { k: "cap", t: "Cap", num: true, title: "CA where his growth stops: PA, or lower under FM's hidden development ceiling (1-5)", f: (r) => html`${r.cap ?? "–"}${r.dev_ceiling ? html`<span class=${"small " + (r.dev_ceiling <= 2 ? "neg" : "mute")}> ·${r.dev_ceiling}</span>` : null}` },
    { k: "meta", t: "Meta", num: true, f: (p) => html`<${MetaV} v=${p.meta}/>`, title: "0–100 in his best natural position (100 = best player FM allows there)" },
    { k: "matchday", t: "Today", num: true, f: (p) => html`<${MetaV} v=${p.matchday}/>`, title: "Rating with today's condition, sharpness, morale and fatigue (harness); – when FM hasn't refreshed them" },
    { k: "peak", t: "Peak", num: true, f: (p) => html`<${MetaV} v=${p.peak}/>`, title: "Projected peak rating in his best natural position" },
    { k: "condition", t: "Cond", num: true, f: (p) => f1(p.condition) },
    { k: "sharpness", t: "Sharp", num: true, f: (p) => f1(p.sharpness) },
    { k: "morale", t: "Morale", f: (p) => MORALE(p.morale), v: (p) => p.morale },
    { k: "contract_expires", t: "Contract", f: (p) => date(p.contract_expires) },
    { k: "wage", t: "Wage", num: true, f: (p) => money(p.wage, true) },
    { k: "flags", t: "", nosort: true, f: (p) => html`${p.flags.length ? html`<span class="flag" title=${p.flags.join("\n")}>⚑ ${p.flags.length}</span>` : null}
      ${p.injury_until ? null : html`<button class="btn sm ghost" title="Mark (un)available" onClick=${(e) => { e.stopPropagation(); toggleUnavailable(p.uid, s).then(reload); }}>
        ${p.injured ? "✚ available" : "✖ unavailable"}</button>`}` },
  ];
  return html`
    <div class="toolbar">
      <${Seg} value=${scope} onChange=${setScope} options=${[["first", "First team"], ["club", "Rest of club"], ["all", "Whole club"]]}/>
      <span class="small mute">${data ? data.length + " players" : ""} · Rest of club = academy, reserves and players out on loan</span>
    </div>
    ${loading && !data ? html`<${Loading}/>` : error ? html`<${Err} e=${error}/>` :
      html`<${Table} cols=${cols} rows=${data} sort=${{ k: "meta", dir: "desc" }} onRow=${(p) => go("/player/" + p.uid)}
        rowClass=${(p) => (p.injured || p.loan_club ? "seen" : "")}/>`}
    <p class="note">Meta = what his attributes are worth in league points (harness curves), shown 0–100 per position: 0 = every attribute 1,
      100 = the best player FM allows in that position (CA ≤ 200). Peak = the rating he can reach by 28 as a regular starter
      (LightningFlik development function, harvestgreen22 training rows), capped by PA.</p>`;
}
