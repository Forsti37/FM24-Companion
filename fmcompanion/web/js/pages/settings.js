import { html, useState, useApi, useStatus, api, refreshStatus, toast, f2 } from "../lib.js";

const num = (v) => (v === "" || v == null ? null : +v);
const asText = (o) => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, v == null ? "" : String(v)]));
const asNums = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== "" && v != null).map(([k, v]) => [k, +v]));

function Thresholds({ positions, all, aut, setAll, setAut, peaks, nation }) {
  const [fill, setFill] = useState({ all: "", aut: "" });
  const f1_ = (v) => (v == null ? "–" : (+v).toFixed(1));
  const hint = (o) => (o ? html`<span class="small mute">${f1_(o["0.99"])} · ${f1_(o["0.999"])} · ${f1_(o["0.9999"])}</span>` : html`<span class="small mute">–</span>`);
  return html`<div class="tbl-wrap" style="margin-top:10px"><table>
    <thead><tr><th>Position</th><th>Threshold</th><th title="peak reached by the top 1% · 0.1% · 0.01% of players whose best position this is">Top 1% · 0.1% · 0.01%</th>
      <th>${nation || "Your nation"}</th><th>Top 1% · 0.1% · 0.01% (${nation || "nation"})</th></tr></thead>
    <tbody>
      <tr><td class="mute small">all positions</td>
        <td><div class="row"><input style="width:64px" value=${fill.all} onInput=${(e) => setFill({ ...fill, all: e.target.value })}/>
          <button class="btn sm" onClick=${() => setAll(Object.fromEntries(positions.map((p) => [p, fill.all])))}>apply</button></div></td><td></td>
        <td><div class="row"><input style="width:64px" value=${fill.aut} onInput=${(e) => setFill({ ...fill, aut: e.target.value })}/>
          <button class="btn sm" onClick=${() => setAut(Object.fromEntries(positions.map((p) => [p, fill.aut])))}>apply</button></div></td><td></td></tr>
      ${positions.map((p) => html`<tr><td><b>${p}</b></td>
        <td><input style="width:64px" value=${all[p] ?? ""} onInput=${(e) => setAll({ ...all, [p]: e.target.value })} placeholder="off"/></td>
        <td>${hint(peaks && peaks.all[p])}</td>
        <td><input style="width:64px" value=${aut[p] ?? ""} onInput=${(e) => setAut({ ...aut, [p]: e.target.value })} placeholder="= left"/></td>
        <td>${hint(peaks && (peaks.nation || {})[p])}</td></tr>`)}
    </tbody></table></div>`;
}

// How the app decides (settings.DEFAULTS["rules"]): lineups, sell candidates, youth list, national team.
function Rules({ rules }) {
  const [r, setR] = useState(JSON.parse(JSON.stringify(rules || {})));
  const set = (path, v) => { const n = JSON.parse(JSON.stringify(r)); const ks = path.split("."); let o = n;
    ks.slice(0, -1).forEach((k) => { o[k] = o[k] || {}; o = o[k]; }); o[ks[ks.length - 1]] = v; setR(n); };
  const num = (v) => (v === "" ? null : +v);
  const save = async () => {
    const out = JSON.parse(JSON.stringify(r));
    for (const k of ["selection_bench", "retrain_margin", "national_talent_max_age", "national_allround_margin", "rest_days", "sharpness_min", "top_talent_points", "loan_points",
      "min_pro_age", "call_ups", "sub_win_chance", "future_talent_max_age", "low_r_ratio"]) if (k in out) out[k] = num(out[k]);
    if (out.bench_size) for (const k of Object.keys(out.bench_size)) out.bench_size[k] = num(out.bench_size[k]);
    for (const t of ["b", "u18"]) out.need_weight[t] = num(out.need_weight[t]);
    await api("config", { rules: out }); await refreshStatus(); toast("Rules saved.");
  };
  const field = (label, path, v, title, w = 70) => html`<label class="f" title=${title}>${label}<input style=${`width:${w}px`} value=${v ?? ""} onInput=${(e) => set(path, e.target.value)}/></label>`;
  return html`<div class="card" style="grid-column:1 / -1"><h3>Rules</h3>
    <p class="small mute">How the app decides. The defaults follow the measurements; change them to the way you play.</p>
    <div class="row" style="flex-wrap:wrap;gap:12px">
      ${field("B team plays to win in", "win_competitions.b", r.win_competitions?.b, "* = every competitive match, empty = never, else parts of competition names, comma-separated", 160)}
      ${field("U18 plays to win in", "win_competitions.u18", r.win_competitions?.u18, "* = every competitive match, empty = never, else parts of competition names, comma-separated", 160)}
      ${field("Minutes weight B team", "need_weight.b", r.need_weight?.b, "league points a player short of match points is worth in the B team lineup (development matches)")}
      ${field("Minutes weight U18", "need_weight.u18", r.need_weight?.u18, "the same for the U18 lineup")}
      ${field("Substitutes in lineups", "selection_bench", r.selection_bench, "how many substitutes the app writes into a saved lineup")}
      ${field("Match points: top talents", "top_talent_points", r.top_talent_points, "match points a month your top talents aim for (150 = band 6, up to ~0.2 CA a month more than 125); the others aim for 125")}
      ${field("Loan below (points)", "loan_points", r.loan_points, "a player still growing who got fewer match points than this last month (top talents: fewer than 125) and starts nowhere goes on the loan list")}
      ${["first", "b", "u18"].map((t) => html`<label class="switch" title="The app builds the whole training week (match readiness first) instead of only adjusting the week FM has set"><input type="checkbox" checked=${!!(r.own_schedule || {})[t]} onChange=${(e) => set("own_schedule." + t, e.target.checked)}/>Own week plan: ${t === "first" ? "first team" : t === "b" ? "B team" : "U18"}</label>`)}
      ${field("Rest before a competitive match (days)", "rest_days", r.rest_days, "a development match this many days or fewer before a competitive one: the competitive XI sits it out")}
      ${field("Min. sharpness (%)", "sharpness_min", r.sharpness_min, "a competitive starter below this sharpness starts the development match before it instead")}
    </div>
    <h4 style="margin:14px 0 6px">Match day and planning</h4>
    <div class="row" style="flex-wrap:wrap;gap:12px">
      ${field("Bench: league", "bench_size.default", r.bench_size?.default, "substitutes allowed in a match (Best XI bench); every competition not listed next")}
      ${field("Bench: Champions League", "bench_size.Champions League", r.bench_size?.["Champions League"], "substitutes allowed in competitions whose name contains 'Champions League'")}
      ${field("Talent call-ups", "call_ups", r.call_ups, "Best XI: how many top talents of the B team / U18 the bench may suggest")}
      ${field("Bring talents on from win chance (%)", "sub_win_chance", r.sub_win_chance, "Best XI: below this win chance a talent comes on only once the match is decided")}
      ${field("Projected seasons", "future_horizons", r.future_horizons, "seasons ahead the first XI is projected for, comma-separated (e.g. 1,3,5); the B team and U18 line talents up where those XIs need them", 90)}
      ${field("Target slots up to age", "future_talent_max_age", r.future_talent_max_age, "talents up to this age get a target slot from the projected XI")}
      ${field("Low r below share", "low_r_ratio", r.low_r_ratio, "a player whose best games give less than this share of his teammates' match points is flagged 'low r'")}
      ${field("Pro contract from age", "min_pro_age", r.min_pro_age, "youngest age for a professional contract in your country (Austria, England: 17)")}
    </div>
    <h4 style="margin:14px 0 6px">Selling, youth list and national team</h4>
    <div class="row" style="flex-wrap:wrap;gap:12px">
      <label class="f" title="The weakest player the depth chart holds is counted at today's rating, the mean of today and his own peak, or his peak. Higher = more sell candidates.">Sell rule
        <select onChange=${(e) => set("sell_rule", e.target.value)}>${["today", "mean", "peak"].map((v) => html`<option value=${v} selected=${r.sell_rule === v}>${v}</option>`)}</select></label>
      <label class="switch" title="Players of your alert nation (Alerts → Nation) use the milder rule 'today'"><input type="checkbox" checked=${r.nation_mild_sell !== false} onChange=${(e) => set("nation_mild_sell", e.target.checked)}/>Milder sell rule for your nation</label>
      ${field("Retrain margin", "retrain_margin", r.retrain_margin, "alerts and youth list: a position a youngster would still have to learn must clear its threshold by this many rating points")}
      ${field("National talents up to age", "national_talent_max_age", r.national_talent_max_age, "National team page: talents up to this age")}
      ${field("All-rounder margin", "national_allround_margin", r.national_allround_margin, "National team page: within this many rating points of the backup in two positions")}
    </div>
    <div class="row" style="margin-top:10px"><button class="btn primary" onClick=${save}>Save rules</button></div></div>`;
}

const FEATURES = [
  ["focus", "Additional Focus", "sets each growing player's best individual focus after every read"],
  ["schedules", "Weekly schedules", "adjusts the team schedules of all three teams (Attacking sessions, Routines → Recovery)"],
  ["selections", "Lineups", "fills the saved team selections below for the first team, B team and U18"],
  ["shortlists", "Shortlists", "refills the three shortlists below (youth, upgrades, bargains)"],
  ["listing", "Transfer / loan list", "puts sell candidates on the transfer list and loan candidates on the loan list"],
  ["coaches", "Coach assignment", "gives your coaches the training categories proposed on the Coaches page"],
];
const NAMES = [["shortlist_youth", "Shortlist: youth"], ["shortlist_upgrades", "Shortlist: upgrades"], ["shortlist_bargains", "Shortlist: bargains"],
  ["selection_first", "Selection: first team"], ["selection_b", "Selection: B team"], ["selection_u18", "Selection: U18"]];
const THRESH = [["loan_min_age", "Loan candidates from age"], ["loan_max_age", "Loan candidates up to age"], ["expiring_months", "Bargains: contract ends within (months)"], ["bargain_budget_pct", "Bargains: price at most % of transfer budget"],
  ["renew_months", "Renewals due within (months)"], ["renew_value", "Renew anyone worth at least (market value)"], ["big_talent_gain", "First-team player may play for the B team below his peak by (rating points)"],
  ["friendlies_per_week", "Friendlies per week at most"]];
const WARNING = "This feature writes into the running Football Manager 24 (single-player only). Writing into a game's memory is not " +
  "covered by SEGA's EULA and can corrupt a career in rare cases: keep a backup save. Every write is logged (Settings → write log). Switch it on?";

function Automation({ cfg }) {
  const [a, setA] = useState({ ...(cfg.automation || {}) });
  const [n, setN] = useState({ ...(cfg.names || {}) });
  const [l, setL] = useState({ ...(cfg.team_labels || {}) });
  const [t, setT] = useState({ ...(cfg.thresholds || {}) });
  const [sn, setSn] = useState({ ...(cfg.snapshots || {}) });
  const flip = (k) => { if (!a[k] && !confirm(WARNING)) return; setA({ ...a, [k]: !a[k] }); };
  const save = async () => {
    const th = { ...t }; THRESH.forEach(([k]) => { th[k] = +th[k]; });
    th.attacking_sessions = Object.fromEntries(Object.entries(t.attacking_sessions || {}).map(([k, v]) => [k, +v]));
    await api("config", { automation: a, names: n, team_labels: l, thresholds: th,
      snapshots: { keep_recent: +sn.keep_recent, keep_monthly: !!sn.keep_monthly } });
    await refreshStatus(); toast("Saved.");
  };
  return html`<div class="card" style="grid-column:1 / -1"><h3>Writing into FM <span class="right"><button class="btn primary" onClick=${save}>Save</button></span></h3>
    <p class="small mute">Everything here is off by default: the app only reads. Each switch writes into the running game after every read.</p>
    ${FEATURES.map(([k, label, what]) => html`<label class="row small" style="margin:4px 0"><input type="checkbox" checked=${!!a[k]} onChange=${() => flip(k)}/>
      <b>${label}</b> <span class="mute">— ${what}</span></label>`)}
    <div class="grid g3" style="margin-top:12px">
      <div><h4 class="small">Names in FM</h4>${NAMES.map(([k, label]) => html`<label class="f small">${label}
        <input value=${n[k] || ""} onInput=${(e) => setN({ ...n, [k]: e.target.value })}/></label>`)}
        <p class="note">Create each list / selection once in FM under this name; the app only refills it. Fill a new shortlist with
          placeholder players: it holds at most as many as you put in.</p></div>
      <div><h4 class="small">Team labels</h4>${["first", "b", "u18"].map((k) => html`<label class="f small">${{ first: "First team", b: "B team", u18: "U18" }[k]}
        <input value=${l[k] || ""} onInput=${(e) => setL({ ...l, [k]: e.target.value })}/></label>`)}
        <h4 class="small" style="margin-top:10px">Attacking sessions a week</h4>${["first", "b", "u18"].map((k) => html`<label class="f small">${l[k] || k}
        <input type="number" min="0" max="7" value=${(t.attacking_sessions || {})[k] ?? ""} onInput=${(e) => setT({ ...t, attacking_sessions: { ...(t.attacking_sessions || {}), [k]: e.target.value } })}/></label>`)}</div>
      <div><h4 class="small">Thresholds</h4>${THRESH.map(([k, label]) => html`<label class="f small">${label}
        <input type="number" value=${t[k] ?? ""} onInput=${(e) => setT({ ...t, [k]: e.target.value })}/></label>`)}
        <h4 class="small" style="margin-top:10px">Stored reads</h4>
        <label class="f small">Keep the last <input type="number" min="2" value=${sn.keep_recent ?? 30} onInput=${(e) => setSn({ ...sn, keep_recent: e.target.value })}/></label>
        <label class="row small"><input type="checkbox" checked=${sn.keep_monthly !== false} onChange=${() => setSn({ ...sn, keep_monthly: !(sn.keep_monthly !== false) })}/> plus the first read of every month</label></div>
    </div></div>`;
}

function WriteLog() {
  const log = useApi("writelog");
  const build = useApi("build");
  const [all, setAll] = useState(false);
  const rows = (log.data || []).slice(0, all ? 300 : 20);
  return html`<div class="card" style="grid-column:1 / -1"><h3>Write log <span class="right small">
      ${build.data && build.data.sha256 ? html`fm.exe ${build.data.sha256} — ${build.data.supported ? html`<span class="pos">${build.data.label}</span>` : html`<span class="neg">unsupported build: writing disabled</span>`}` : null}</span></h3>
    ${log.loading ? html`<span class="mute small">…</span>` : !rows.length ? html`<div class="mute small">Nothing written yet.</div>` : html`
      <table><thead><tr><th>When</th><th>What</th><th>Old</th><th>New</th><th>Checked</th></tr></thead>
        <tbody>${rows.map((r) => html`<tr><td class="small">${r.t}</td><td class="small">${r.what}</td><td class="small mute">${r.old}</td><td class="small">${r.new}</td>
          <td class=${r.verified ? "pos small" : "neg small"}>${r.verified ? "read back" : "mismatch"}</td></tr>`)}</tbody></table>
      ${(log.data || []).length > 20 ? html`<button class="btn sm" onClick=${() => setAll(!all)}>${all ? "Less" : "Show " + Math.min(300, log.data.length)}</button>` : null}`}
    <p class="note">Every value the app wrote into FM, with the value it replaced (data/write_log.jsonl). Writing only runs on the FM build the
      offsets were made for.</p></div>`;
}

const GROUPS = [["CB", "Centre-backs"], ["FB", "Full/wing-backs"], ["CM", "Midfield"], ["W", "Wide"], ["ST", "Strikers"], ["GK", "Goalkeepers"]];

// Meta = the harness fit times your factor per position group and attribute (research.user_factor).
function MetaWeights() {
  const r = useApi("metaweights");
  const [u, setU] = useState(null);
  const [busy, setBusy] = useState(false);
  if (r.loading || !r.data) return html`<div class="card" style="grid-column:1 / -1"><h3>Meta weights</h3><span class="mute small">…</span></div>`;
  const user = u || r.data.user || {};
  const set = (g, a, v) => setU({ ...user, [g]: { ...(user[g] || {}), [a]: v } });
  const clean = () => Object.fromEntries(Object.entries(user).map(([g, d]) => [g, Object.fromEntries(Object.entries(d)
    .filter(([, v]) => v !== "" && +v !== 1).map(([a, v]) => [a, +v]))]).filter(([, d]) => Object.keys(d).length));
  const save = async (w) => { setBusy(true); try { await api("config", { meta_weights: w }); await api("analyze", {}); await refreshStatus(); toast("Meta recomputed."); } finally { setBusy(false); } };
  const attrs = [...new Set(Object.values(r.data.fit).flatMap((d) => Object.keys(d)))].sort();
  return html`<div class="card" style="grid-column:1 / -1"><h3>Meta weights <span class="right">
      <button class="btn" disabled=${busy} onClick=${() => { setU({}); save({}); }}>Reset to the harness fit</button>
      <button class="btn primary" disabled=${busy} onClick=${() => save(clean())}>${busy ? "Recomputing…" : "Save and recompute"}</button></span></h3>
    <p class="small mute">Each cell is a factor on the harness-fitted weight (shown small): 1 = the fit, 0 = ignore the attribute, 2 = twice as
      important. Saving rebuilds every rating (takes ~30 s).</p>
    <div class="tbl-wrap"><table class="fixed"><thead><tr><th style="width:16%">Attribute</th>${GROUPS.map(([g, l]) => html`<th>${l}</th>`)}</tr></thead>
      <tbody>${attrs.map((a) => html`<tr><td class="small">${a.replace(/_/g, " ")}</td>${GROUPS.map(([g]) => {
        const fit = (r.data.fit[g] || {})[a];
        return html`<td>${fit == null ? html`<span class="mute">–</span>` : html`<input style="width:52px" value=${(user[g] || {})[a] ?? ""} placeholder="1"
          onInput=${(e) => set(g, a, e.target.value)}/> <span class="mute small">${fit}</span>`}</td>`; })}</tr>`)}</tbody></table></div></div>`;
}

export function Settings() {
  const s = useStatus();
  const cfg = s.config;
  const peaks = useApi("peaks");
  const [club, setClub] = useState(cfg.club || "");
  const [form, setForm] = useState(cfg.formation.join(" "));
  const [natForm, setNatForm] = useState((cfg.national_formation || []).join(" "));
  const [lay, setLay] = useState((cfg.selection_layout || []).join(" "));
  const [al, setAl] = useState({ enabled: !!s.alerts.enabled, max_age: s.alerts.max_age ?? "", toast: s.alerts.toast !== false, nation: s.alerts.nation || "" });
  const [thrAll, setThrAll] = useState(asText(s.alerts.thresholds));
  const [thrAut, setThrAut] = useState(asText(s.alerts.thresholds_nation || s.alerts.thresholds_austria));
  const [auto, setAuto] = useState(cfg.auto_dump !== false);
  const [jump, setJump] = useState(cfg.ca_jump ?? 3);
  const [learnAge, setLearnAge] = useState(cfg.retrain_max_age ?? 21);
  const [cur, setCur] = useState(cfg.currency || { symbol: "€", rate: 1.195 });
  const [harness, setHarness] = useState(cfg.fm24ctl || "");
  const [out, setOut] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (body, msg = "Saved.") => { await api("config", body); await refreshStatus(); toast(msg); };
  const saveAlerts = () => save({ alerts: { ...al, max_age: num(al.max_age), thresholds: asNums(thrAll), nation: (al.nation || "").trim(), thresholds_nation: asNums(thrAut) } },
    "Alert settings saved. Press 'Re-check alerts' to apply them to the current data.");
  const run = async (path, label) => {
    setBusy(true); setOut(label + "…");
    try { const r = await api(path, {}); setOut(r.output || ""); await refreshStatus(); toast(label + " done."); }
    catch (e) { setOut(String(e.message)); }
    setBusy(false);
  };
  return html`<div class="grid g2">
    <${Automation} cfg=${cfg}/>
    <${Rules} rules=${s.rules}/>
    <${MetaWeights}/>
    <${WriteLog}/>
    <div class="card" style="grid-column:1 / -1"><h3>Potential alerts</h3>
      <p class="small mute">An alert (and a Windows notification) fires when a player's projected peak Meta in one of his natural positions reaches that
        position's threshold. Empty = no alerts for that position. Players of the nation you set (first nationality, or second up to age 21; e.g. the national team you coach) use their own value where you set one.
        Ratings are 0–100 per position (100 = the best player FM allows there); the hints show what the top 1 % / 0.1 % / 0.01 % reach.</p>
      <div class="row">
        <label class="switch"><input type="checkbox" checked=${al.enabled} onChange=${(e) => setAl({ ...al, enabled: e.target.checked })}/>Alerts on</label>
        <label class="f">Max age<input style="width:70px" value=${al.max_age} onInput=${(e) => setAl({ ...al, max_age: e.target.value })} placeholder="any"/></label>
        <label class="switch"><input type="checkbox" checked=${al.toast} onChange=${(e) => setAl({ ...al, toast: e.target.checked })}/>Windows notification</label>
        <label class="f" title="Players of this nation (as FM names it, e.g. Austria) get their own thresholds">Nation<input style="width:120px" value=${al.nation} onInput=${(e) => setAl({ ...al, nation: e.target.value })} placeholder="none"/></label>
        <div class="grow"></div>
        <button class="btn primary" onClick=${saveAlerts}>Save</button>
        <button class="btn" disabled=${busy} onClick=${() => run("analyze", "Re-check alerts")}>Re-check alerts on current data</button>
      </div>
      <${Thresholds} positions=${s.positions} all=${thrAll} aut=${thrAut} setAll=${setThrAll} setAut=${setThrAut} peaks=${peaks.data} nation=${al.nation}/>
    </div>

    <div class="card"><h3>Reading the game</h3>
      <label class="switch"><input type="checkbox" checked=${auto} onChange=${(e) => { setAuto(e.target.checked); save({ auto_dump: e.target.checked }); }}/>
        Read automatically when the in-game date moves on</label>
      <p class="small mute">The app checks FM24's date once a minute (read-only). After the date has stayed put for a minute it reads everything (1–2 min).
        Changes between reads stay in the Inbox until you mark them seen.</p>
      <div class="row"><label class="f">A CA rise counts as a change from<input style="width:70px" value=${jump} onInput=${(e) => setJump(e.target.value)}/></label>
        <button class="btn" style="align-self:end" onClick=${() => save({ ca_jump: +jump })}>Save</button></div>
      <div class="row"><label class="f" title="Transfer ranking and depth-chart talents rate a slot he isn't natural in as learned (after FM's one-off retraining cut)">Count a position as learnable up to age<input style="width:70px" value=${learnAge} onInput=${(e) => setLearnAge(e.target.value)}/></label>
        <button class="btn" style="align-self:end" onClick=${() => save({ retrain_max_age: +learnAge })}>Save</button></div>
      <div class="row" style="margin-top:12px"><button class="btn primary" disabled=${busy} onClick=${() => run("dump", "Read FM24")}>Read FM24 now</button></div>
      ${out ? html`<details style="margin-top:10px" open><summary>Output</summary><pre class="out">${out}</pre></details>` : null}
    </div>

    <div class="card"><h3>Formation</h3>
      <p class="small mute">11 slots of your tactic. DCL/DCR for a back three; AML:W / AMR:W for winger roles (main foot side matters).</p>
      <div class="row"><select onChange=${(e) => e.target.value && setForm(s.formations[e.target.value].join(" "))}>
        <option value="">preset…</option>${Object.keys(s.formations).map((k) => html`<option>${k}</option>`)}</select>
        <input class="grow" value=${form} onInput=${(e) => setForm(e.target.value)}/>
        <button class="btn primary" onClick=${() => save({ formation: form.trim().split(/\s+/) })}>Save</button></div>
      <p class="small mute" style="margin-top:12px">National formation (national team pages): 11 slots, empty = your club's formation.</p>
      <div class="row"><select onChange=${(e) => e.target.value && setNatForm(s.formations[e.target.value].join(" "))}>
        <option value="">preset…</option>${Object.keys(s.formations).map((k) => html`<option>${k}</option>`)}</select>
        <input class="grow" value=${natForm} placeholder=${cfg.formation.join(" ")} onInput=${(e) => setNatForm(e.target.value)}/>
        <button class="btn" onClick=${() => save({ national_formation: natForm.trim() ? natForm.trim().split(/\s+/) : [] })}>Save</button></div>
      <p class="small mute" style="margin-top:12px">FM's own order of these 11 slots in a saved team selection (the lineups the app writes).
        Load an app lineup in FM and list the positions in the order the app's plan names them, or read them off FM's
        selection: same slots as the formation, e.g. <code>GK WBR DCR DCL WBL AMR DM DM AML ST DC</code>. Empty = guess.</p>
      <div class="row"><input class="grow" value=${lay} onInput=${(e) => setLay(e.target.value)} placeholder="slot order in FM"/>
        <button class="btn" onClick=${() => save({ selection_layout: lay.trim() ? lay.trim().split(/\s+/) : [] })}>Save</button></div>
    </div>

    <div class="card"><h3>Display & club</h3>
      <div class="row"><label class="f">Currency symbol<input style="width:70px" value=${cur.symbol} onInput=${(e) => setCur({ ...cur, symbol: e.target.value })}/></label>
        <label class="f">Rate per £<input style="width:90px" value=${cur.rate} onInput=${(e) => setCur({ ...cur, rate: e.target.value })}/></label>
        <button class="btn" style="align-self:end" onClick=${() => save({ currency: { symbol: cur.symbol, rate: +cur.rate } })}>Save</button></div>
      <p class="small mute">FM stores money in GBP; 1.195 matched your EUR display.</p>
      <div class="row" style="margin-top:10px"><label class="f grow">Club name (only used without save context)<input value=${club} onInput=${(e) => setClub(e.target.value)}/></label>
        <button class="btn" style="align-self:end" onClick=${() => save({ club })}>Save</button></div>
      <div class="row" style="margin-top:10px"><span class="small">${(cfg.unavailable || []).length} players marked unavailable</span>
        ${(cfg.unavailable || []).length ? html`<button class="btn sm" onClick=${() => save({ unavailable: [] }, "Everyone available again.")}>Clear</button>` : null}</div>
    </div>

    <div class="card"><h3>FM-24-Match-Harness</h3>
      <p class="small mute">Path to fm24ctl.exe — enables the engine check on Best XI.</p>
      <div class="row"><input class="grow" value=${harness} onInput=${(e) => setHarness(e.target.value)} placeholder="C:\\Tools\\fm24ctl.exe"/>
        <button class="btn" onClick=${() => save({ fm24ctl: harness })}>Save</button></div>
    </div>

    <div class="card"><h3>Evidence behind the numbers</h3>
      ${Object.entries(s.sources).map(([k, v]) => html`<div class="small" style="margin:3px 0"><b>${k}</b> <span class="mute">${v}</span></div>`)}
    </div>
  </div>`;
}
