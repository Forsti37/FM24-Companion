import { html, useState, useEffect, useApi, api, Seg, Loading, Err, MetaV, Table, PLink, go, toast } from "../lib.js";

const ROLE_INFO = { start: "Starter", backup: "Backup", backup2: "Backup 2", talent1: "Talent 1", talent2: "Talent 2" };
const talentRole = (r) => r.startsWith("talent");
// what a cell is picked by: talents by peak; starters/backups by the team's weight of today vs peak
const kindOf = (team, role) => (talentRole(role) || team.now_weight === 0 ? "peak" : team.now_weight >= 1 ? "now" : "mix");
const KIND_LABEL = { now: "now", peak: "peak", mix: "now · peak" };
const byLabel = { now: "today's rating", peak: "peak rating", mix: "35 % today, 65 % peak" };

function Cell({ c, kind, selected, onSelect }) {
  const main = kind === "now" ? c && c.now : c && c.peak;
  const other = kind === "now" ? c && c.peak : c && c.now;
  return html`<td class="dcell ${selected ? "sel" : ""}" onClick=${onSelect} title="click to change">
    ${c ? html`<div class="drow">
        <span class="dname">${c.pinned ? html`<span title="pinned by you">📌 </span>` : null}${c.name}</span>
        ${kind === "mix" ? html`<span class="small mute" title="today">${c.now ?? "–"}</span>` : null}<${MetaV} v=${main}/></div>
      <div class="dsub">${c.shared ? html`<span class="tag" title="first-team backup 2, also planned here">1st team B2</span> ` : null}${c.age} y${kind !== "mix" && other != null ? html` · <span title=${kind === "now" ? "peak" : "today"}>${kind === "now" ? "peak" : "now"} ${other}</span>` : null}${c.loan_club ? html` · <span class="tag">on loan</span>` : null}${c.injured ? html` · <span class="neg">injured</span>` : null}${c.proficiency < 18 ? html` · pos ${c.proficiency}` : null}</div>`
      : html`<span class="mute small">— empty —</span>`}</td>`;
}

function Picker({ team, slot, role, cell, onDone, onClose }) {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const kind = kindOf(team, role);
  useEffect(() => { setRows(null); api(`depth/candidates?index=${slot.index}&role=${role}&team=${team.key}`).then(setRows, (e) => toast(String(e))); }, [slot.index, role, team.key]);
  const pin = (body) => api("depth/pin", body).then(onDone, (e) => toast(String(e)));
  const shown = (rows || []).filter((r) => !q || r.name.toLowerCase().includes(q.toLowerCase()));
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (r) => html`${r.name}${r.loan_club ? html` <span class="tag">on loan</span>` : null}` },
    { k: "age", t: "Age", num: true },
    { k: "proficiency", t: "Pos", num: true, title: "familiarity in this slot" },
    { k: "now", t: "Now", num: true, f: (r) => html`<${MetaV} v=${r.now}/>` },
    { k: "peak", t: "Peak", num: true, f: (r) => html`<${MetaV} v=${r.peak}/>` },
    ...(kind === "mix" ? [{ k: "fit", t: "Fit", num: true, title: byLabel.mix, f: (r) => html`<b>${r.fit}</b>` }] : []),
    { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true },
    { k: "where", t: "Currently", f: (r) => html`<span class="small mute">${r.where || "not assigned"}</span>` },
  ];
  return html`<div class="card" style="margin-top:14px">
    <h3>${team.label} · ${slot.slot} · ${ROLE_INFO[role]} <span class="mute small">picked by ${byLabel[kind]}</span>
      <span class="right"><button class="btn sm ghost" onClick=${onClose}>Close</button></span></h3>
    <div class="row" style="gap:8px;margin-bottom:8px">
      ${cell && !cell.pinned ? html`<button class="btn sm" onClick=${() => pin({ uid: cell.uid, team: team.key, slot: slot.index, role })}>📌 Keep ${cell.name} here</button>` : null}
      ${cell && cell.pinned ? html`<button class="btn sm" onClick=${() => pin({ uid: cell.uid, unpin: true, team: team.key })}>Unpin ${cell.name}</button>` : null}
      ${cell ? html`<button class="btn sm ghost" onClick=${() => pin({ uid: cell.uid, team: null })} title="never propose him for any team">Leave ${cell.name} out</button>` : null}
      <input placeholder="search name" value=${q} onInput=${(e) => setQ(e.target.value)} style="margin-left:auto;width:180px"/></div>
    ${rows == null ? html`<${Loading}/>` : html`<div style="max-height:460px;overflow:auto">
      <${Table} cols=${cols} rows=${shown} sort=${{ k: kind === "mix" ? "fit" : kind, dir: "desc" }}
        onRow=${(r) => pin({ uid: r.uid, team: team.key, slot: slot.index, role })}/></div>`}
    <p class="note">Click a column to sort. Picking a player pins him to this cell (and takes him out of wherever the proposal had him).</p>
  </div>`;
}

function TeamView({ team, sel, setSel }) {
  const roles = team.roles || ["start", "backup"];
  const squadBy = team.now_weight >= 1 ? "today's rating" : team.now_weight === 0 ? "peak rating" : "35 % today, 65 % peak";
  return html`<div class="card"><table class="fixed depth"><thead><tr><th style="width:7%">Slot</th>
      ${roles.map((r) => html`<th>${ROLE_INFO[r]} <span class="mute small">${KIND_LABEL[kindOf(team, r)]}</span></th>`)}</tr></thead>
    <tbody>${team.slots.map((s) => html`<tr><td><b>${s.slot}</b></td>
      ${roles.map((role) => html`<${Cell} c=${s[role]} kind=${kindOf(team, role)}
        selected=${sel && sel.team === team.key && sel.index === s.index && sel.role === role}
        onSelect=${() => setSel({ team: team.key, index: s.index, role })}/>`)}</tr>`)}</tbody></table>
    <p class="note">${team.label}: starters and backups by ${squadBy}. Ratings 0–100 per position, no match-day state.
      Loaned-out players only by pin. The first team's second backups may also play for the B team. Talents have their own page (Talents). Click a cell to change or pin it.</p></div>`;
}

function Others({ rows, title }) {
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (r) => html`${r.name}${r.loan_club ? html` <span class="tag">on loan</span>` : null}` },
    { k: "age", t: "Age", num: true }, { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true },
    { k: "positions", t: "Positions", nosort: true, f: (r) => html`<span class="small mute">${r.positions.join(", ")}</span>` },
  ];
  return html`<div class="card"><h3>${title} <span class="right">${rows.length}</span></h3>
    <${Table} cols=${cols} rows=${rows} sort=${{ k: "pa", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)}/></div>`;
}

// Your first XI in 1, 3 and 5 seasons (future.py): growth, decline from 31, positions still to learn counted as
// learned. It decides which position the B team and U18 play a talent in.
function Future() {
  const { data, error, loading } = useApi("future");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const hs = data.horizons;
  const cell = (c) => c ? html`<${PLink} p=${c}/> <span class="mute small">${c.age}</span> <b>${c.rating}</b>` : "–";
  return html`<div class="card" style="margin-bottom:14px"><h3>Projected first XI</h3>
      <div class="tbl-wrap"><table><thead><tr><th>Slot</th>${hs.map((h) => html`<th>${data.game_year + h} (+${h})</th>`)}</tr></thead>
        <tbody>${data.squads[String(hs[0])].map((c, i) => html`<tr><td><b>${c.slot}</b></td>${hs.map((h) => html`<td>${cell(data.squads[String(h)][i].start)}</td>`)}</tr>`)}</tbody></table></div>
      <p class="note">Every player of your club projected season by season (harness growth with regular games, decline from 31). One
        assignment per season picks the strongest XI; a position still to learn counts as learned after FM's one-off cut.</p></div>
    <div class="card"><h3>Retraining for that XI <span class="right small mute">${data.targets.length}</span></h3>
      ${data.targets.length ? html`<div class="tbl-wrap"><table><thead><tr><th>Player</th><th class="num">Age</th><th>Plays now</th><th>Learns</th><th>In the XI of</th></tr></thead>
        <tbody>${data.targets.map((t) => html`<tr><td class="name"><${PLink} p=${t}/></td><td class="num">${t.age}</td><td class="small mute">${t.positions.join(" ")}</td>
          <td><b>${t.slot}</b></td><td class="small">${t.horizons.map((h) => data.game_year + h).join(", ")}</td></tr>`)}</tbody></table></div>`
        : html`<div class="empty">No talent needs a new position for the projected XI.</div>`}
      <p class="note">Only where it makes the first eleven stronger. The B team and U18 line them up there (depth chart, saved lineups) so they learn it by playing.</p></div>`;
}

export function Depth() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("first");
  const [sel, setSel] = useState(null);
  const load = () => api("depth").then(setData, setError);
  useEffect(load, []);
  if (error) return html`<${Err} e=${error}/>`;
  if (!data) return html`<${Loading}/>`;
  const team = data.teams.find((t) => t.key === tab);
  const selTeam = sel && data.teams.find((t) => t.key === sel.team);
  const selSlot = selTeam && selTeam.slots[sel.index];
  const done = (d) => { setData(d); setSel(null); };
  const reset = () => confirm("Remove all your pins and go back to the proposal?") && api("depth/reset", {}).then(done);
  return html`
    <div class="toolbar"><${Seg} value=${tab} onChange=${(v) => { setTab(v); setSel(null); }}
        options=${[...data.teams.map((t) => [t.key, t.label]), ["future", "First XI in 1 / 3 / 5 seasons"], ["rest", `Not assigned (${data.unassigned.length})`]]}/>
      <span class="small mute">Formation ${data.formation.join(" ")} · one player per team</span>
      <button class="btn sm ghost" style="margin-left:auto" onClick=${reset}>Reset pins</button></div>
    ${tab === "future" ? html`<${Future}/>` : team ? html`<${TeamView} team=${team} sel=${sel} setSel=${setSel}/>` : html`
      <${Others} rows=${data.unassigned} title="Not in any team"/>
      ${data.excluded.length ? html`<div style="margin-top:14px"><${Others} rows=${data.excluded} title="Left out by you"/></div>` : null}`}
    ${selSlot ? html`<${Picker} team=${selTeam} slot=${selSlot} role=${sel.role} cell=${selSlot[sel.role]} onDone=${done} onClose=${() => setSel(null)}/>` : null}`;
}
