import { html, render, useEffect, useState, useStatus, refreshStatus, useRoute, api, toast, Toaster, date } from "./lib.js";
import { Home } from "./pages/home.js";
import { Squad } from "./pages/squad.js";
import { Depth } from "./pages/depth.js";
import { Talents } from "./pages/talents.js";
import { Sell, Renew, Moves } from "./pages/squadplan.js";
import { National } from "./pages/national.js";
import { NationalDepth } from "./pages/nationaldepth.js";
import { NationalXI } from "./pages/nationalxi.js";
import { PositionTraining } from "./pages/positiontraining.js";
import { Coaches } from "./pages/coaches.js";
import { Intake } from "./pages/intake.js";
import { Friendlies } from "./pages/friendlies.js";
import { BestXI } from "./pages/xi.js";
import { Players } from "./pages/players.js";
import { Transfers } from "./pages/transfers.js";
import { Clubs, Club } from "./pages/clubs.js";
import { Inbox } from "./pages/inbox.js";
import { Development } from "./pages/development.js";
import { PlayerPage } from "./pages/player.js";
import { Settings } from "./pages/settings.js";

const I = (d) => html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICONS = {
  home: I(html`<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>`),
  inbox: I(html`<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 3h6l1-3h5"/>`),
  squad: I(html`<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M15.5 14.2c3 .2 5.5 2.6 5.5 5.8"/>`),
  talents: I(html`<path d="M12 3l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.4 6.8 19.2l1-5.9L3.5 9.2l5.9-.8z"/>`),
  depth: I(html`<rect x="3" y="4" width="7" height="7" rx="1"/><rect x="14" y="4" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>`),
  xi: I(html`<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 12h18"/><circle cx="12" cy="12" r="3"/>`),
  search: I(html`<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4-4"/>`),
  transfer: I(html`<path d="M4 8h13l-3-3M20 16H7l3 3"/>`),
  clubs: I(html`<path d="M12 3l7 3v6c0 4.4-3 7.7-7 9-4-1.3-7-4.6-7-9V6z"/>`),
  postrain: I(html`<circle cx="12" cy="7" r="3"/><path d="M12 10v5M8 21l4-6 4 6M7 13h10"/>`),
  friendly: I(html`<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>`),
  interest: I(html`<path d="M12 21s-7-4.5-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 11c0 5.5-7 10-7 10z"/>`),
  sell: I(html`<path d="M3 12l9-9h8v8l-9 9z"/><circle cx="16" cy="8" r="1.5"/>`),
  renew: I(html`<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>`),
  moves: I(html`<path d="M7 4v13M3 13l4 4 4-4"/><path d="M17 20V7M13 11l4-4 4 4"/>`),
  national: I(html`<path d="M5 21V4"/><path d="M5 4h12l-2 4 2 4H5"/>`),
  dev: I(html`<path d="M4 19l5-6 4 3 7-9"/><path d="M15 7h5v5"/>`),
  lab: I(html`<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3"/><path d="M7.5 15h9"/>`),
  settings: I(html`<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-2.7 1.1V21a2 2 0 0 1-4 0v-.1a1.6 1.6 0 0 0-2.7-1.1l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0-1.1-2.7H3a2 2 0 0 1 0-4h.1a1.6 1.6 0 0 0 1.1-2.7l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 2.7-1.1V3a2 2 0 0 1 4 0v.1a1.6 1.6 0 0 0 2.7 1.1l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0 1.1 2.7H21a2 2 0 0 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1.3z"/>`),
};

// The experiments page (FM-24-Match-Harness) is not part of the public release: load it only when the server has it.
function LazyLab() {
  const [C, setC] = useState(null);
  useEffect(() => { import("./pages/lab.js").then((m) => setC(() => m.Lab), () => setC(() => () => html`<div class="empty">Not available in this build.</div>`)); }, []);
  return C ? html`<${C}/>` : html`<div class="empty"><span class="spinner"></span></div>`;
}

const NAV = [
  ["home", "/", "Overview"], ["inbox", "/inbox", "Inbox"], null,
  ["squad", "/squad", "Squad"], ["depth", "/depth", "Depth chart"], ["talents", "/talents", "Talents"], ["xi", "/xi", "Best XI"], ["dev", "/development", "Development"], ["coaches", "/coaches", "Coaches", "squad"], ["intake", "/intake", "Youth intake", "talents"], ["postrain", "/positiontraining", "Position training"], ["friendly", "/friendlies", "Friendlies"], ["moves", "/moves", "Squad moves"], ["sell", "/sell", "Sell candidates"], ["renew", "/contracts", "Contracts"], null,
  "National team", ["national", "/national", "Squad"], ["natdepth", "/national/depth", "Depth chart", "depth"], ["natxi", "/national/xi", "Best XI", "xi"], null,
  ["search", "/players", "Player search"], ["transfer", "/transfers", "Transfer upgrades"], ["clubs", "/clubs", "Clubs"], null,
  ["lab", "/lab", "Experiments"], ["settings", "/settings", "Settings"],
];

const TITLES = { "": "Overview", inbox: "Inbox", squad: "Squad", depth: "Depth chart", talents: "Talents", xi: "Best XI", development: "Development", positiontraining: "Position training", coaches: "Coaches", intake: "Youth intake", friendlies: "Friendlies", moves: "Squad moves", sell: "Sell candidates", contracts: "Contracts", national: "National team",
  players: "Player search", transfers: "Transfer upgrades", clubs: "Clubs", club: "Club", player: "Player", settings: "Settings",
  lab: "Experiments" };

function Live({ s }) {
  const [busy, setBusy] = useState(false);
  const live = s.live || {};
  const dump = async () => {
    setBusy(true);
    toast("Reading FM24… this takes 1–2 minutes.");
    try { const r = await api("dump", {}); toast(`Read ${r.players.toLocaleString()} players.`); await refreshStatus(); }
    catch (e) { toast("Read failed: " + e.message); }
    setBusy(false);
  };
  const dumping = busy || live.dumping;
  const behind = live.ram_date && s.game_date && live.ram_date > s.game_date;
  return html`<div class="live">
    <span class="dot ${dumping ? "busy" : live.running ? "on" : ""}"></span>
    ${dumping ? "Reading the game…" : live.writing ? html`Writing into FM… <span class="mute small">${live.writing_step || ""}</span>` : live.running ? html`FM24 at <b>${date(live.ram_date)}</b>${behind ? html` <span class="warn">· data from ${date(s.game_date)}</span>` : null}`
      : html`FM24 not detected · data from ${date(s.game_date)}`}
    <button class="btn sm" disabled=${dumping || live.writing} onClick=${dump}>Read now</button>
  </div>`;
}

function Shell() {
  const s = useStatus();
  const r = useRoute();
  // poll faster while FM24 is being read, so a fresh dump shows up quickly
  useEffect(() => { refreshStatus(); const t = setInterval(refreshStatus, s && s.live && s.live.dumping ? 4000 : 20000); return () => clearInterval(t); },
    [s && s.live && s.live.dumping]);
  useEffect(() => { scrollTo(0, 0); }, [r.path]);
  if (!s) return html`<div class="empty"><span class="spinner"></span></div>`;
  const first = r.parts[0] || "";
  // the nav entry this route belongs to: "/national/xi" for the national sub-pages, else the first part
  const here = first === "national" && (r.parts[1] === "depth" || r.parts[1] === "xi") ? "/national/" + r.parts[1] : "/" + first;
  const unseen = s.unseen || {};
  const page = (() => {
    switch (first) {
      case "": return html`<${Home}/>`;
      case "inbox": return html`<${Inbox} query=${r.query}/>`;
      case "squad": return html`<${Squad} query=${r.query}/>`;
      case "depth": return html`<${Depth}/>`;
      case "talents": return html`<${Talents}/>`;
      case "xi": return html`<${BestXI}/>`;
      case "development": return html`<${Development}/>`;
      case "positiontraining": return html`<${PositionTraining}/>`;
      case "coaches": return html`<${Coaches}/>`;
      case "intake": return html`<${Intake}/>`;
      case "friendlies": return html`<${Friendlies}/>`;
      case "moves": return html`<${Moves}/>`;
      case "sell": return html`<${Sell}/>`;
      case "contracts": return html`<${Renew}/>`;
      case "national": return r.parts[1] === "depth" ? html`<${NationalDepth}/>` : r.parts[1] === "xi" ? html`<${NationalXI}/>` : html`<${National}/>`;
      case "players": return html`<${Players} query=${r.query}/>`;
      case "transfers": return html`<${Transfers}/>`;
      case "clubs": return html`<${Clubs}/>`;
      case "club": return html`<${Club} id=${r.parts[1]}/>`;
      case "player": return html`<${PlayerPage} uid=${r.parts[1]} key=${r.parts[1]}/>`;
      case "settings": return html`<${Settings}/>`;
      case "lab": return html`<${LazyLab}/>`;
      default: return html`<div class="empty">Not found.</div>`;
    }
  })();
  // live reload: a new dump (server reloaded its data) remounts the open page with the new data
  const pageKey = first + ":" + (r.parts[1] || "") + ":" + (s.loaded_at || 0);
  return html`<div class="shell">
    <aside class="side">
      <div class="brand"><div class="logo">FM</div><div>Companion<div class="tiny mute" style="font-weight:400">${s.club || "no save read yet"}</div></div></div>
      <nav class="nav">${NAV.filter((n) => n === null || typeof n === "string" || n[0] !== "lab" || s.experiments).map((n) => n === null ? html`<div class="sep"></div>` : typeof n === "string" ? html`<div class="navh">${n}</div>` : html`
        <a href="#${n[1]}" class=${here === n[1] || (n[1] === "/" && !first) ? "on" : ""}>${ICONS[n[3] || n[0]]}${n[2]}
          ${n[0] === "inbox" && unseen.todos ? html`<span class="badge" title="to-dos in FM">${unseen.todos}</span>` : null}
          ${n[0] === "inbox" && unseen.alerts ? html`<span class="badge" title="new alerts">${unseen.alerts}</span>` : null}
          ${n[0] === "inbox" && unseen.changes ? html`<span class="badge soft" title="unseen changes">${unseen.changes > 999 ? "999+" : unseen.changes}</span>` : null}
        </a>`)}</nav>
      <div class="grow"></div>
      <div class="tiny mute" style="padding:8px">${(s.players || 0).toLocaleString()} players · ${s.first_team} first team</div>
    </aside>
    <div class="main">
      <div class="top"><h1>${first === "national" ? "National team" + ({ depth: " · Depth chart", xi: " · Best XI" }[r.parts[1]] || " · Squad") : TITLES[first] || ""}</h1><div class="grow"></div><${Live} s=${s}/></div>
      <div class="content" key=${pageKey}>${page}</div>
    </div>
    <${Toaster}/>
  </div>`;
}

render(html`<${Shell}/>`, document.getElementById("app"));
