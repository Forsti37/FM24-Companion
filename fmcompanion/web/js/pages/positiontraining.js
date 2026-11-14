import { html, useState, useApi, Loading, Err, go, toast } from "../lib.js";

// Individual position/role training: the app's proposal per player, written into FM on a click
// (server.position_training_view, memory/writer.set_position_training).
function Row({ r, roles, duties, managed, toggle }) {
  const [pos, setPos] = useState(r.pos);
  const [role, setRole] = useState(r.role);
  const [duty, setDuty] = useState(r.duty);
  const [st, setSt] = useState(null);
  const pick = (p) => { setPos(p); const rl = roles[p][0]; setRole(rl); setDuty((duties[rl] || ["Support"]).includes("Support") ? "Support" : duties[rl][0]); };
  const pickRole = (rl) => { setRole(rl); const d = duties[rl] || []; if (!d.includes(duty)) setDuty(d.includes("Support") ? "Support" : d[0]); };
  const set = async () => {
    setSt("…");
    try {
      const x = await fetch("/api/write/positiontraining", { method: "POST", body: JSON.stringify({ uid: r.uid, pos, role, duty }) }).then((q) => q.json());
      setSt(x.ok ? "set" : (x.error || "failed"));
    } catch (e) { setSt(String(e)); }
  };
  const changed = !(r.same && pos === r.pos && role === r.role && duty === r.duty);
  return html`<tr>
    <td><input type="checkbox" title="The app sets the proposal after every read" checked=${managed} onChange=${() => toggle([r.uid], !managed)}/></td>
    <td class="name"><a href=${"#/player/" + r.uid}>${r.name}</a> <span class="mute small">${r.age}</span></td>
    <td class="small">${r.team || "–"}</td>
    <td class="small mute">${r.positions.join(" ")}</td>
    <td class="small">${r.current}</td>
    <td class="small"><b class=${r.same ? "" : "warn"}>${r.proposal}</b> <span class="mute">${r.slot}</span></td>
    <td><select onChange=${(e) => pick(e.target.value)}>${Object.keys(roles).map((p) => html`<option value=${p} selected=${p === pos}>${p}</option>`)}</select></td>
    <td><select onChange=${(e) => pickRole(e.target.value)}>${roles[pos].map((x) => html`<option value=${x} selected=${x === role}>${x}</option>`)}</select></td>
    <td><select onChange=${(e) => setDuty(e.target.value)}>${(duties[role] || []).map((x) => html`<option value=${x} selected=${x === duty}>${x}</option>`)}</select></td>
    <td class="small mute" style="white-space:normal">${r.why}</td>
    <td>${!changed ? html`<span class="pos small">✓ as proposed</span>`
      : pos !== r.current_pos && !(r.natural || []).includes(pos) || pos !== r.current_pos && !(r.natural || []).includes(r.current_pos) ? html`<span class="warn small" title="Writing another position makes FM drop the training within days: change the position in FM's individual training screen">set ${pos} in FM</span>`
      : html`<button class="btn sm" onClick=${set}>Set in FM</button>`}
      ${st ? html`<div class=${"small " + (st === "set" ? "pos" : "neg")}>${st}</div>` : null}</td></tr>`;
}

// Role and duty of each slot of your formation (config tactic_roles): proposals use exactly these.
function Tactic({ tactic, saved, roles, duties, reload }) {
  const [t, setT] = useState(tactic.map((x) => [x.role, x.duty]));
  const upd = (i, rl, d) => setT(t.map((x, j) => (j === i ? [rl, d] : x)));
  const save = async () => {
    await fetch("/api/config", { method: "POST", body: JSON.stringify({ tactic_roles: t }) });
    toast("Tactic roles saved."); reload();
  };
  return html`<div class="card" style="margin-bottom:14px"><h3>Your tactic's roles</h3>
    ${saved ? null : html`<p class="warn small">Not saved yet: these are FM's first roles per position, not yours. Set the 11 roles and duties of
      your tactic and save; until then the app writes no position training.</p>`}
    <div class="row" style="flex-wrap:wrap;gap:10px">${tactic.map((x, i) => html`<div class="f" style="min-width:190px">
      <b>${x.slot}</b>
      <select onChange=${(e) => { const rl = e.target.value; const d = duties[rl] || []; upd(i, rl, d.includes(t[i][1]) ? t[i][1] : (d.includes("Support") ? "Support" : d[0])); }}>
        ${(roles[x.pos] || []).map((rl) => html`<option value=${rl} selected=${rl === t[i][0]}>${rl}</option>`)}</select>
      <select onChange=${(e) => upd(i, t[i][0], e.target.value)}>
        ${(duties[t[i][0]] || []).map((d) => html`<option value=${d} selected=${d === t[i][1]}>${d}</option>`)}</select></div>`)}</div>
    <div class="row" style="margin-top:8px"><button class="btn primary" onClick=${save}>Save roles</button>
      <span class="small mute">Set them like your tactic in FM. Every proposal is one of these 11 slots with its role and duty.</span></div></div>`;
}

export function PositionTraining() {
  const { data, error, loading, reload } = useApi("positiontraining");
  const [team, setTeam] = useState("");
  const [managed, setManaged] = useState(null);
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const man = managed || new Set(data.rows.filter((r) => r.managed).map((r) => r.uid));
  const toggle = async (uids, on) => {
    const x = await fetch("/api/positiontraining/managed", { method: "POST", body: JSON.stringify({ uids, on, apply_now: on }) }).then((q) => q.json());
    setManaged(new Set(x.managed));
    const res = x.result || {};
    if (on) toast(res.error ? "Error: " + res.error : `${res.set || 0} training${res.set === 1 ? "" : "s"} set in FM`);
  };
  const teams = [...new Set(data.rows.map((r) => r.team || ""))];
  const rows = data.rows.filter((r) => !team || (r.team || "") === team);
  return html`
    <${Tactic} key=${JSON.stringify(data.tactic)} tactic=${data.tactic} saved=${data.tactic_saved} roles=${data.roles} duties=${data.duties} reload=${reload}/>
    <div class="card" style="margin-bottom:14px"><h3>Position training <span class="right">
      <select onChange=${(e) => setTeam(e.target.value)}><option value="" selected=${!team}>All teams</option>${teams.map((t) => html`<option value=${t} selected=${t === team}>${t}</option>`)}</select></span></h3>
      <div class="row small" style="margin-bottom:8px;gap:8px">${man.size} of ${data.rows.length} managed by the app
        <button class="btn sm" onClick=${() => toggle(rows.map((r) => r.uid), true)}>Let the app manage all shown (${rows.length})</button>
        <button class="btn sm ghost" onClick=${() => toggle(rows.map((r) => r.uid), false)}>Stop managing all shown</button></div>
      <div class="tbl-wrap"><table><thead><tr><th title="managed by the app">App</th><th>Player</th><th>Team</th><th>Natural</th><th>Training now</th><th>Proposal (slot)</th><th>Position</th><th>Role</th><th>Duty</th><th>Why</th><th></th></tr></thead>
        <tbody>${rows.map((r) => html`<${Row} key=${r.uid} r=${r} roles=${data.roles} duties=${data.duties} managed=${man.has(r.uid)} toggle=${toggle}/>`)}</tbody></table></div>
      <p class="note">Proposal: always a slot of your formation, with the role and duty set above, chosen for the long run:
        where the depth chart plans him (one assignment for the whole squad; B team and U18 by peak, new positions included),
        else the slot where his peak beats the weakest player the depth chart plans there by the most (a new position must win by a margin),
        else the slot with his best peak (a new position only up to the learnable age from Settings). The app changes role and duty, and the
        position only between two positions he is already natural in (e.g. DC ↔ DM): a training he is still <i>learning</i> a
        position with, moved elsewhere by writing memory, is dropped by FM within days. Those changes ("set … in FM") you make in
        FM's individual training screen. Ticked players ("App") get role and duty
        set right away and after every read. Every write is logged (Settings → Write log).</p></div>
    ${data.missing.length ? html`<div class="card"><h3>Set a position training once in FM <span class="right">${data.missing.length}</span></h3>
      <table><tbody>${data.missing.map((r) => html`<tr><td class="name"><a href=${"#/player/" + r.uid}>${r.name}</a></td>
        <td class="small">${r.team || "–"}</td><td class="small"><b>${r.proposal}</b></td><td class="small mute">${r.why}</td></tr>`)}</tbody></table>
      <p class="note">FM keeps no training slot for these players yet; give each any position/role once in FM, then the app can change it.</p></div>` : null}`;
}
