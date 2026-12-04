import { html, useState, useApi, Interest, Table, Loading, Err, MetaV, money, date, go } from "../lib.js";

function ListInFM() {
  const [st, setSt] = useState(null);
  const run = async (apply) => { setSt({ busy: true }); try { setSt(await fetch("/api/write/listing", { method: "POST", body: JSON.stringify({ apply }) }).then((x) => x.json())); } catch (e) { setSt({ error: String(e) }); } };
  if (!st) return html`<button class="btn" onClick=${() => run(false)}>List them in FM…</button>`;
  if (st.busy) return html`<span class="mute small">…</span>`;
  if (st.error) return html`<span class="neg small">${st.error}</span>`;
  if (st.changes) return html`<div class="small">${st.changes.filter((c) => c.transfer).length} to the transfer list, ${st.changes.filter((c) => c.loan).length} to the loan list:
    ${st.changes.map((c) => c.name + (c.transfer ? " (sale)" : " (loan)")).join(", ")}
    <div><button class="btn primary sm" onClick=${() => run(true)}>Write into FM</button></div></div>`;
  return html`<div class="small pos">${st.results.filter((r) => r.ok).length} listed${st.results.some((r) => !r.ok) ? html`, <span class="neg">${st.results.filter((r) => !r.ok).length} failed</span>` : ""}</div>`;
}

const name = (r) => html`${r.name}${r.loan_club ? html` <span class="tag" title=${"on loan at " + r.loan_club}>loan</span>` : null}${r.injured ? html` <span class="tag neg">inj</span>` : null}${r.youth_contract ? html` <span class="tag">youth</span>` : null}<${Interest} p=${r}/>`;
const base = [
  { k: "name", t: "Player", cls: "name", f: name },
  { k: "age", t: "Age", num: true },
  { k: "positions", t: "Pos", nosort: true, f: (r) => html`<span class="small mute">${r.positions.join(" ")}</span>` },
  { k: "now", t: "Now", num: true, f: (r) => html`<${MetaV} v=${r.now}/>` },
  { k: "peak", t: "Peak", num: true, f: (r) => html`<${MetaV} v=${r.peak}/>` },
];

// Players who add nothing: not in the depth chart, and not good enough there even at their peak (squadplan.py).
export function Sell() {
  const { data, error, loading } = useApi("squadplan");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const cols = [...base,
    { k: "team", t: "Where", f: (r) => html`<span class="small">${r.loan_club ? "on loan: " + r.loan_club : r.team || "–"}</span>` },
    { k: "value", t: "Value", num: true, f: (r) => (r.value_est ? html`<span title="FM's market value of the player (not your asking price)">${money(r.value_est)}</span>` : "–") },
    { k: "wage", t: "Wage", num: true, f: (r) => money(r.wage, true) },
    { k: "contract_expires", t: "Contract", f: (r) => html`${date(r.contract_expires)}${r.free_in != null ? html` <span class="tag amber" title="His contract ends within your renewal window: sell (or extend) him before he can leave on a free.">free in ${r.free_in} mo</span>` : null}` }];
  const soon = data.sell.filter((r) => r.free_in != null).length;
  return html`
    ${soon ? html`<div class="callout" style="margin-bottom:14px"><b>${soon} sell candidate${soon === 1 ? "" : "s"} can leave on a free</b> within your renewal
      window (tag "free in … mo"), ${data.sell.filter((r) => r.free_in != null && r.loan_club).length} of them out on loan:
      sell them this window or extend to keep their value.</div>` : null}
    <div class="card" style="margin-bottom:14px"><h3>Sell candidates <span class="right">${data.sell.length} · <${ListInFM}/></span></h3>
      <${Table} cols=${cols} rows=${data.sell} sort=${{ k: "value", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)}/>
      <p class="note">Not in the depth chart of any team, and neither today nor at his peak (including a slot he could still learn)
        better than the weakest starter or backup at one of his positions — first team, B team, and U18 for players up to 18.</p></div>
    <div class="card" style="margin-bottom:14px"><h3>Loan candidates <span class="right">${data.loan_out.length}</span></h3>
      <${Table} cols=${[...base, { k: "room", t: "Growth", num: true, f: (r) => html`<span class="pos">+${(r.room || 0).toFixed(1)}</span>` },
        { k: "listed", t: "Loan-listed", f: (r) => (r.listed ? "yes" : html`<span class="warn">no</span>`) }]} rows=${data.loan_out} onRow=${(r) => go("/player/" + r.uid)}/>
      <p class="note">18–22, still growing, no place in any of your three teams and not out on loan: they need minutes elsewhere.
        "List them in FM" (above) puts sell candidates on the transfer list and these on the loan list (a field in the contract; FM's
        news item and agent reaction are skipped).</p></div>
    <div class="card"><h3>Fading <span class="right">${data.fading.length}</span></h3>
      <${Table} cols=${[...base, { k: "depth", t: "Depth chart", nosort: true, f: (r) => html`<span class="small">${r.depth.join(" · ")}</span>` },
        { k: "value", t: "Value", num: true, f: (r) => (r.value_est ? html`<span title="FM's market value of the player (not your asking price)">${money(r.value_est)}</span>` : "–") }, { k: "contract_expires", t: "Contract", f: (r) => date(r.contract_expires) }]}
        rows=${data.fading} onRow=${(r) => go("/player/" + r.uid)}/>
      <p class="note">31 or older and only a backup: still useful today, but FM's decline starts at 31 — sell while he has value.</p></div>`;
}

// Players worth keeping whose contract ends within the next 18 months.
export function Renew() {
  const { data, error, loading } = useApi("squadplan");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const cols = [...base,
    { k: "contract_expires", t: "Contract ends", f: (r) => html`${date(r.contract_expires)} <span class="small ${r.months_left < 6 ? "neg" : "mute"}">${r.months_left} mo</span>` },
    { k: "wage", t: "Wage", num: true, f: (r) => money(r.wage, true) },
    { k: "why", t: "Why keep him", nosort: true, f: (r) => html`<span class="small">${r.why}</span>` }];
  const loanCols = [...base,
    { k: "loan_club", t: "On loan at", f: (r) => html`<span class="small">${r.loan_club}</span>` },
    { k: "match_points_last", t: "Pts last month", num: true, f: (r) => html`<span class=${(r.match_points_last || 0) < 80 ? "neg" : "warn"}>${r.match_points_last ?? "–"}</span>` },
    { k: "match_count_last", t: "Games", num: true }, { k: "match_points", t: "Pts this month", num: true }];
  const youthCols = [...base,
    { k: "dev_ceiling", t: "Ceiling", num: true }, { k: "cap_now", t: "Cap now", num: true },
    { k: "cap_after", t: "Cap after pro deal", num: true, f: (r) => r.cap_after == null ? "–" : html`<span class=${r.cap_after > r.cap_now ? "pos" : "neg"}>${r.cap_after}</span>` },
    { k: "advice", t: "Advice", nosort: true, f: (r) => html`<span class="small">${r.advice || "–"}</span>` }];
  return html`<div class="card" style="margin-bottom:14px"><h3>Contracts to renew <span class="right">${data.renew.length}</span></h3>
    <${Table} cols=${cols} rows=${data.renew} sort=${{ k: "contract_expires", dir: "asc" }} onRow=${(r) => go("/player/" + r.uid)}/>
    <p class="note">Contract ends within ${data.renew_months} months of ${date(data.game_date)} and he is a starter or first backup of the
      first team, or his peak would take such a place, or his market value is at least ${money(data.renew_value)}. Everyone else (B team, U18,
      second backups, loanees without that) is let go: sell him before his contract ends. "youth" = still on a youth contract: his first professional contract re-rolls FM's hidden growth ceiling.</p></div>
    <div class="card" style="margin-bottom:14px"><h3>Youth contracts: when to offer the first pro deal <span class="right">${data.youth.length}</span></h3>
      <${Table} cols=${youthCols} rows=${data.youth} onRow=${(r) => go("/player/" + r.uid)}/>
      <p class="note">FM re-rolls the hidden growth ceiling (1–5) when a player signs his first professional contract (ceiling.py, measured
        re-roll odds at your facilities). Low ceiling → sign him now; high ceiling → keep the youth contract as long as you can.</p></div>
    <div class="card"><h3>Loaned talents short of minutes <span class="right">${data.loans.length}</span></h3>
      <${Table} cols=${loanCols} rows=${data.loans} sort=${{ k: "match_points_last", dir: "asc" }} onRow=${(r) => go("/player/" + r.uid)}/>
      <p class="note">On loan, growth still to come, under 125 match points last development month (full growth needs 125, ~5 full games).
        Early in a season many leagues haven't started; judge from two months. Recall them yourself in FM.</p></div>`;
}

// Who sits in the wrong FM squad compared with the depth chart (squadplan.squad_moves).
export function Moves() {
  const { data, error, loading } = useApi("squadmoves");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const cols = [
    { k: "name", t: "Player", cls: "name", f: name },
    { k: "age", t: "Age", num: true },
    { k: "positions", t: "Pos", nosort: true, f: (r) => html`<span class="small mute">${r.positions.join(" ")}</span>` },
    { k: "now", t: "Now", num: true, f: (r) => html`<${MetaV} v=${r.now}/>` },
    { k: "fm", t: "In FM", nosort: true, f: (r) => html`<span class="small">${r.fm}</span>` },
    { k: "plan", t: "Depth chart", nosort: true, f: (r) => html`<span class="small mute">${r.plan.join(" · ") || "–"}</span>` },
    { k: "action", t: "To do", nosort: true, f: (r) => html`<b class="small">${r.action}</b>` },
  ];
  return html`
    ${data.have_b ? null : html`<p class="warn small">No B-team squad in the last read: read FM again (the B team's squad is read since this version).</p>`}
    <div class="card" style="margin-bottom:14px"><h3>Move in FM <span class="right">${data.move.length}</span></h3>
      <${Table} cols=${cols} rows=${data.move} sort=${{ k: "now", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)} empty="Everyone is in the squad the depth chart plans him for."/></div>
    <div class="card"><h3>Not in the depth chart <span class="right">${data.surplus.length}</span></h3>
      <${Table} cols=${cols} rows=${data.surplus} sort=${{ k: "now", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)} empty="Nobody."/></div>
    <p class="note">Compares FM's squads (first team, ${data.labels.u18}, ${data.labels.b}) with the depth chart. Each player is in one FM squad;
      the target is the team where the depth chart gives him his best role (a first-team second backup who starts for the B team
      goes to the B team and plays). Academy players outside the depth chart aren't listed. Competition registration isn't read yet.</p>`;
}
