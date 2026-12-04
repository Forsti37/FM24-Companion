import { html, useState, useApi, Loading, Err, money, date, toast } from "../lib.js";

// Coaches: FM's own coaching and workload formulas (docs/re/coaches.md), the best assignment of today's staff and who
// would plausibly join and improve it (coaches.py). The assignment is written into FM only with Settings → Coach assignment on.
const LABEL = { strength: "Str", quickness: "Qui", gk_shot_stopping: "GK stop", gk_handling: "GK hand", defending: "Def",
  tackling: "Tackl", tactics: "Tact", ball_control: "Ball", attacking: "Att", shooting: "Shoot", set_pieces: "Set p." };

const list = (cats, all) => !cats.length ? "–" : cats.length === all.length ? "all" : cats.map((c) => LABEL[c]).join(", ");

function Cell({ now, best, lower }) {
  if (now === best) return html`<td>${now}</td>`;
  const good = lower ? best < now : best > now;
  return html`<td>${now} → <b class=${good ? "pos" : "neg"}>${best}</b></td>`;
}

function Team({ t, cats }) {
  const [all, setAll] = useState(false);
  const rows = t.coaches.filter((c) => all || c.changed);
  const changed = t.coaches.filter((c) => c.changed).length;
  return html`<div class="card" style="margin-bottom:14px"><h3>${t.name} <span class="right small mute">${changed} change${changed === 1 ? "" : "s"}</span></h3>
    <div class="tbl-wrap"><table><thead><tr><th></th>${cats.map((c) => html`<th title=${c}>${LABEL[c]}</th>`)}</tr></thead><tbody>
      <tr><td class="name">Coaching (now → proposed)</td>${cats.map((c, i) => html`<${Cell} now=${t.now.coaching[i]} best=${t.best.coaching[i]}/>`)}</tr>
      <tr><td class="name">Workload %</td>${cats.map((c, i) => html`<${Cell} now=${t.now.workload[i]} best=${t.best.workload[i]} lower=${true}/>`)}</tr>
      <tr><td class="name">Coaches</td>${cats.map((c, i) => html`<${Cell} now=${t.now.coaches[i]} best=${t.best.coaches[i]}/>`)}</tr>
      <tr><td class="name mute small">FM's stored coaching</td>${cats.map((c, i) => html`<td class="mute small">${(t.stored.coaching || [])[i] ?? "–"}</td>`)}</tr>
    </tbody></table></div>
    ${t.proof ? html`<p class="small mute">${t.proof.gap < 1e-6 ? "Proven optimal under this model."
      : `Proven: no assignment is more than ${t.proof.gap.toFixed(4)} rating points per season better (under this model).`}</p>` : null}
    ${t.idle ? html`<p class="small mute">FM currently computes no workload for this team, so only the coaching rating counts here.</p>` : null}
    ${changed ? null : html`<p class="small pos">Today's assignment is already the best one found.</p>`}
    <div class="tbl-wrap"><table><thead><tr><th>Coach</th><th>Today</th><th>Proposed</th></tr></thead><tbody>
      ${rows.map((c) => html`<tr><td class="name">${c.name}</td><td class="small">${list(c.now, cats)}</td>
        <td class="small"><b class=${c.changed ? "warn" : ""}>${list(c.new, cats)}</b></td></tr>`)}</tbody></table></div>
    <button class="btn sm ghost" onClick=${() => setAll(!all)}>${all ? "Only changes" : "All coaches"}</button></div>`;
}

const deltas = (cats, d, lower) => cats.map((c, i) => d[i] ? `${LABEL[c]} ${d[i] > 0 ? "+" : ""}${d[i]}` : null).filter(Boolean).join(", ");

function Recruit({ r, cats, scanDate }) {
  return html`${r.interest.source === "fm" ? null : html`<p class="warn">FM's own interest check did not run, so who would join is only a
      rule of thumb${r.interest.error ? ` (${r.interest.error})` : ""}. Press "Search staff" again once it is fixed.</p>`}
    <p class="small mute">${r.scanned.toLocaleString()} staff read on ${date(scanDate)}, ${r.considered} of the best ${r.interest.source === "fm" ? "interested" : "plausible"} joiners considered.
      Shopping list: each line is the coach who adds most on top of the lines above, however little. Check your club's staff limit in FM.</p>
    ${r.picks.length ? html`<div class="tbl-wrap"><table><thead><tr><th>#</th><th>Coach</th><th>Club</th><th>Would join</th><th>Wage now</th>
      <th title="rating points per season, whole squad">Gain</th><th>What changes (team: his categories · coaching · workload)</th></tr></thead><tbody>
      ${r.picks.map((c, n) => html`<tr><td>${n + 1}</td><td class="name">${c.name} <span class="mute small">${c.born ? c.born.slice(0, 4) : ""}</span></td>
        <td class="small">${c.club || "free"}</td><td class="small">${c.why}</td>
        <td class="small">${c.club ? money(c.wage_gbp_week, true) : "–"}</td><td><b>${c.gain.toFixed(4)}</b></td>
        <td class="small" style="white-space:normal">${c.teams.map((t) => html`<div><b>${t.team}</b>: ${list(t.categories, cats)}
          ${deltas(cats, t.coaching) ? html` · <span class="pos">${deltas(cats, t.coaching)}</span>` : null}
          ${deltas(cats, t.workload) ? html` · <span class="mute">workload ${deltas(cats, t.workload)}</span>` : null}</div>`)}</td></tr>`)}
    </tbody></table></div>` : html`<p>No willing coach adds anything on top of your staff.</p>`}
    <h4>With the whole list signed</h4>
    ${r.teams.map((t) => html`<details><summary class="small"><b>${t.team}</b>
        ${" "}coaching ${deltas(cats, t.coaching[1].map((v, i) => v - t.coaching[0][i])) || "unchanged"} ·
        workload ${deltas(cats, t.workload[1].map((v, i) => v - t.workload[0][i])) || "unchanged"} · assignment</summary>
      <div class="tbl-wrap"><table><tbody>${t.assignment.map((a) => html`<tr><td class="name">${a.name}</td><td class="small">${list(a.categories, cats)}</td></tr>`)}</tbody></table></div></details>`)}
    <h4>Better than your best, but not on the list</h4>
    ${r.long_shots.length ? html`<div class="tbl-wrap"><table><thead><tr><th>Coach</th><th>Club</th><th>Club rep.</th><th>Wage now</th><th>Contract</th><th>Beats your best in</th><th>Why not</th></tr></thead><tbody>
      ${r.long_shots.map((c) => html`<tr><td class="name">${c.name}</td><td class="small">${c.club || "free"}</td><td class="small">${c.club_rep || "–"}</td>
        <td class="small">${c.club ? money(c.wage_gbp_week, true) : "–"}</td><td class="small">${c.expires ? date(c.expires) : "–"}</td>
        <td class="small pos">${c.beats.map((x) => `${LABEL[x]} ${c.q[cats.indexOf(x)]}`).join(", ")}</td><td class="small">${c.why_not}</td></tr>`)}
    </tbody></table></div>` : html`<p class="small mute">Nobody in the database is better than your best in any category.</p>`}`;
}

export function Coaches() {
  const { data, error, loading, reload } = useApi("coaches");
  const [busy, setBusy] = useState(false);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  if (!data.teams.length) return html`<div class="empty">No coaching data in this read yet. Press "Read now".</div>`;
  const scan = async () => {
    setBusy(true);
    toast("Reading all staff from FM…");
    try { await fetch("/api/staffscan", { method: "POST", body: "{}" }).then((q) => q.json()); reload(); }
    catch (e) { toast("Staff search failed: " + e); }
    setBusy(false);
  };
  return html`
    ${data.teams.map((t) => html`<${Team} key=${t.name} t=${t} cats=${data.categories}/>`)}
    <div class="card"><h3>Coaches to sign <span class="right"><button class="btn sm primary" disabled=${busy} onClick=${scan}>${busy ? "Reading…" : "Search staff"}</button></span></h3>
      ${data.recruitment ? html`<${Recruit} r=${data.recruitment} cats=${data.categories} scanDate=${data.scan_date}/>`
        : html`<p class="mute">Press "Search staff" while FM is running.</p>`}
      <p class="note">Coach ratings, the spread penalty, workload and the weekly progress step are FM's own formulas. Whether a coach is interested is FM's own
        check (the staff search's "Interested" filter, run on a copy of the game's memory); the wage limit (today's wage + 15 % within your
        budget) is a rule of thumb, and the gain
        uses the fitted training model: treat it as a ranking, not a promise. Coaches are never signed for you; the assignment is written
        into FM only if Settings → Coach assignment is on.</p></div>`;
}
