import { html, useState, useApi, useStatus, teamLabel, Loading, Err, date } from "../lib.js";

const KEY = "fmc.friendlies.done";
const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } };

// Friendly dates for the B team and U18 until the season ends (server.friendlies_view / schedules.friendly_plan).
export function Friendlies() {
  const S = useStatus();
  const LABEL = { b: teamLabel(S, "b"), u18: teamLabel(S, "u18") };
  const { data, error, loading } = useApi("friendlies");
  const [done, setDone] = useState(load());
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const tick = (id) => { const n = { ...done, [id]: !done[id] }; setDone(n); try { localStorage.setItem(KEY, JSON.stringify(n)); } catch (e) {} };
  const team = (kind, t) => {
    const months = {};
    t.dates.forEach((d) => (months[d.date.slice(0, 7)] = months[d.date.slice(0, 7)] || []).push(d));
    return html`<div class="card"><h3>${LABEL[kind]} <span class="right">${t.dates.length} friendlies · ${t.growing_players} players still growing</span></h3>
      ${Object.entries(months).map(([m, ds]) => html`<div style="margin-bottom:8px"><b class="small">${m}</b>
        <span class="mute small"> — ${ds[0].month_fixtures} fixtures, ${ds[0].month_need} friendlies needed</span>
        ${ds.map((d) => { const id = kind + d.date; return html`<label class="small" style="display:block;margin-left:10px">
          <input type="checkbox" checked=${!!done[id]} onChange=${() => tick(id)}/> ${d.weekday} ${date(d.date)}</label>`; })}</div>`)}</div>`;
  };
  return html`<div class="grid g2">${Object.entries(data.teams).map(([k, t]) => team(k, t))}</div>
    <p class="note">Arrange these in FM (Schedule → Arrange friendly) and tick them off here. Each month: every player of the team's depth
      chart with growth to come needs ~7 full games for 125 match points (full development); the month's fixtures count, the rest are
      friendlies on days with no match within 2 days, at most 2 a week, Wednesday and Saturday first. FM stores the schedule only
      some months ahead, so later dates appear as the season goes on (season end ${date(data.season_end)}). After you arrange them,
      the weekly schedules and lineups take the new matches into account by themselves.</p>`;
}
