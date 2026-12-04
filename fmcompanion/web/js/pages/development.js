import { html, useState, useApi, useStatus, teamLabel, managedName, Table, Seg, Loading, Err, PLink, Tags, MetaV, date, go } from "../lib.js";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Retraining() {
  const [all, setAll] = useState(false);
  const r = useApi("retraining");
  if (r.loading) return html`<div class="card"><h3>Retraining: worth it?</h3><${Loading}/></div>`;
  if (r.error) return html`<${Err} e=${r.error}/>`;
  const rows = all ? r.data : r.data.filter((x) => x.worth);
  return html`<div class="card" style="margin-bottom:14px"><h3>Retraining: worth it? <span class="right">
      <${Seg} value=${all ? "all" : "worth"} onChange=${(v) => setAll(v === "all")} options=${[["worth", `Worth it (${r.data.filter((x) => x.worth).length})`], ["all", `All (${r.data.length})`]]}/></span></h3>
    <table class="fixed"><thead><tr><th style="width:18%">Player</th><th style="width:5%">Age</th><th style="width:17%">Depth chart</th>
      <th class="num" style="width:7%">Now</th><th style="width:7%">Learn</th><th class="num" style="width:8%">After</th><th class="num" style="width:7%">Peak</th>
      <th class="num" style="width:7%">Gain</th><th>Effect in his team</th><th class="num" style="width:7%">~Matches</th></tr></thead>
      <tbody>${rows.map((x) => html`<tr class="click" onClick=${() => go("/player/" + x.uid)}>
        <td class="ell"><b>${x.name}</b></td><td>${x.age}</td><td class="small mute ell">${x.team} · ${x.slot} ${x.role}</td>
        <td class="num"><${MetaV} v=${x.rating}/></td><td><b>${x.target}</b></td><td class="num"><${MetaV} v=${x.now}/></td>
        <td class="num"><${MetaV} v=${x.peak}/></td><td class="num ${x.gain > 0 ? "pos" : "neg"}">${x.gain > 0 ? "+" : ""}${x.gain}</td>
        <td class="small ell">${x.effect || html`<span class="mute">no change in the depth chart</span>`}</td><td class="num">${x.learn_matches}</td></tr>`)}</tbody></table>
    <p class="note">Per player the best slot of your formation he isn't accomplished in (familiarity under 15): his rating there once learned to 18,
      after FM's one-off cut of every attribute (harness T11), now and at his peak; "Now" is his best rating in a slot he already plays.
      Worth it = he'd start or back up there in his team of the depth chart, or he gains 2+ rating points.</p></div>`;
}

const LOAD = [["condition", "Condition"], ["fatigue", "Freshness"], ["injuries", "Injury safety"], ["happiness", "Happiness"],
  ["sharpness", "Sharpness"], ["blend", "Cohesion"], ["tacticalfamiliarity", "Tactics"]];
const sgn = (v) => (v > 0 ? "+" : "") + (Math.round(v * 10) / 10);
const LoadCell = ({ load, keys }) => html`<span class="small">${(keys || LOAD).filter(([k]) => load[k]).map(([k, t]) =>
  html`<span class=${load[k] > 0 ? "pos" : "neg"} style="margin-right:8px">${t} ${sgn(load[k])}</span>`)}</span>`;

function Emphasis({ e }) {
  if (!e) return null;
  const top = Object.entries(e.shares).slice(0, 8);
  return html`<div style="margin-top:10px"><div class="small"><b>Where this week's attribute training goes</b> (FM's session file, ${e.sessions} sessions) ·
      physical <b class=${e.physical_share >= 40 ? "warn" : ""}>${e.physical_share}%</b></div>
    <table><tbody>${top.map(([a, v]) => html`<tr><td class="small" style="width:35%">${a}</td>
      <td><div class="bar" style="width:100%"><i style=${"width:" + Math.min(100, v * 4) + "%"}></i></div></td><td class="num small" style="width:12%">${v}%</td></tr>`)}</tbody></table>
    <div class="small" style="margin-top:6px">Week load: <${LoadCell} load=${e.load}/></div></div>`;
}

function Sessions() {
  const [cat, setCat] = useState("all");
  const r = useApi("training/sessions");
  if (r.loading) return html`<div class="card"><h3>FM's training sessions</h3><${Loading}/></div>`;
  if (r.error) return html`<${Err} e=${r.error}/>`;
  const d = r.data;
  if (!d.sessions.length) return html`<div class="card"><h3>FM's training sessions</h3><div class="mute">
    ${d.error || "FM24's install wasn't found — set fm_install in data/config.json."}</div></div>`;
  const cats = [...new Set(d.sessions.map((s) => s.category))];
  const rows = d.sessions.filter((s) => cat === "all" || s.category === cat);
  return html`<div class="card" style="margin-bottom:14px"><h3>FM's training sessions <span class="right">
      <select value=${cat} onChange=${(e) => setCat(e.target.value)}><option value="all">All categories</option>${cats.map((c) => html`<option>${c}</option>`)}</select></span></h3>
    <table class="fixed"><thead><tr><th style="width:19%">Session</th><th style="width:8%">Unit</th><th>Trains (share of the session's attribute work)</th>
      <th class="num" style="width:6%">Phys.</th><th style="width:27%">Load per session</th></tr></thead>
      <tbody>${rows.map((s) => html`<tr><td class="ell" title=${s.blocks.map((b) => b.part + " " + b.weight + "%: " + b.items.join(", ")).join("\n")}><b>${s.name}</b>
          <div class="small mute">${s.category}${s.max_per_week ? " · max " + s.max_per_week + "/week" : ""}</div></td>
        <td class="small">${s.unit || "all"}</td>
        <td class="small" style="white-space:normal">${Object.entries(s.shares).map(([a, v]) => html`<span style="margin-right:7px">${a} <b>${v}</b></span>`)}
          ${!Object.keys(s.shares).length ? html`<span class="mute">no attributes${s.tactical.length ? " · tactical familiarity" : ""}</span>` : null}
          ${s.ignored.length ? html`<div class="warn">FM's file misspells ${s.ignored.join(", ")} — that part never matches an attribute</div>` : null}</td>
        <td class="num ${s.physical_share >= 50 ? "warn" : ""}">${s.physical_share ? s.physical_share + "%" : "–"}</td>
        <td><${LoadCell} load=${s.load}/></td></tr>`)}</tbody></table>
    <p class="note">Read from <code>${d.source}</code> (${d.mtime}). Shares: every attribute listed in a block (primary/secondary/tertiary) gets
      that block's weight, blocks added, normalised per session. The forum rule "a block's weight is split over its attributes" does not hold:
      in harvestgreen22's 34 single-session tests the gain per listed attribute (~+1 per season over resting) doesn't shrink when a session
      lists more attributes. Load = FM's per-element effect values (−3…+3) averaged over the
      session's attributes; positive is good (more condition, freshness, injury safety). How much CA a session moves is not in this file — the growth
      projections stay on the harness rows.</p></div>`;
}

function Engine({ e }) {
  if (!e || !e.modded) return null;
  return html`<div class="card" style="margin-bottom:14px"><h3>Match engine: modded</h3>
    <div class="small">Your <code>simatch.fmf</code> is <b>${e.label || "a modified archive"}</b>; changed against FM's ${e.base_date} files:
      ${e.changed.map((c) => html`<code style="margin-right:6px">${c.file}</code>`)}.</div>
    <p class="note">The harness simulates inside your game, so every harness fit (attribute weights, Meta) measures this engine; FM-Arena tested the
      original one. If you switch engines, rerun the match fit.</p></div>`;
}

function ApplyFocus() {
  const [st, setSt] = useState(null);
  const run = async (apply) => {
    setSt({ busy: true });
    try {
      const r = await fetch("/api/write/focus", { method: "POST", body: JSON.stringify({ apply }) }).then((x) => x.json());
      if (r.error) throw new Error(r.error);
      setSt(apply ? { results: r.results } : { changes: r.changes });
    } catch (e) { setSt({ error: String(e.message || e) }); }
  };
  if (!st) return html`<button class="btn" onClick=${() => run(false)}>Set the recommended focus in FM…</button>`;
  if (st.busy) return html`<div class="mute small">Talking to FM…</div>`;
  if (st.error) return html`<div class="neg small">${st.error}</div>`;
  if (st.changes) return html`<div class="small"><b>${st.changes.length} changes:</b> ${st.changes.map((c) => html`<div>${c.name}: ${c.from || "none"} → <b>${c.to}</b></div>`)}
    <button class="btn" style="margin-top:6px" onClick=${() => run(true)}>Write into FM</button> <button class="btn ghost" onClick=${() => setSt(null)}>Cancel</button>
    <div class="mute">Writes into the running game (logged in data/write_log.jsonl). It sticks once you save in FM.</div></div>`;
  const ok = st.results.filter((r) => r.ok).length;
  return html`<div class="small"><b class="pos">${ok} set</b>${st.results.length > ok ? html`, <span class="neg">${st.results.length - ok} failed</span>` : null}
    ${st.results.filter((r) => !r.ok).map((r) => html`<div class="neg">${r.name}: ${r.error}</div>`)}</div>`;
}

const post = (path, body) => fetch(path, { method: "POST", body: JSON.stringify(body) }).then((x) => x.json());

// Training optimizer (training_model.py, schedules.optimize_plan): which sessions it would put into the development
// slots and what that is worth for the team's growing players, next to the fixed rule's Attacking.
function OptPlan({ o, mode }) {
  if (!o) return null;
  if (o.error) return html`<div class="mute" style="margin-top:4px">Training optimizer: ${o.error}</div>`;
  if (!o.slots) return null;
  const f = (x, d = 1) => (x >= 0 ? "+" : "") + x.toFixed(d);
  return html`<div style="margin-top:6px" title="Per season over an all-Rest week, summed over ${o.growing} growing players of the depth chart: rating points (0-100 at their slot) and CA the week makes them spend. Model fitted on harness T17; verification T22.">
    <b>Training optimizer</b> <span class=${"tag " + (mode === "optimizer" ? "green" : "")}>${mode === "optimizer" ? "in use" : "preview"}</span>
    <div>${o.slots} slot${o.slots === 1 ? "" : "s"}: ${o.sessions.join(", ") || "–"}</div>
    <div class="mute">Rule (Attacking): rating ${f(o.rule.rating)}, CA ${f(o.rule.ca)} · optimizer: rating ${f(o.optimizer.rating)}, CA ${f(o.optimizer.ca)}
      — <b class=${o.gain > 0 ? "pos" : ""}>${f(o.gain, 2)}</b> rating points a season for the squad</div></div>`;
}

// Weekly schedules (schedules.py): preview and write; after every read of the game the app applies them itself.
function Schedules() {
  const S = useStatus();
  const TEAM_LABEL = { first: teamLabel(S, "first"), b: teamLabel(S, "b"), u18: teamLabel(S, "u18") };
  const [st, setSt] = useState(null);
  const run = async (apply) => { setSt({ busy: true }); try { setSt({ data: await post("/api/write/schedules", { apply }), applied: apply }); } catch (e) { setSt({ error: String(e) }); } };
  return html`<div class="card" style="margin-bottom:14px"><h3>Team schedules and friendlies</h3>
    ${!st ? html`<button class="btn" onClick=${() => run(false)}>Show the next 8 weeks…</button>`
      : st.busy ? html`<span class="mute small">Reading FM…</span>` : st.error ? html`<span class="neg small">${st.error}</span>`
      : html`<div class="grid g3">${Object.entries(st.data).map(([k, v]) => html`<div class="small"><b>${TEAM_LABEL[k]}</b>: ${v.changes} session${v.changes === 1 ? "" : "s"} to change${st.applied && v.result ? html` <span class="pos">— written</span>` : ""}
          ${v.weeks.filter((w) => w.changes.length).map((w) => html`<div class="mute">${w.monday}: ${w.changes.map((c) => c[2] + " → " + c[3]).join(", ")}</div>`)}
          ${v.month ? html`<div style="margin-top:4px"><b>This month: ${v.month.friendlies} friendl${v.month.friendlies === 1 ? "y" : "ies"} to add</b>
            <span class="mute">— ${v.month.players} players with growth to come need ${v.month.starts_needed} starts (125 points; each player's measured points per full game, ~${v.month.per_game} until he has 3 games), ${v.month.matches_left} matches left</span></div>` : null}
          ${v.friendlies.length ? html`<div style="margin-top:4px"><b>Free weeks</b> (no match): ${v.friendlies.map((f) => f.monday).join(", ")}</div>` : null}
          <${OptPlan} o=${v.optimizer} mode=${v.mode}/></div>`)}</div>
        ${!st.applied ? html`<button class="btn primary" style="margin-top:8px" onClick=${() => run(true)}>Write all three into FM</button>` : null}`}
    <p class="note">Attacking sessions a week (Settings): first team 1 for match readiness, B team 2, U18 3
      (FM's training categories cap after ~3, harness T17). Match days, the days around them, Rest, Recovery, Travel and match preparation
      are never touched; set-piece Routines become Recovery (no measurable match effect, harness T20). Friendlies: arrange them yourself in FM — match points are what makes players grow.
      The training optimizer fills the same slots with the sessions FM's training categories turn into the most Meta for the team's growing players
      (and the least CA spent on attributes without Meta where a player's CA room is the limit); Settings <code>rules.schedule_mode</code> = "optimizer" writes its weeks instead of Attacking, but only while the model passes the harness check T22 (training_model.ranking_passes).</p></div>`;
}

// Saved FM team selections for the three teams (minutes.py).
function Selections() {
  const S = useStatus();
  const TEAM_LABEL = { first: teamLabel(S, "first"), b: teamLabel(S, "b"), u18: teamLabel(S, "u18") };
  const [st, setSt] = useState({});
  const run = async (team, apply) => { setSt({ ...st, [team]: { busy: true } }); try { setSt({ ...st, [team]: await post("/api/write/selection", { team, apply }) }); } catch (e) { setSt({ ...st, [team]: { error: String(e) } }); } };
  const box = (team) => { const x = st[team];
    return html`<div class="small"><b>${TEAM_LABEL[team]}</b>
      ${!x ? html` <button class="btn sm" onClick=${() => run(team, false)}>Plan</button>` : x.busy ? html` <span class="mute">…</span>`
        : x.error ? html`<div class="neg">${x.error}</div>`
        : html`${x.win_chance ? html`<div style="margin:4px 0" title=${`Your XI ${x.win_chance.ours} vs their best XI ${x.win_chance.theirs} (season points, harness model) = ${x.win_chance.goal_diff} goals a match incl. home advantage and your edge of ${x.win_chance.edge} goals over the ratings (from ${x.win_chance.calibration_matches} finished matches this season). Estimate, medium-low confidence.`}>
            <b>vs ${x.win_chance.opponent}</b> <span class="mute">(${x.win_chance.home ? "H" : "A"}, ${x.win_chance.competition}, ${x.win_chance.date})</span><br/>
            Win <b class="pos">${Math.round(x.win_chance.win * 100)} %</b> · draw ${Math.round(x.win_chance.draw * 100)} % · loss ${Math.round(x.win_chance.loss * 100)} %</div>` : null}
          <div>${x.rows.map((r) => html`<div><span class="mute">${r.slot}</span> ${r.name || "–"} ${r.match_points != null ? html`<span class="mute">(${r.match_points} pts${r.per_game != null ? `, ~${Math.round(r.per_game)}/game` : ""})</span>` : null}
            ${r.low_r ? html` <span class="tag amber" title="His best full games give far fewer match points than his teammates' (~${Math.round(r.per_game)} vs ~${Math.round(x.per_game_ref || 0)}): FM rates these games below the level he has played at (a finished 2. Liga season makes friendlies and U18 games count 0.85). He needs B-team or first-team games to reach 125 a month.">low r</span>` : null}</div>`)}</div>
          ${(x.bench_minutes || []).length ? html`<div style="margin-top:6px"><b>Minutes for talents</b> <span class="mute">(if the match is decided)</span>
            ${x.bench_minutes.map((b) => html`<div title=${`${b.points} match points this development month${b.expected_elsewhere ? `, ~${b.expected_elsewhere} more expected in his own team` : ""}; aim ${b.target} by ${b.dev_day}, ${b.matches_left} first-team match${b.matches_left === 1 ? "" : "es"} left. From 45 minutes the win counts too.`}>
              ${b.call_up ? html`<span class="tag blue">call up</span> ` : null}<b>${b.name}</b> <span class="mute">${b.age}, ${b.positions.join(" ")}</span>:
              ${b.minutes >= 90 ? "full game" : html`on from ${b.from_minute}' (${b.minutes} min)`}${b.now ? null : html` <span class="mute">— only once it's decided</span>`}</div>`)}</div>` : null}
          ${x.result ? html`<div class="pos">Written into "${x.selection}" — load it in FM's tactics screen.</div>`
            : html`<button class="btn primary sm" style="margin-top:6px" onClick=${() => run(team, true)}>Write into "${x.selection}"</button>`}`}</div>`; };
  return html`<div class="card" style="margin-bottom:14px"><h3>Lineups for your three teams</h3>
    <div class="grid g3">${box("first")}${box("b")}${box("u18")}</div>
    <p class="note">"${managedName(S, "selection_first")}" gets the best XI for today (condition and sharpness included);
      "${managedName(S, "selection_b")}" and "${managedName(S, "selection_u18")}" keep your shape and pick by the depth chart's blend for the
      team (B team 35 % today / 65 % peak, U18 peak) plus the match points each still needs this month (full growth at 125). "/game" is what his best full games this season gave
      him (measured from the daily reads); "low r" marks a player far below his teammates: these games count less for him. Save each
      selection once in FM under that name (Settings changes the names); load it before the match.</p></div>`;
}

export function Development() {
  const [scope, setScope] = useState("first");
  const season = useApi("season");
  const plan = useApi("development?scope=" + scope);
  const s = season.data;
  const issues = s ? s.training_check.filter((r) => r.issues.length && r.focus_object) : [];
  const noSlot = s ? s.training_check.filter((r) => !r.focus_object) : [];
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (r) => html`<${PLink} p=${r}/>${r.starter ? html`<span class="tag green">XI</span>` : null}
      ${r.loan_club ? html`<span class="tag blue">→ ${r.loan_club}</span>` : null}${r.late_bloomer ? html`<span class="tag green">late bloomer</span>` : null}` },
    { k: "age", t: "Age", num: true, f: (r) => html`${r.age}${r.dev_age != null && r.dev_age !== r.age ? html`<span class="mute small"> →${r.dev_age}</span>` : null}` },
    { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true }, { k: "cap", t: "Cap", num: true, title: "CA where his growth stops: PA, or lower under FM's hidden development ceiling (1-5)", f: (r) => html`${r.cap ?? "–"}${r.dev_ceiling ? html`<span class=${"small " + (r.dev_ceiling <= 2 ? "neg" : "mute")}> ·${r.dev_ceiling}</span>` : null}` }, { k: "headroom", t: "Room", num: true, title: "Cap − CA" },
    { k: "match_points_last", t: "Match pts", num: true, title: "Last development month; growth is braked below 125 (~4 full games)", f: (r) => r.match_points_last == null ? "–" : html`<span class=${r.match_points_last < 125 && (r.headroom || 0) > 5 ? "neg" : ""}>${r.match_points_last}</span>` },
    { k: "meta", t: "Meta", num: true, f: (r) => html`<${MetaV} v=${r.meta}/>` },
    { k: "development_day", t: "Dev day", num: true },
    { k: "training_top", t: "Best training (rating +/season)", nosort: true, f: (r) => html`<span class="small">${(r.training_top || []).slice(0, 2)
      .map((t) => html`<div>${t.schedule.replace(/\]\[/g, "] [")} · ${t.focus} <b class="pos">+${t.meta_gain.toFixed(1)}</b></div>`)}</span>` },
    { k: "actions", t: "Do this", nosort: true, f: (r) => html`<div class="small" style="white-space:normal;max-width:360px">${r.actions.join(" ")}
      ${r.notes.length ? html`<div class="mute">${r.notes.join(" ")}</div>` : null}</div>` },
  ];
  return html`
    <div class="grid g2" style="margin-bottom:14px">
      <div class="card"><h3>This week in FM ${s && s.week.name ? html`<span class="right">${s.week.name} · ${date(s.week.monday)}</span>` : null}</h3>
        ${season.loading ? html`<${Loading}/>` : s && s.week.days && s.week.days.length ? html`<table><thead><tr>${DAYS.map((d) => html`<th>${d}</th>`)}</tr></thead>
          <tbody><tr>${s.week.days.map((d) => html`<td class="small" style="white-space:normal;vertical-align:top">${d.map((x) => html`<div>${x}</div>`)}</td>`)}</tr></tbody></table>`
          : html`<div class="mute">Schedule not read.</div>`}
        ${s ? html`<${Emphasis} e=${s.week_emphasis}/>` : null}
        <p class="note">Team schedules: see <b>Team schedules and friendlies</b> below; the app adjusts all three teams after every read (Settings → Weekly schedules).</p></div>
      <div class="card"><h3>Individual training check <span class="right">${issues.length} to fix</span></h3>
        ${season.loading ? html`<${Loading}/>` : issues.length ? html`<table><tbody>${issues.map((r) => html`<tr class="click" onClick=${() => go("/player/" + r.uid)}>
          <td class="name">${r.name}</td><td class="small">${r.focus || "no focus"}</td><td class="small warn" style="white-space:normal">${r.issues.join(" ")}</td></tr>`)}</tbody></table>`
          : html`<div class="pos">Everyone still growing has the recommended Additional Focus.</div>`}
        ${issues.length ? html`<${ApplyFocus}/>` : null}
        ${noSlot.length ? html`<div class="small" style="margin-top:8px"><b class="warn">Set any Additional Focus once in FM for ${noSlot.length}:</b>
          ${noSlot.map((r, i) => html`${i ? ", " : " "}<a href=${"#/player/" + r.uid}>${r.name}</a>`)} — FM has no focus slot for them yet; afterwards the app manages it.</div>` : null}
        <p class="note">After every read of the game the app sets each growing player's best Additional Focus in FM itself
          (first team and academy; the focus whose attributes add most Meta, goalkeepers GK Reactions) — config <code>auto_focus</code>.</p>
        <p class="note">Training intensity reads "Automatic" for everyone — the effective intensity isn't decoded yet.</p></div>
    </div>
    ${s ? html`<${Engine} e=${s.engine}/>` : null}
    <${Schedules}/>
    <${Selections}/>
    <${Retraining}/>
    <${Sessions}/>
    <div class="toolbar"><${Seg} value=${scope} onChange=${setScope} options=${[["first", "First team"], ["club", "Rest of club"], ["all", "Whole club"]]}/>
      <span class="small mute">Rest of club projects every academy and loan player; that takes a few seconds.</span></div>
    ${plan.loading ? html`<${Loading}/>` : plan.error ? html`<${Err} e=${plan.error}/>` :
      html`<${Table} cols=${cols} rows=${plan.data} sort=${{ k: "headroom", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)}/>`}
    <p class="note">Growth follows FM's development routine as measured with the harness in your game (by age, match points, professionalism and ambition);
      where the CA goes follows harvestgreen22's 571 measured schedule rows and the harness rows for your own schedule.</p>`;
}
