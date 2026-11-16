import { html, useState, useApi, useStatus, api, refreshStatus, toast, Table, Seg, Loading, Err, PLink, Tags, Nat, MetaV, date, go } from "../lib.js";

const base = [
  { k: "name", t: "Player", cls: "name", f: (p) => html`<${PLink} p=${p}/><${Tags} p=${p}/>` },
  { k: "age", t: "Age", num: true },
  { k: "club", t: "Club", f: (p) => p.club || html`<span class="mute">free</span>` },
  { k: "nation", t: "Nation", f: (p) => html`<${Nat} p=${p}/>` },
  { k: "positions", t: "Pos", f: (p) => p.positions.join(" ") },
  { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true },
  { k: "peak", t: "Peak", num: true, f: (p) => html`<${MetaV} v=${p.peak}/> <span class="mute small">${p.peak_pos || ""}</span>` },
];

function Section({ title, rows, extra, onSeen, minPeak, unseenOnly }) {
  const shown = rows.filter((r) => (!unseenOnly || !r.seen) && (minPeak === "" || (r.peak ?? -99) >= +minPeak));
  const unseen = shown.filter((r) => !r.seen);
  const cols = [...base.slice(0, 3), ...extra, ...base.slice(3),
    { k: "seen", t: "", nosort: true, f: (r) => r.seen ? html`<span class="mute small">seen</span>`
      : html`<button class="btn sm" onClick=${(e) => { e.stopPropagation(); onSeen([r.uid]); }}>✓ seen</button>` }];
  return html`<div style="margin:12px 0 22px">
    <div class="row" style="margin-bottom:8px"><b>${title}</b><span class="mute small">${shown.length} shown · ${unseen.length} unseen</span>
      <div class="grow"></div>${unseen.length ? html`<button class="btn sm" onClick=${() => onSeen(unseen.map((r) => r.uid))}>Mark ${unseen.length} shown as seen</button>` : null}</div>
    <${Table} cols=${cols} rows=${shown} sort=${{ k: "peak", dir: "desc" }} onRow=${(p) => go("/player/" + p.uid)}
      rowClass=${(r) => (r.seen ? "seen" : "")} empty="Nothing here with these filters."/></div>`;
}

export function Inbox({ query }) {
  const s = useStatus();
  const [tab, setTab] = useState(query.tab || "todos");
  const [unseenOnly, setUnseenOnly] = useState(true);
  const [minPeak, setMinPeak] = useState("");
  const [bi, setBi] = useState(0);
  const { data, error, loading, reload } = useApi("inbox");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const seen = async (body) => { await api("seen", body); await refreshStatus(); reload(); };
  const alerts = data.alerts.filter((a) => !unseenOnly || !a.seen);
  const batches = data.batches;
  const b = batches[bi];
  const filters = html`<div class="toolbar">
    <${Seg} value=${tab} onChange=${setTab} options=${[["todos", `To do in FM (${data.todos.filter((x) => !x.seen).length})`], ["alerts", `Potential alerts (${data.alerts.filter((a) => !a.seen).length})`], ["changes", "Changes"]]}/>
    <label class="switch"><input type="checkbox" checked=${unseenOnly} onChange=${(e) => setUnseenOnly(e.target.checked)}/>unseen only</label>
    <label class="f">Min peak<input style="width:70px" value=${minPeak} onInput=${(e) => setMinPeak(e.target.value)}/></label>
  </div>`;
  if (tab === "todos") {
    const rows = data.todos.filter((x) => !unseenOnly || !x.seen);
    const KIND = { contract: "Contract", squad: "Squad move", error: "Error" };
    const cols = [{ k: "kind", t: "", f: (x) => html`<span class="tag ${x.kind === "squad" ? "blue" : x.kind === "error" ? "red" : "amber"}">${KIND[x.kind] || x.kind}</span>` },
      { k: "name", t: "Player", cls: "name", f: (x) => x.uid ? html`<${PLink} p=${x}/>` : "–" }, { k: "age", t: "Age", num: true },
      { k: "action", t: "To do", f: (x) => html`<b>${x.action}</b>` }, { k: "why", t: "Why", f: (x) => html`<span class="small mute">${x.why || ""}</span>` },
      { k: "seen", t: "", nosort: true, f: (x) => x.seen ? html`<span class="mute small">dismissed</span>`
        : html`<button class="btn sm" onClick=${(e) => { e.stopPropagation(); seen({ kind: "todos", keys: [x.key] }); }}>✓ dismiss</button>` }];
    return html`${filters}
      <div class="row" style="margin-bottom:8px"><span class="small mute">Contracts and squad moves from the latest read. An item goes away by itself once a read shows it done; dismiss hides it until the situation changes.</span><div class="grow"></div>
        ${rows.some((x) => !x.seen) ? html`<button class="btn sm" onClick=${() => seen({ kind: "todos", all: true })}>Dismiss all</button>` : null}</div>
      <${Table} cols=${cols} rows=${rows} sort=${{ k: "kind", dir: "asc" }} onRow=${(x) => x.uid && go("/player/" + x.uid)}
        rowClass=${(r) => (r.seen ? "seen" : "")} empty="Nothing to do in FM."/>`;
  }
  if (tab === "alerts") {
    const cols = [...base, { k: "date", t: "Found", f: (a) => date(a.date) },
      { k: "position", t: "At", f: (a) => html`${a.position || ""}${a.learn ? html` <span class="tag blue" title="He hasn't learned this position yet: his peak after FM's retraining cut clears the threshold by the retrain margin">retrain</span>` : null}` },
      { k: "threshold", t: "Threshold", num: true, f: (a) => html`${a.threshold}${a.national || a.austrian ? html`<span class="tag">nation</span>` : null}` },
      { k: "seen", t: "", nosort: true, f: (a) => a.seen ? html`<span class="mute small">seen</span>`
        : html`<button class="btn sm" onClick=${(e) => { e.stopPropagation(); seen({ kind: "alerts", uids: [a.uid] }); }}>✓ seen</button>` }];
    return html`${filters}
      ${!s.alerts.enabled ? html`<div class="callout info" style="margin-bottom:12px">Alerts are off — set thresholds in <a href="#/settings">Settings</a>.</div>` : null}
      <div class="row" style="margin-bottom:8px"><span class="small mute">A player alerts once; again only if his peak rises by another point.</span><div class="grow"></div>
        ${alerts.some((a) => !a.seen) ? html`<button class="btn sm" onClick=${() => seen({ kind: "alerts", all: true })}>Mark all alerts seen</button>` : null}</div>
      <${Table} cols=${cols} rows=${alerts.filter((a) => minPeak === "" || a.peak >= +minPeak)} sort=${{ k: "peak", dir: "desc" }}
        onRow=${(p) => go("/player/" + p.uid)} rowClass=${(r) => (r.seen ? "seen" : "")} empty="No alerts."/>`;
  }
  if (!batches.length) return html`${filters}<div class="empty">Changes appear from the second read of your save on. Nothing is cleared until you mark it seen.</div>`;
  const onSeen = (uids) => seen({ batch: b.to, uids });
  return html`${filters}
    <div class="row" style="margin-bottom:6px">
      <label class="f">Between reads<select value=${bi} onChange=${(e) => setBi(+e.target.value)}>${batches.map((x, i) => html`<option value=${i}>
        ${date(x.from)} → ${date(x.to)} (${["transfers", "ca_jumps", "interest"].reduce((n, k) => n + (x[k] || []).filter((r) => !r.seen).length, 0)} unseen)</option>`)}</select></label>
      <div class="grow"></div>
      <button class="btn sm" onClick=${() => seen({ batch: b.to, all: true })}>Mark this read seen</button>
      <button class="btn sm" onClick=${() => seen({ all: true })}>Mark everything seen</button>
    </div>
    ${b.interest && b.interest.length ? html`<${Section} title="New club interest in your players" rows=${b.interest} onSeen=${onSeen} minPeak="" unseenOnly=${unseenOnly}
      extra=${[{ k: "new_clubs", t: "Newly interested", nosort: true }]}/>` : null}
    <p class="small mute">Only your players, your shortlists and your transfer targets. New players worth a look come as potential alerts.</p>
    <${Section} title="Transfers" rows=${b.transfers} onSeen=${onSeen} minPeak=${minPeak} unseenOnly=${unseenOnly}
      extra=${[{ k: "from_club", t: "From" }, { k: "to_club", t: "To" }]}/>
    <${Section} title="CA jumps" rows=${b.ca_jumps} onSeen=${onSeen} minPeak=${minPeak} unseenOnly=${unseenOnly}
      extra=${[{ k: "ca_jump", t: "CA", num: true, v: (r) => r.ca_to - r.ca_from, f: (r) => html`${r.ca_from} → <b>${r.ca_to}</b>` }]}/>`;
}
