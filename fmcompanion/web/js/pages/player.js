import { html, useState, useApi, useStatus, Loading, Err, Av, MetaV, Delta, Tags, LineChart, money, date, f1, f2, sgn, cls, label, Seg } from "../lib.js";
import { toggleUnavailable } from "./squad.js";

const GROUPS = {
  Technical: ["corners", "crossing", "dribbling", "finishing", "first_touch", "free_kicks", "heading", "long_shots", "long_throws",
    "marking", "passing", "penalty_taking", "tackling", "technique"],
  Mental: ["aggression", "anticipation", "bravery", "composure", "concentration", "decisions", "determination", "flair", "leadership",
    "off_the_ball", "positioning", "teamwork", "vision", "work_rate"],
  Physical: ["acceleration", "agility", "balance", "jumping_reach", "natural_fitness", "pace", "stamina", "strength"],
  Goalkeeping: ["aerial_reach", "command_of_area", "communication", "eccentricity", "handling", "kicking", "one_on_ones", "punching_tendency",
    "reflexes", "rushing_out", "throwing"],
  Hidden: ["consistency", "dirtiness", "important_matches", "injury_proneness", "versatility", "left_foot", "right_foot"],
  Personality: ["professionalism", "ambition", "determination", "pressure", "temperament", "loyalty", "adaptability", "sportsmanship", "controversy"],
};

// x (0 left .. 100 right), y (0 own goal .. 100 opponent goal)
const SPOTS = { GK: [50, 5], DL: [12, 24], DC: [50, 20], DR: [88, 24], WBL: [10, 42], DM: [50, 38], WBR: [90, 42],
  ML: [12, 58], MC: [50, 55], MR: [88, 58], AML: [16, 76], AMC: [50, 72], AMR: [84, 76], ST: [50, 90] };

function PositionMap({ map, reach }) {
  const [view, setView] = useState("now");
  const hasToday = Object.values(map).some((v) => v.today != null);
  return html`<div class="card"><h3>Ratings by position
      <span class="right"><${Seg} value=${view} onChange=${setView} options=${[["now", "Now"], ...(hasToday ? [["today", "Today"]] : []), ["peak", "Peak"]]}/></span></h3>
    <div class="pmap">${Object.entries(map).map(([pos, v]) => {
      const [x, y] = SPOTS[pos] || [50, 50];
      return html`<div class="pm ${v.prof >= 18 ? "nat" : v.prof >= 15 ? "acc" : "unf"}" style="left:${x}%;bottom:${y - 6}%"
        title=${`${pos}: familiarity ${v.prof} · now ${f1(v.now)} · ${v.today != null ? "today " + f1(v.today) + " · " : ""}peak ${f1(v.peak)}`}>
        <span class="pp">${pos}</span><${MetaV} v=${v[view]}/><span class="pf">${view === "peak" && v.learn ? "learn" : v.prof}</span></div>`;
    })}</div>
    <p class="note">Rating 0–100 in each position after familiarity and wrong-foot penalties. Bold border = natural (18+), dashed = accomplished (15+).
      Peak: ${reach > 0 ? "+" + f1(reach) + " CA reachable, " : ""}spent the way the best measured schedule spends it;
      "learn" = a position he'd still have to learn, rated as learned (familiarity 18 after FM's one-off retraining cut) — up to the age set in Settings.</p></div>`;
}

function RawFields({ fields }) {
  const [open, setOpen] = useState(false);
  return html`<div class="card" style="margin-bottom:14px"><h3>All data <span class="right"><button class="btn sm ghost" onClick=${() => setOpen(!open)}>${open ? "Hide" : "Show"}</button></span></h3>
    ${open ? html`<div class="attrs">${Object.entries(fields).map(([k, v]) => html`<div class="a"><span>${label(k)}</span><span class="mute">${v == null ? "–" : String(v)}</span></div>`)}</div>` : null}</div>`;
}

export function PlayerPage({ uid }) {
  const s = useStatus();
  const [games, setGames] = useState("3");
  const { data, error, loading, reload } = useApi(`player?uid=${uid}&games=${games}`, [games]);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const p = data.player, r = data.row, a = p.attributes;
  const drivers = new Set(data.why.slice(0, 6).map(([k]) => k));
  const isGK = (p.positions.GK || 0) >= 15;
  const groups = Object.entries(GROUPS).filter(([g]) => g !== "Goalkeeping" || isGK);
  const proj = data.projection.rows;
  const initials = p.name.split(" ").map((w) => w[0]).slice(0, 2).join("");
  return html`
    <div class="card" style="margin-bottom:14px"><div class="phead">
      <div class="avatar">${initials}</div>
      <div class="grow"><h2>${p.name}<${Tags} p=${r}/></h2>
        <div class="row small" style="margin-top:4px">
          <span>${p.age} years${p.date_of_birth ? html` <span class="mute">(${date(p.date_of_birth)})</span>` : null}</span>
          <span>·</span>${p.club_id ? html`<a href="#/club/${p.club_id}">${p.club}</a>` : html`<span class="mute">no club</span>`}
          ${r.team && r.own ? html`<span class="pill">${r.team}</span>` : null}
          <span>·</span><span>${p.nation || "–"}${p.second_nation ? " / " + p.second_nation : ""}</span>
          <span>·</span><span>${r.positions.join(", ") || "–"}</span></div>
        <div class="row small mute" style="margin-top:4px">
          <span>Contract until <b>${date(p.contract_expires)}</b></span><span>Wage <b>${money(p.wage, true)}</b></span>
          <span>Value <b>${money(p.value)}</b></span>${p.development_day ? html`<span>develops on day ${p.development_day}</span>` : null}</div></div>
      <div class="grid g2" style="min-width:260px">
        <div class="stat"><b>${p.ca ?? "–"} / ${p.pa ?? "–"}</b><span>CA / PA</span></div>
        <div class="stat" title="0–100 in ${data.home_position}: 100 = best player FM allows there"><b><${MetaV} v=${data.meta}/></b>
          <span>Meta in ${data.home_position} · ≈ ${sgn(data.meta_points)} pts/season vs all-10</span></div></div>
      ${r.own && !r.injury_until ? html`<button class="btn" onClick=${() => toggleUnavailable(p.uid, s).then(reload)}>${r.injured ? "Mark available" : "Mark unavailable"}</button>` : null}
    </div>
    ${data.flags.length ? html`<div class="row" style="margin-top:10px">${data.flags.map((f) => html`<span class="tag amber">${f}</span>`)}</div>` : null}
    </div>

    <div class="grid g3" style="margin-bottom:14px">
      <div class="card"><h3>Meta drivers <span class="right small">rating points vs an all-10 player</span></h3>${data.why.map(([k, v]) => html`<div class="row small" style="margin:3px 0">
        <span style="width:130px">${label(k)}</span><div class="bar grow"><i style="width:${Math.min(100, Math.abs(v) * 18)}%;background:${v < 0 ? "var(--bad)" : "var(--good)"}"></i></div>
        <b style="width:46px;text-align:right"><${Delta} v=${v}/></b></div>`)}
        <p class="note">1 rating point ≈ ${(1 / data.per_point).toFixed(2)} league points per season.</p></div>
      <${PositionMap} map=${data.position_map} reach=${data.reachable_ca}/>
      <div class="card"><h3>Development</h3><p class="small">${data.minutes_advice}</p>
        <${CeilingBox} c=${data.ceiling} p=${p}/>
        ${data.history.length > 1 ? html`<${LineChart} xs=${data.history.map((h) => h.date.slice(2, 7))}
          series=${[{ name: "CA", values: data.history.map((h) => h.ca) }]} height=${130}/>`
          : html`<p class="small mute">Observed history starts with your next reads.</p>`}</div>
    </div>

    <div class="card" style="margin-bottom:14px"><h3>Attributes <span class="right small">highlighted = biggest Meta drivers</span></h3>
      <div class="attrs">${groups.map(([g, ks]) => html`<div class="grp"><h4>${g}</h4>${ks.filter((k) => a[k] != null).map((k) => html`
        <div class="a ${drivers.has(k) ? "hi" : ""}"><span>${label(k)}</span><${Av} v=${a[k]} d=${g === "Personality" ? 0 : 1}/></div>`)}</div>`)}</div>
      <p class="note">Memory stores attributes 5× finer than FM shows them, so 13.6 is FM's 14 on its way up.</p></div>

    <${RawFields} fields=${data.fields}/>

    <div class="card" style="margin-bottom:14px"><h3>Projection
      <span class="right"><select value=${games} onChange=${(e) => setGames(e.target.value)}>
        ${[["4.5", "4.5 games / month"], ["3", "3 games / month"], ["2", "2"], ["1", "1"], ["0", "0 (benched)"]].map(([v, t]) => html`<option value=${v}>${t}</option>`)}</select></span></h3>
      <div class="grid g2"><${LineChart} xs=${proj.map((x) => "+" + x.season)} series=${[{ name: "Meta", values: proj.map((x) => x.meta) }]}/>
        <table><thead><tr><th>Season</th><th>Age</th><th class="num">CA</th><th class="num">Meta</th><th class="num">Pace</th><th class="num">Acc</th><th>Schedule</th></tr></thead>
          <tbody>${proj.map((x) => html`<tr><td>+${x.season}</td><td>${x.age ?? "–"}</td><td class="num">${f1(x.ca)}</td><td class="num"><${MetaV} v=${x.meta}/></td>
            <td class="num">${f1(x.pace)}</td><td class="num">${f1(x.acceleration)}</td><td class="small mute" style="white-space:normal">${x.schedule || ""}</td></tr>`)}</tbody></table></div></div>

    <div class="grid g2">
      <div class="card"><h3>Best training for him</h3><table><thead><tr><th>Schedule</th><th>Focus</th><th class="num">Rating +</th><th class="num">CA</th></tr></thead>
        <tbody>${data.training.map((t) => html`<tr><td class="small" style="white-space:normal">${t.schedule}</td><td class="small">${t.focus}</td>
          <td class="num"><${Delta} v=${t.meta_gain}/></td><td class="num">${f1(t.ca_used)}</td></tr>`)}</tbody></table>
        <p class="note">${(data.training[0] || {}).basis || ""}</p></div>
      <div class="card"><h3>Positions & retraining <span class="right">RCA ${f1(data.rca)}</span></h3>
        ${data.retrain.length ? html`<table><thead><tr><th>Retrain to</th>
            <th class="num" title="his rating there today, unfamiliar (proficiency penalty)">There now</th>
            <th class="num" title="his rating there once learned (18), after FM's one-off cut of every attribute">After learning</th>
            <th class="num" title="his rating in ${data.home_position} after the cut">${data.home_position} after</th>
            <th class="num">~Matches</th></tr></thead>
          <tbody>${data.retrain.map((t) => html`<tr><td>${t.target}${t.ca_overrun > 1 ? html` <span class="small neg" title="CA formula: learning it would need this much more CA">+${f1(t.ca_overrun)} CA</span>` : null}</td>
            <td class="num"><${MetaV} v=${t.target_now}/></td><td class="num"><b><${MetaV} v=${t.target_after}/></b></td>
            <td class="num">${t.home_after != null ? html`<${MetaV} v=${t.home_after}/>` : html`<${MetaV} v=${t.meta_now}/>`}</td>
            <td class="num">${t.learn_matches ?? "–"}</td></tr>`)}</tbody></table>`
          : html`<div class="mute small">Natural in every slot of your formation.</div>`}
        <p class="note">Learning a position to 15+ costs every attribute ~${f2((data.retrain[0] || {}).attribute_cut || 0.33)} once on the next development day (harness T11, measured on centre-backs learning ST; the same cut is assumed for every target).</p></div>
    </div>`;
}

function Odds({ e, pa, title }) {
  if (!e) return null;
  return html`<div class="small" style="margin-top:6px"><b>${title}</b>: expected cap <b>${f1(e.expected_cap)}</b> of ${pa}${" · "}
    ${Math.round(e.p_low * 100)} % chance of 1–2
    <div class="mute">${[1, 2, 3, 4, 5].map((k) => `${k}: ${Math.round((e.odds[k] || 0) * 100)} %`).join(" · ")}</div></div>`;
}

// FM's hidden development ceiling (Player +0x263) and what can change it (ceiling.py).
function CeilingBox({ c, p }) {
  if (!c) return null;
  const low = c.value && c.value <= 2;
  return html`<div style="margin:8px 0 10px">
    <div class="row small"><span>Hidden ceiling <b class=${low ? "neg" : ""}>${c.value ?? "not rolled"}</b>${c.factor ? html` <span class="mute">(${Math.round(c.factor * 100)} % of PA)</span>` : null}</span>
      <span>· growth stops at CA <b>${c.cap_now ?? "–"}</b>${c.room_now != null ? html` <span class="mute">(${c.room_now > 0 ? "+" + c.room_now : "at it"})</span>` : null}</span></div>
    ${c.personality_factor ? html`<div class="small neg">Ambition/professionalism 1: capped at ${Math.round(c.personality_factor * 100)} % of PA whatever the club.</div>` : null}
    <div class="small mute">${c.youth_contract ? "Still on a youth contract: his first professional contract re-rolls the ceiling." : `First professional contract at ${c.first_pro_age}.`}
      ${c.match_points_last != null ? ` Last month ${c.match_points_last} match points (full growth from ${c.full_points}).` : ""}</div>
    ${c.stalled_half_pa ? html`<div class="small neg">Stuck at CA ${p.ca} = PA/2 + 31 for 3+ months: a further hidden cap whose cause is not decoded.</div>` : null}
    <${Odds} e=${c.if_signed} pa=${p.pa} title=${`If you sign him (facilities ${c.home_facilities ?? "?"})`}/>
    <${Odds} e=${c.first_contract} pa=${p.pa} title="At his first professional contract"/>
    <${Odds} e=${c.renewal} pa=${p.pa} title="At a contract renewal"/>
  </div>`;
}
