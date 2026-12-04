import { html, useApi, Loading, Err, MetaV, PLink } from "../lib.js";

// National depth chart (server.national_squad): per slot of the national formation the starter, the backup and the
// third keeper, plus the one or two biggest talents for that position.
const POS = (slot) => { const s = slot.split(":")[0]; return s === "DCL" || s === "DCR" ? "DC" : s; };

function Cell({ c, kind }) {
  if (!c) return html`<td class="dcell"><span class="mute small">—</span></td>`;
  const v = kind === "talent" ? c.peak : c.rating;
  return html`<td class="dcell"><div class="drow"><span class="dname"><${PLink} p=${c}/></span><${MetaV} v=${v}/></div>
    <div class="dsub">${c.age} y · ${c.club || "no club"}${kind === "talent" ? html` · now ${c.now}` : null}${c.own ? html` <span class="tag">yours</span>` : null}</div></td>`;
}

export function NationalDepth() {
  const { data, error, loading } = useApi("national");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  if (data.error) return html`<div class="callout">${data.error}</div>`;
  const squad = data.squad || [];
  const seen = new Set();
  const rows = data.formation.map((slot, i) => {
    const at = (role) => squad.find((r) => r.index === i && r.role === role);
    const pos = POS(slot);
    const first = !seen.has(pos);
    seen.add(pos);
    const t = first ? (data.talents || []).filter((x) => x.position === pos) : [];
    return { slot, start: at("starter"), backup: at("backup"), third: at("3rd keeper"), t1: t[0], t2: t[1], gk: pos === "GK", first };
  });
  // the third keeper gets a row of his own under the goalkeeper instead of a mostly empty column
  const gk = rows.findIndex((r) => r.gk);
  if (gk >= 0 && rows[gk].third) rows.splice(gk + 1, 0, { slot: "GK", label: "3rd", start: rows[gk].third, extra: true });
  return html`<div class="card"><h3>${data.nation} <span class="right small mute">${data.formation.join(" ")}</span></h3>
    <div class="tbl-wrap"><table class="fixed depth"><thead><tr><th style="width:7%">Slot</th><th>Starter <span class="mute small">now</span></th>
      <th>Backup <span class="mute small">now</span></th>
      <th>Talent 1 <span class="mute small">peak</span></th><th>Talent 2 <span class="mute small">peak</span></th></tr></thead>
      <tbody>${rows.map((r) => r.extra ? html`<tr><td><b>${r.slot}</b><div class="tiny mute">${r.label}</div></td><${Cell} c=${r.start}/><td class="dcell"></td><td class="dcell"></td><td class="dcell"></td></tr>`
        : html`<tr><td><b>${r.slot}</b></td><${Cell} c=${r.start}/><${Cell} c=${r.backup}/>
        ${r.first ? html`<${Cell} c=${r.t1} kind="talent"/><${Cell} c=${r.t2} kind="talent"/>` : html`<td class="dcell mute small">same as above</td><td class="dcell"></td>`}</tr>`)}</tbody></table></div>
    <p class="note">Starter and backup per slot by today's rating there (familiarity 15+, injured players left out), third keeper for the
      goalkeeper; talents: per position the two eligible players up to ${data.talent_max_age} with the highest peak there, outside the squad.
      Formation: Settings → National formation (your club's when unset).</p></div>`;
}
