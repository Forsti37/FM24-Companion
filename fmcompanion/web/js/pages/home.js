import { html, useApi, useStatus, money, date, f2, Loading, Err, MetaV, PLink, go } from "../lib.js";

export function Home() {
  const s = useStatus();
  const season = useApi("season");
  const inbox = useApi("inbox");
  const F = s.finances || {};
  if (!s.game_date) {
    const live = s.live || {};
    const out = live.last_output || "";
    const failed = /Traceback|Error|error|not found|failed/.test(out);
    return html`<div class="card"><h2>No data yet</h2>
      ${live.dumping ? html`<p>Reading the game… (about 30 s on a fast PC)</p>`
        : live.running ? html`<p>FM24 is running (game date ${live.ram_date}). The app reads the save automatically; you can also press <b>Read now</b> (top right).</p>`
        : html`<p>Start FM24 and load your save. The app reads it automatically, or press <b>Read now</b> (top right).</p>`}
      ${failed ? html`<div class="callout"><b>The last read failed.</b> The app supports FM24 <b>24.4.2 on Steam</b> only
        (other versions or the Game Pass / Epic builds have a different memory layout). Please report the text below.
        <pre class="out" style="max-height:260px;overflow:auto">${out.slice(-2500)}</pre></div>` : null}
      ${live.error && !live.running ? html`<p class="small mute">${live.error}</p>` : null}</div>`;
  }
  const nf = season.data && season.data.next_fixture;
  const alerts = inbox.data ? inbox.data.alerts.filter((a) => !a.seen) : [];
  const batches = inbox.data ? inbox.data.batches : [];
  const unseen = (b) => ["new", "transfers", "ca_jumps", "interest"].reduce((n, k) => n + (b[k] || []).filter((x) => !x.seen).length, 0);
  const issues = season.data ? season.data.training_check.filter((r) => r.issues.length) : [];
  const noClub = !s.own ? html`<div class="callout" style="margin-bottom:14px"><b>Your club wasn't found in the save.</b>
    ${s.players ? `${s.players.toLocaleString()} players were read, but none of them is yours. ` : "No players were read. "}
    The app needs a career save with one human manager employed by a club, on FM24 24.4.2 (Steam).
    ${(s.problems || []).length ? html`<div class="small" style="margin-top:6px">${s.problems.join(" · ")}</div>` : null}</div>` : null;
  return html`${noClub}
  <div class="grid g4" style="margin-bottom:14px">
    <div class="card stat"><span>Next match</span>${nf ? html`<b style="font-size:17px">${nf.home ? "vs" : "at"} ${nf.opponent}</b>
      <span>${date(nf.date)} · ${nf.competition}${nf.comp_rep ? " · reputation " + nf.comp_rep + "/200" : ""}</span>` : html`<b>–</b><span>no fixture read</span>`}</div>
    <div class="card stat"><span>Transfer budget</span><b>${money(F.transfer_budget_gbp)}</b><span>balance ${money(F.balance_gbp)}</span></div>
    <div class="card stat"><span>Wages</span><b>${money(F.wage_spend_gbp_week, true)}</b><span>of ${money(F.wage_budget_gbp_week, true)}</span></div>
    <div class="card stat"><span>Squad</span><b>${s.first_team}</b><span>first team · ${s.own} under contract</span></div>
  </div>
  <div class="grid g2">
    <div class="card"><h2>Potential alerts <a class="right" href="#/inbox?tab=alerts">open inbox →</a></h2>
      ${!s.alerts.enabled ? html`<div class="callout info">Alerts are off. Set your thresholds in <a href="#/settings">Settings</a>.</div>`
        : inbox.loading ? html`<${Loading}/>` : alerts.length ? html`<table><tbody>${alerts.slice(0, 8).map((a) => html`<tr class="click" onClick=${() => go("/player/" + a.uid)}>
          <td class="name"><${PLink} p=${a}/>${a.national || a.austrian ? html`<span class="tag">${(s.alerts && s.alerts.nation) || "nation"}</span>` : null}</td><td>${a.age}</td><td class="mute">${a.club}</td>
          <td>${a.position}</td><td class="num"><${MetaV} v=${a.peak}/></td></tr>`)}</tbody></table>`
        : html`<div class="empty">No new alerts.</div>`}
    </div>
    <div class="card"><h2>Changes since earlier reads <a class="right" href="#/inbox?tab=changes">open inbox →</a></h2>
      ${inbox.loading ? html`<${Loading}/>` : batches.length ? html`<div class="tbl-wrap"><table><tbody>${batches.slice(0, 6).map((b) => html`<tr>
        <td>${date(b.from)} → ${date(b.to)}</td><td class="num">${(b.transfers || []).length} transfers</td>
        <td class="num">${(b.ca_jumps || []).length} CA jumps</td><td class="num">${(b.interest || []).length} new interest</td><td class="num">${unseen(b) ? html`<span class="tag amber">${unseen(b)} unseen</span>` : html`<span class="tag green">seen</span>`}</td></tr>`)}</tbody></table></div>`
        : html`<div class="empty">Changes appear after the second read of your save.</div>`}
    </div>
    <div class="card"><h2>Training this week <a class="right" href="#/development">development →</a></h2>
      ${season.loading ? html`<${Loading}/>` : season.error ? html`<${Err} e=${season.error}/>` : html`
        ${season.data.week.days && season.data.week.days.length ? html`<div class="small">${season.data.week.name || "schedule"} · from ${date(season.data.week.monday)}</div>
          <div class="row small" style="margin-top:6px">${Object.entries(season.data.week.counts).map(([k, v]) => html`<span class="pill">${k} ×${v}</span>`)}</div>`
          : html`<div class="mute">Schedule not read.</div>`}
        <div style="margin-top:10px">${issues.length ? html`<span class="warn">${issues.length} growing players without the recommended Additional Focus.</span>`
          : html`<span class="pos">Individual focus set as recommended.</span>`}</div>`}
    </div>
    <div class="card"><h2>Data</h2>
      <div class="small">Game date <b>${date(s.game_date)}</b> · ${(s.players).toLocaleString()} players read · index ${s.indexed ? "ready" : html`<span class="warn">missing — run analyze in Settings</span>`}</div>
      <div class="small mute" style="margin-top:6px">Auto-read when the game date moves on: <b>${s.config.auto_dump ? "on" : "off"}</b>.
        Injuries come from FM; mark other unavailable players on the Squad page.</div>
    </div>
    ${s.board && s.board.length ? html`<div class="card"><h2>Board</h2>
      <table><thead><tr><th>Name</th><th>Job</th><th class="num" title="1–20; mapping of the bytes medium-confidence (docs/re/club-board.md)">Business</th>
        <th class="num">Interference</th><th class="num">Patience</th><th class="num">Resources</th></tr></thead>
      <tbody>${s.board.map((m) => html`<tr><td class="name">${m.name}</td><td class="small">${m.job}</td>
        ${["business", "interference", "patience", "resources"].map((k) => html`<td class="num">${(m.attrs || {})[k] ?? "–"}</td>`)}</tr>`)}</tbody></table>
      <p class="note">Chairman attributes as FM stores them (1–20). Which byte is which attribute is not verified against FM's UI yet.</p></div>` : null}
  </div>`;
}
