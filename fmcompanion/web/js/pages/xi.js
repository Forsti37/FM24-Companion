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

function Pitch({ xi }) {
  return html`<div class="pitch">
    <div class="ln" style="left:4%;right:4%;top:3%;bottom:3%"></div>
    <div class="ln" style="left:4%;right:4%;top:50%;height:0"></div>
    <div class="ln" style="left:28%;right:28%;bottom:3%;height:15%"></div>
    <div class="ln" style="left:28%;right:28%;top:3%;height:15%"></div>
    ${layout(xi).map((e) => html`<div class="pslot ${e.slot === "GK" ? "gk" : ""}" style="left:${e.x}%;bottom:${e.y - 4}%"
        onClick=${() => go("/player/" + e.uid)} title=${"Bench: " + e.bench_options.map((b) => b.name + " " + f1(b.score)).join(", ")}>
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

export function BestXI() {
  const [big, setBig] = useState("auto");
  const { data, error, loading } = useApi("xi?big=" + big);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<div class="callout">${error.message}. Set your formation in Settings and mark only truly unavailable players.</div>`;
  const nf = data.next_fixture;
  return html`
    <div class="toolbar">
      <label class="f">Match<select value=${big} onChange=${(e) => setBig(e.target.value)}>
        <option value="auto">Auto (next fixture)</option><option value="">League match</option>
        <option value="100">Cup / mid-reputation knockout</option><option value="200">Final / Champions League KO</option></select></label>
      <div class="small mute">${nf ? html`Next: <b>${date(nf.date)}</b> ${nf.home ? "vs" : "at"} <b>${nf.opponent}</b> · ${nf.competition} (${nf.tier})` : "No fixture read."}
        · Important-Matches reputation applied: ${data.big_match_rep ?? "none (league)"}</div>
    </div>
    <div class="grid g2">
      <div class="card"><h3>Today <span class="right">average rating ${f1(data.today.total)}</span></h3><${Pitch} xi=${data.today.xi}/>
        <p class="note">${data.rested_today.length ? "Rotated out vs fresh XI: " + data.rested_today.join(", ") : "No rotation needed today."}
          ${data.away_on_loan.length ? html`<br/>Out on loan (excluded): ${data.away_on_loan.join(", ")}` : null}</p></div>
      <div class="card"><h3>If everyone were fresh <span class="right">average rating ${f1(data.fresh.total)}</span></h3><${Pitch} xi=${data.fresh.xi}/>
        <p class="note">Rating in the slot (0–100) after position/foot penalties, adjusted for condition, sharpness, morale and fatigue (harness).
          Hover a player for bench options.</p></div>
    </div>
    <div style="margin-top:14px"><${Engine}/></div>
    <div style="margin-top:14px"><${Elsewhere}/></div>`;
}
