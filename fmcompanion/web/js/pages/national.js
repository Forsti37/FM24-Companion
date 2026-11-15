import { html, useState, useApi, Loading, Err, MetaV, PLink } from "../lib.js";

// National team squad in your club's formation (server.national_squad): starter + backup per slot, third keeper,
// and three all-rounders for tournaments.
export function National() {
  const [nation, setNation] = useState("");
  const [q, setQ] = useState("");
  const { data, error, loading } = useApi("national" + (q ? "?nation=" + encodeURIComponent(q) : ""), [q]);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const form = html`<form class="toolbar" onSubmit=${(e) => { e.preventDefault(); setQ(nation.trim()); }}>
    <label class="f">Nation<input style="width:160px" value=${nation} placeholder=${data.nation || "e.g. Austria"} onInput=${(e) => setNation(e.target.value)}/></label>
    <button class="btn" type="submit">Show</button>
    <span class="small mute" style="margin-left:auto">${data.candidates || 0} candidates</span></form>`;
  if (data.error) return html`${form}<div class="callout">${data.error}</div>`;
  const squad = data.squad || [];
  const n23 = squad.length;
  return html`${form}
    <div class="card" style="margin-bottom:14px"><h3>${data.nation}: squad of ${n23} <span class="right small mute">your club's formation</span></h3>
      <div class="tbl-wrap"><table><thead><tr><th>Slot</th><th>Role</th><th>Player</th><th class="num">Age</th><th>Club</th><th>Pos</th><th class="num">Rating</th></tr></thead>
        <tbody>${squad.map((r) => html`<tr class=${r.role === "starter" ? "" : "mute-row"}>
          <td><b>${r.slot}</b></td><td class="small">${r.role}</td>
          <td class="name"><${PLink} p=${r}/>${r.own ? html` <span class="tag">yours</span>` : null}</td>
          <td class="num">${r.age}</td><td class="small">${r.club || "–"}</td><td class="small mute">${r.positions.join(" ")}</td>
          <td class="num"><${MetaV} v=${r.rating}/></td></tr>`)}</tbody></table></div></div>
    <div class="card" style="margin-bottom:14px"><h3>Tournaments: + 3 all-rounders <span class="right small mute">${(data.allrounders || []).length} options</span></h3>
      ${(data.allrounders || []).length ? html`<div class="tbl-wrap"><table><thead><tr><th></th><th>Player</th><th class="num">Age</th><th>Club</th><th>Covers (rating there)</th></tr></thead>
        <tbody>${data.allrounders.map((r, i) => html`<tr class=${i < 3 ? "" : "mute-row"}><td class="small">${i < 3 ? html`<b>pick</b>` : "option"}</td>
          <td class="name"><${PLink} p=${r}/>${r.own ? html` <span class="tag">yours</span>` : null}</td><td class="num">${r.age}</td><td class="small">${r.club || "–"}</td>
          <td class="small">${Object.entries(r.covers).map(([p, v]) => html`<span class="pill">${p} ${(+v).toFixed(1)}</span> `)}</td></tr>`)}</tbody></table></div>`
        : html`<div class="empty">Nobody outside the squad covers two positions at backup level.</div>`}
    </div>
    <div class="card" style="margin-bottom:14px"><h3>Retrain your players for the national team <span class="right small mute">${(data.retrain || []).length}</span></h3>
      ${(data.retrain || []).length ? html`<div class="tbl-wrap"><table><thead><tr><th>Player</th><th class="num">Age</th><th>Plays</th><th>Retrain to</th><th class="num">Fam.</th><th class="num">Once learned</th><th class="num">Peak there</th><th>Why</th><th class="num" title="matches in the new position to learn it (age-based)">Matches</th></tr></thead>
        <tbody>${data.retrain.map((r) => html`<tr><td class="name"><${PLink} p=${r}/>${r.in_squad ? html` <span class="tag">in squad</span>` : null}</td>
          <td class="num">${r.age}</td><td class="small mute">${r.positions.join(" ")}</td><td><b>${r.target}</b></td><td class="num">${r.familiarity}</td>
          <td class="num"><${MetaV} v=${r.now}/></td><td class="num"><${MetaV} v=${r.peak}/></td><td class="small">${r.why}</td><td class="num">${r.learn_matches}</td></tr>`)}</tbody></table></div>`
        : html`<div class="empty">None of your eligible players would make the squad in a new position.</div>`}
    </div>
    <div class="card"><h3>Talents <span class="right small mute">up to ${data.talent_max_age}, outside the squad</span></h3>
      ${(data.talents || []).length ? html`<div class="tbl-wrap"><table><thead><tr><th>Pos</th><th>Player</th><th class="num">Age</th><th>Club</th><th>Positions</th><th class="num">Now</th><th class="num">Peak</th></tr></thead>
        <tbody>${data.talents.map((r, i) => html`<tr><td>${i === 0 || data.talents[i - 1].position !== r.position ? html`<b>${r.position}</b>` : ""}</td>
          <td class="name"><${PLink} p=${r}/>${r.own ? html` <span class="tag">yours</span>` : null}</td><td class="num">${r.age}</td><td class="small">${r.club || "–"}</td>
          <td class="small mute">${r.positions.join(" ")}</td><td class="num"><${MetaV} v=${r.now}/></td><td class="num"><b><${MetaV} v=${r.peak}/></b></td></tr>`)}</tbody></table></div>`
        : html`<div class="empty">No talents found.</div>`}
      <p class="note">Starter and backup per slot of your formation (ratings today in that slot, familiarity 15+, weak foot included; injured
        players left out), plus a third keeper: 23. All-rounders are the players outside the 23 who are within 5 points of the backup in the
        most positions of your formation (the first three are the picks, the rest options). Talents: per position the two
        eligible players up to that age with the highest peak there (familiarity 15+).</p></div>`;
}
