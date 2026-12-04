import { html, useState, useApi, Loading, Err, f1, date } from "../lib.js";
import { Pitch, MatchBar, Bench } from "./xi.js";

// Best XI for the nation's next senior match (server.national_xi): FM's call-up or every eligible player, today's
// condition / sharpness / morale and the match importance of that game.
export function NationalXI() {
  const [big, setBig] = useState("auto");
  const [pool, setPool] = useState("");
  const { data, error, loading } = useApi("national/xi?big=" + big + (pool ? "&pool=" + pool : ""), [big, pool]);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  if (data.error) return html`<div class="callout">${data.error}</div>`;
  const src = data.pool;
  return html`
    <${MatchBar} data=${data} big=${big} setBig=${setBig}/>
    <div class="toolbar" style="margin:0 0 12px">
      <span class="small mute">${data.nation} · team reputation ${data.reputation ?? "?"}</span>
      <span class="grow"></span>
      <label class="f">Pick from<select value=${src} onChange=${(e) => setPool(e.target.value)}>
        <option value="fm" disabled=${!data.called}>FM's call-up (${data.called})</option>
        <option value="all">Every eligible player</option></select></label></div>
    <div class="card"><h3>Match day <span class="right small mute">average rating <b>${f1(data.today.total)}</b></span></h3>
      <div class="xiwrap"><${Pitch} xi=${data.today.xi}/><${Bench} data=${data}
        note="A backup for every position of the formation first (the best keeper), then the best of the rest."/></div>
      <p class="note">${src === "fm" ? "From the players FM has called up for this window." : "From every player eligible for " + data.nation + " (capped for it, or a citizen without senior caps elsewhere)."}
        Rating in the slot (0–100) after position/foot penalties and match-day state (condition, sharpness and morale only where FM has
        computed them recently); hover a player for importance and alternatives.</p></div>
    <details class="card" style="margin-top:14px"><summary><b>If everyone were fresh</b> <span class="small mute">average rating ${f1(data.fresh.total)}</span></summary>
      <div style="max-width:560px;margin-top:10px"><${Pitch} xi=${data.fresh.xi}/></div></details>
    <div class="card" style="margin-top:14px"><h3>Fixtures</h3>
      <div class="tbl-wrap"><table><thead><tr><th>Date</th><th></th><th>Opponent</th><th>Competition</th><th class="num">Result</th></tr></thead>
        <tbody>${[...data.recent, ...data.upcoming].map((f) => html`<tr class=${f.score ? "mute-row" : ""}><td>${date(f.date)}</td><td class="small">${f.home ? "H" : "A"}</td>
          <td>${f.opponent}</td><td class="small">${f.competition}</td><td class="num">${f.score ? f.score.join(" – ") : "–"}</td></tr>`)}</tbody></table></div></div>`;
}
