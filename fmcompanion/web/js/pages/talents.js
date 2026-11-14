import { html, useState, useApi, useStatus, Interest, teamLabel, Seg, Table, Loading, Err, MetaV, go } from "../lib.js";

const teamsFor = (S) => [["all", "All"], ...["first", "b", "u18"].map((k) => [teamLabel(S, k), teamLabel(S, k)]), ["none", "In no team"], ["loan", "On loan"]];

// Every club player who hasn't reached his peak (server.talents_view), with his depth-chart team if he has one.
export function Talents() {
  const S = useStatus();
  const { data, error, loading } = useApi("talents");
  const [team, setTeam] = useState("all");
  const [maxAge, setMaxAge] = useState("");
  const [q, setQ] = useState("");
  const [slot, setSlot] = useState("");
  if (loading && !data) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const rows = data.filter((r) => {
    if (maxAge && (r.age ?? 99) > +maxAge) return false;
    if (q && !r.name.toLowerCase().includes(q.toLowerCase())) return false;
    if (slot && !(r.slots || {})[slot]) return false;
    if (team === "none") return !r.depth.length;
    if (team === "loan") return !!r.loan_club;
    if (team !== "all") return r.depth.some((d) => d.startsWith(team));
    return true;
  });
  const ORDER = ["GK", "DL", "DC", "DR", "WBL", "DM", "WBR", "ML", "MC", "MR", "AML", "AMC", "AMR", "ST"];
  const slotNames = [...new Set(data.flatMap((r) => Object.keys(r.slots || {})))].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  const sv = (r) => (slot && (r.slots || {})[slot]) || null;
  const slotCols = slot ? [
    { k: "slot_now", t: `Now ${slot}`, num: true, v: (r) => sv(r)?.now, f: (r) => html`<${MetaV} v=${sv(r)?.now}/>` },
    { k: "slot_peak", t: `Peak ${slot}`, num: true, v: (r) => sv(r)?.peak, title: "peak in this slot, the same number as the depth chart (familiarity and foot included)",
      f: (r) => html`<b><${MetaV} v=${sv(r)?.peak}/></b> <span class="mute small">fam ${sv(r)?.prof}</span>` },
  ] : [];
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (r) => html`${r.name}${r.loan_club ? html` <span class="tag" title=${"on loan at " + r.loan_club}>loan</span>` : null}${r.injured ? html` <span class="tag neg">inj</span>` : null}${r.youth_contract ? html` <span class="tag" title="still on a youth contract: his first professional contract re-rolls the hidden ceiling">youth</span>` : null}<${Interest} p=${r}/>` },
    { k: "age", t: "Age", num: true },
    { k: "depth", t: "Depth chart", nosort: true, f: (r) => html`<span class="small ${r.depth.length ? "" : "mute"}">${r.depth.length ? r.depth.join(" · ") : (r.loan_club ? "on loan: " + r.loan_club : r.team || "–")}</span>` },
    { k: "positions", t: "Pos", nosort: true, f: (r) => html`<span class="small mute">${r.positions.join(" ")}</span>` },
    ...slotCols,
    { k: "now", t: "Now", num: true, f: (r) => html`<${MetaV} v=${r.now}/>` },
    { k: "peak", t: "Peak", num: true, title: "peak in his best natural position (home slot, no familiarity or foot penalty) — the depth chart shows the peak per slot, see the slot columns", f: (r) => html`<${MetaV} v=${r.peak}/> <span class="mute small">${r.peak_pos || ""}</span>` },
    { k: "learn_peak", t: "Peak if retrained", num: true, title: "best slot of your formation he'd still have to learn (familiarity 18 after FM's one-off cut); ratings of different positions aren't directly comparable",
      f: (r) => r.learn_peak == null ? html`<span class="mute">–</span>` : html`<${MetaV} v=${r.learn_peak}/> <span class="mute small">${r.learn_pos}</span>` },
    { k: "gain", t: "Growth", num: true, title: "best peak minus today's rating", f: (r) => html`<span class="pos">+${r.gain}</span>` },
    { k: "room", t: "CA room", num: true, title: "growth cap minus CA (cap = PA or FM's hidden development ceiling)" },
    { k: "cap", t: "Cap / PA", num: true, f: (r) => html`${r.cap ?? "–"}<span class="mute small"> / ${r.pa ?? "–"}</span>` },
    { k: "dev_ceiling", t: "Ceiling", num: true, title: "FM's hidden development ceiling 1–5 (1–2: growth stops at 70–75 % of PA)",
      f: (r) => r.dev_ceiling == null ? "–" : html`<span class=${r.dev_ceiling <= 2 ? "neg" : ""}>${r.dev_ceiling}</span>` },
    { k: "match_points_last", t: "Match pts", num: true, title: "last development month; full growth needs 125+ (~4 full games)",
      f: (r) => r.match_points_last == null ? "–" : html`<span class=${r.match_points_last < 125 ? "warn" : "pos"} title=${r.advice}>${r.match_points_last}</span>` },
  ];
  return html`
    <div class="toolbar"><${Seg} value=${team} onChange=${setTeam} options=${teamsFor(S)}/>
      <label class="f">Position<select onChange=${(e) => setSlot(e.target.value)}>
        <option value="" selected=${!slot}>all</option>
        ${slotNames.map((x) => html`<option value=${x} selected=${slot === x}>${x}</option>`)}</select></label>
      <label class="f">Max age<input style="width:60px" value=${maxAge} onInput=${(e) => setMaxAge(e.target.value)}/></label>
      <label class="f">Name<input style="width:160px" value=${q} onInput=${(e) => setQ(e.target.value)} placeholder="search"/></label>
      <span class="small mute" style="margin-left:auto"><b>${rows.length}</b> of ${data.length} players still below their peak</span></div>
    <${Table} key=${slot} cols=${cols} rows=${rows} sort=${{ k: slot ? "slot_peak" : "peak", dir: "desc" }} onRow=${(r) => go("/player/" + r.uid)} empty="Nobody matches."/>
    <p class="note">Everyone contracted to your club (squad, academy, loans) who can still grow: CA below his growth cap, or a peak above today's rating.
      "Depth chart" shows where the depth chart has him — a talent can also be a starter or backup there. Peak if retrained: up to the age set in Settings.
      Hover the match points for the playing-time advice.</p>`;
}
