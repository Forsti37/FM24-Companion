import { html, useState, useApi, Loading, Err, go } from "../lib.js";

// Individual position/role training: the app's proposal per player, written into FM on a click
// (server.position_training_view, memory/writer.set_position_training).
function Row({ r, roles, duties }) {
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
    <td class="name"><a href=${"#/player/" + r.uid}>${r.name}</a> <span class="mute small">${r.age}</span></td>
    <td class="small">${r.team || "–"}</td>
    <td class="small mute">${r.positions.join(" ")}</td>
    <td class="small">${r.current}</td>
    <td><select value=${pos} onChange=${(e) => pick(e.target.value)}>${Object.keys(roles).map((p) => html`<option>${p}</option>`)}</select></td>
    <td><select value=${role} onChange=${(e) => pickRole(e.target.value)}>${roles[pos].map((x) => html`<option>${x}</option>`)}</select></td>
    <td><select value=${duty} onChange=${(e) => setDuty(e.target.value)}>${(duties[role] || []).map((x) => html`<option>${x}</option>`)}</select></td>
    <td class="small mute" style="white-space:normal">${r.why}</td>
    <td>${changed ? html`<button class="btn sm" onClick=${set}>Set in FM</button>` : html`<span class="pos small">✓ as proposed</span>`}
      ${st ? html`<div class=${"small " + (st === "set" ? "pos" : "neg")}>${st}</div>` : null}</td></tr>`;
}

export function PositionTraining() {
  const { data, error, loading } = useApi("positiontraining");
  const [team, setTeam] = useState("");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const teams = [...new Set(data.rows.map((r) => r.team || ""))];
  const rows = data.rows.filter((r) => !team || (r.team || "") === team);
  return html`
    <div class="card" style="margin-bottom:14px"><h3>Position training <span class="right">
      <select value=${team} onChange=${(e) => setTeam(e.target.value)}><option value="">All teams</option>${teams.map((t) => html`<option>${t}</option>`)}</select></span></h3>
      <table><thead><tr><th>Player</th><th>Team</th><th>Natural</th><th>Training now</th><th>Position</th><th>Role</th><th>Duty</th><th>Why</th><th></th></tr></thead>
        <tbody>${rows.map((r) => html`<${Row} key=${r.uid} r=${r} roles=${data.roles} duties=${data.duties}/>`)}</tbody></table>
      <p class="note">Proposal: the slot of your formation the Development page marks "worth retraining", otherwise his current
        training or best natural position; his role is kept where it exists at that position. Nothing changes until you click
        "Set in FM" (written into the running game and logged in data/write_log.jsonl; it sticks once you save).</p></div>
    ${data.missing.length ? html`<div class="card"><h3>Set a position training once in FM <span class="right">${data.missing.length}</span></h3>
      <div class="small">${data.missing.map((r, i) => html`${i ? ", " : ""}<a href=${"#/player/" + r.uid}>${r.name}</a>`)}</div>
      <p class="note">FM keeps no training slot for these players yet; give each any position/role once in FM, then the app can change it.</p></div>` : null}`;
}
