import { html, useState, useEffect, useApi, api, Loading, Err, f1, f2, sgn, cls, date, go } from "../lib.js";

// x (0 left .. 100 right), y (0 own goal .. 100 opponent goal) per slot
const SPOT = {
  GK: [50, 6], DCL: [33, 21], DCR: [67, 21], DC: [50, 21], DL: [12, 25], DR: [88, 25], WBL: [10, 42], WBR: [90, 42],
  DM: [50, 38], MC: [50, 52], ML: [12, 56], MR: [88, 56], AML: [16, 74], AMR: [84, 74], AMC: [50, 70], ST: [50, 88],
};

function layout(xi) {
  const seen = {};
  return xi.map((e) => {
    const base = e.slot.split(":")[0];
    const [x, y] = SPOT[base] || [50, 50];
    const same = xi.filter((o) => o.slot.split(":")[0] === base);
    const i = (seen[base] = (seen[base] || 0) + 1) - 1;
    const spread = same.length > 1 ? (i - (same.length - 1) / 2) * 26 : 0;
    return { ...e, x: Math.max(8, Math.min(92, x + spread)), y };
  });
}

export function Pitch({ xi }) {
  return html`<div class="pitch">
    <div class="ln" style="left:4%;right:4%;top:3%;bottom:3%"></div>
    <div class="ln" style="left:4%;right:4%;top:50%;height:0"></div>
    <div class="ln" style="left:28%;right:28%;bottom:3%;height:15%"></div>
    <div class="ln" style="left:28%;right:28%;top:3%;height:15%"></div>
    ${layout(xi).map((e) => html`<div class="pslot ${e.slot === "GK" ? "gk" : ""}" style="left:${e.x}%;bottom:${e.y - 4}%"
        onClick=${() => go("/player/" + e.uid)} title=${"Bench: " + e.bench_options.map((b) => b.name + " " + f1(b.score)).join(", ")
          + (e.cons_share != null ? `\nImportance ${e.importance} vs his stature ${e.stature ?? "?"}: nerves from ${Math.round(e.cons_share * 100)} % Consistency, ${100 - Math.round(e.cons_share * 100)} % Important Matches` : "")}>
      <span class="shirt">${e.slot.split(":")[0]}</span><span class="nm">${e.name}</span>
      <span class="sc">${f1(e.score)}${e.condition != null ? " · " + Math.round(e.condition) + "%" : ""}</span></div>`)}
  </div>`;
}

function Engine() {
  const [st, setSt] = useState(null);
  useEffect(() => {
    if (!st || st.status !== "running") return;
    const t = setTimeout(async () => setSt(await api("engine")), 2000);
    return () => clearTimeout(t);
  }, [st]);
  const start = async () => { try { setSt(await api("engine/xi", {})); } catch (e) { setSt({ status: "error", error: e.message }); } };
  return html`<div class="card"><h3>FM24 engine check</h3>
    <p class="small mute">Runs your next match in FM24's own engine (FM-24-Match-Harness, paired seeds) and keeps a change only if it wins by more than 2 standard errors.
      FM24 must be idle on the pre-match screen with your team submitted.</p>
    <button class="btn" disabled=${st && st.status === "running"} onClick=${start}>Verify in FM24's engine</button>
    ${st && st.status === "running" ? html`<p class="small"><span class="spinner"></span> ${(st.log || []).slice(-2).join(" · ")}</p>` : null}
    ${st && st.status === "error" ? html`<div class="callout" style="margin-top:8px">${st.error}</div>` : null}
    ${st && st.status === "done" ? html`<p>Gain vs your submitted XI: <b class=${cls(st.result.gain_season_pts)}>${sgn(st.result.gain_season_pts)}</b> ± ${f2(st.result.se)} pts/season</p>
      <div class="small">${st.result.xi.map((e) => e.slot + " " + e.name).join(" · ")}</div>` : null}
  </div>`;
}

function Elsewhere() {
  const [f, setF] = useState({ club: "", max_age: "", min_age: "", nation: "" });
  const [res, setRes] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const run = (e) => {
    e && e.preventDefault();
    setRes({ loading: true });
    api("xi/any?" + new URLSearchParams(Object.entries(f).filter(([, v]) => v !== "")).toString())
      .then((data) => setRes({ data }), (error) => setRes({ error }));
  };
  return html`<div class="card"><h3>Best XI anywhere <span class="right small mute">your formation, everyone fresh</span></h3>
    <form class="toolbar" style="margin:0 0 10px" onSubmit=${run}>
      <label class="f grow">Club (name or id; empty = whole database)<input value=${f.club} onInput=${set("club")} placeholder="e.g. Manchester City"/></label>
      <label class="f">Age<div class="row"><input style="width:56px" value=${f.min_age} onInput=${set("min_age")} placeholder="min"/>
        <input style="width:56px" value=${f.max_age} onInput=${set("max_age")} placeholder="max"/></div></label>
      <label class="f">Nation<input style="width:130px" value=${f.nation} onInput=${set("nation")} placeholder="incl. 2nd nation"/></label>
      <button class="btn primary" type="submit">Build XI</button></form>
    ${!res ? html`<p class="small mute">A club's best XI, or the best XI of the whole database (optionally by age and nation, e.g. the best Austrian U21 XI). Your own players are left out of the database XI.</p>`
      : res.loading ? html`<${Loading}/>` : res.error ? html`<div class="callout">${res.error.message}</div>` : html`
      <p class="small mute">Average rating <b>${f1(res.data.average)}</b> · ${res.data.candidates} candidates</p>
      <div class="grid g2"><${Pitch} xi=${res.data.xi}/>
        <table class="fixed"><thead><tr><th style="width:12%">Slot</th><th style="width:34%">Player</th><th style="width:8%">Age</th><th>Club</th><th class="num" style="width:12%">Rating</th></tr></thead>
          <tbody>${res.data.xi.map((e) => html`<tr class="click" onClick=${() => go("/player/" + e.uid)}><td>${e.slot}</td><td class="ell">${e.name}</td>
            <td>${e.age}</td><td class="ell small mute">${e.club}</td><td class="num">${f1(e.score)}</td></tr>`)}</tbody></table></div>`}
  </div>`;
}

const race = (f) => (f == null ? "?" : !(f & 1) ? "nothing at stake" : f & 0x20 ? "title race" : f & 0x10 ? "qualification race" : f & 0x40 ? "relegation" : "mid-table");

export function MatchBar({ data, big, setBig }) {
  const nf = data.next_fixture, w = data.win_chance, m = data.match;
  const pct = (v) => Math.round(v * 100);
  return html`<div class="card matchbar">
    <div class="grow">${nf ? html`<div><b>${nf.home ? "vs" : "at"} ${nf.opponent}</b> <span class="mute">· ${date(nf.date)} · ${nf.competition}</span></div>` : html`<span class="mute">No fixture read.</span>`}
      ${w ? html`<div class="odds" title=${`Your XI ${w.ours} vs their best XI ${w.theirs} (season points, harness model) = ${w.goal_diff} goals a match incl. home advantage and your edge of ${w.edge} goals over the ratings (from ${w.calibration_matches} finished matches this season). Estimate, medium-low confidence.`}>
          <div class="obar"><span class="w" style="width:${pct(w.win)}%"></span><span class="d" style="width:${pct(w.draw)}%"></span><span class="l" style="width:${pct(w.loss)}%"></span></div>
          <span class="small">Win <b class="pos">${pct(w.win)} %</b> · draw ${pct(w.draw)} % · loss ${pct(w.loss)} %</span></div>`
        : data.extras_error ? html`<div class="small neg">Win chance failed: ${data.extras_error}</div>` : null}
      ${w && w.crowd_detail && w.crowd_detail.home_fans != null ? html`<div class="small mute" title=${`FM's crowd term (engine weight 20, after the soft cap): your players' attributes move by about ${sgn(w.crowd_detail.shift_ours ?? 0)} points (physical half). ${w.crowd_detail.predicted ? "Crowd predicted from the home club's average attendance and season tickets (about 11 % error)." : "Crowd of the played match."} The odds use the difference to your usual ${nf && nf.home ? "home" : "away"} crowd effect (${w.crowd_detail.usual ?? "?"} season points, ${w.crowd_detail.matches} matches), since home advantage and your edge already contain it. Static engine port, not harness-checked.`}>
            Crowd ~${Math.round((w.crowd_detail.home_fans + (w.crowd_detail.away_fans || 0)) / 100) / 10}k of ${Math.round(w.crowd_detail.capacity / 100) / 10}k
            (${w.crowd_detail.away_fans || 0} away) · your attributes ${sgn(w.crowd_detail.shift_ours ?? 0)} · vs usual ${sgn(w.crowd ?? 0)} pts</div>` : null}</div>
    <label class="f">Match type<select value=${big} onChange=${(e) => setBig(e.target.value)}>
      <option value="auto">Auto (next fixture)</option><option value="league">League match</option>
      <option value="cup">Cup / continental match</option>
      <option value="friendly">Friendly</option><option value="none">Ignore importance</option></select>
      ${m ? html`<span class="small mute" title=${`FM's match importance I (1–20) from competition level ${m.level}, kind ${m.kind}, the table situation (${race(m.flags)} vs ${race(m.opp_flags)}) and the opponent's reputation ${m.opp_rep ?? "?"}. Each player compares I with his stature (team + own reputation): below it the match is ordinary for him and his nerves roll uses Consistency, above it Important Matches. Engine code read statically, not harness-checked.`}>
          Importance ${m.importance}/20 · Consistency counts ${pct(m.cons_share ?? 0)} %, Important Matches ${100 - pct(m.cons_share ?? 0)} %</span>`
        : html`<span class="small mute">Importance ignored</span>`}</label>
  </div>`;
}

export function Bench({ data, note }) {
  const b = data.bench || [];
  if (!b.length) return null;
  const pos = [...new Set(data.today.xi.map((e) => { const s = e.slot.split(":")[0]; return s === "DCL" || s === "DCR" ? "DC" : s; }))];
  const open = pos.filter((p) => !b.some((x) => x.covers.includes(p)));
  return html`<div class="benchlist"><h4>Bench <span class="small mute">${b.length} / ${data.bench_size}</span></h4>
    ${b.map((x) => html`<div class="brow" onClick=${() => go("/player/" + x.uid)}
        title=${`${x.why === "cover" ? "Backup for " + x.for : x.need ? "Needs minutes" : "Best remaining player"}; knows ${x.covers.join(", ")}`}>
      <div class="bl"><span class="bp">${x.for}</span><b class="ell">${x.name}</b><span class="mute small">${x.age}</span>
        <span class="small br">${f1(x.rating)}${x.condition != null ? html`<span class="mute"> · ${Math.round(x.condition)}%</span>` : ""}</span></div>
      <div class="small mute bsub">${x.covers.join(" ")}${x.need ? html` · <span class="pos">${x.need}</span>` : null}${x.call_up ? html` <span class="tag blue">call up</span>` : null}</div></div>`)}
    <p class="note">${open.length ? html`<span class="neg">No backup for ${open.join(", ")}. </span>` : null}${note || "A backup for every position first (the best keeper; elsewhere players who need minutes before better ones without), then first-team players short of sharpness or match points, then talents, then the best of the rest."}</p></div>`;
}

export function BestXI() {
  const [big, setBig] = useState("auto");
  const { data, error, loading } = useApi("xi?big=" + big);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<div class="callout">${error.message}. Set your formation in Settings and mark only truly unavailable players.</div>`;
  return html`
    <${MatchBar} data=${data} big=${big} setBig=${setBig}/>
    <div class="card"><h3>Today <span class="right small mute">average rating <b>${f1(data.today.total)}</b></span></h3>
      <div class="xiwrap"><${Pitch} xi=${data.today.xi}/><${Bench} data=${data}/></div>
      ${data.captain && data.captain.warning ? html`<div class="callout" style="margin-top:8px">${data.captain.warning}</div>` : null}
      <p class="note">${data.captain && data.captain.armband ? html`Armband: <b>${data.captain.armband}</b>${data.captain.armband !== data.captain.captain ? html` (captain ${data.captain.captain || "not set"} not in the XI)` : null}. ` : null}${data.rested_today.length ? "Rotated out vs the fresh XI: " + data.rested_today.join(", ") + ". " : ""}${data.away_on_loan.length ? "On loan (excluded): " + data.away_on_loan.join(", ") + ". " : ""}Rating in the slot (0–100) after position/foot penalties and match-day state; hover a player for alternatives.</p></div>
    <details class="card" style="margin-top:14px"><summary><b>If everyone were fresh</b> <span class="small mute">average rating ${f1(data.fresh.total)}</span></summary>
      <div style="max-width:560px;margin-top:10px"><${Pitch} xi=${data.fresh.xi}/></div></details>
    <div style="margin-top:14px"><${Engine}/></div>
    <div style="margin-top:14px"><${Elsewhere}/></div>`;
}
