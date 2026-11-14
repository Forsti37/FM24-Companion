import { html, useState, useEffect, useApi, api, qs, Table, Pager, Loading, Err, PLink, Tags, Nat, MetaV, money, f1, go, label } from "../lib.js";

export function Clubs() {
  const [f, setF] = useState({ q: "", nation: "" });
  const [applied, setApplied] = useState(f);
  const [sort, setSort] = useState({ k: "top11_meta", dir: "desc" });
  const [offset, setOffset] = useState(0);
  const [res, setRes] = useState({});
  useEffect(() => {
    setRes((r) => ({ ...r, loading: true }));
    api("clubs?" + qs({ ...applied, sort: sort.k, offset, limit: 50 })).then((data) => setRes({ data }), (error) => setRes({ error }));
  }, [applied, sort, offset]);
  const fac = (c, k) => (c.facilities ? c.facilities[k] : null);
  const cols = [
    { k: "name", t: "Club", cls: "name", f: (c) => html`<a href="#/club/${c.id}">${c.name}</a>` },
    { k: "nation", t: "Nation", nosort: true },
    { k: "players", t: "Players", num: true },
    { k: "top11_meta", t: "Top-11 rating", num: true, f: (c) => html`<${MetaV} v=${c.top11_meta}/>`, title: "Mean rating of the club's 11 best players" },
    { k: "best_peak", t: "Best peak", num: true, f: (c) => html`<${MetaV} v=${c.best_peak}/>` },
    { k: "avg_ca", t: "Ø CA", num: true }, { k: "top_ca", t: "Top CA", num: true }, { k: "avg_age", t: "Ø age", num: true },
    { k: "training", t: "Training", num: true, nosort: true, f: (c) => fac(c, "training") ?? "–" },
    { k: "youth", t: "Youth", num: true, nosort: true, f: (c) => fac(c, "youth_facilities") ?? "–" },
    { k: "founded", t: "Founded", num: true, nosort: true },
  ];
  return html`
    <form class="card" style="margin-bottom:14px" onSubmit=${(e) => { e.preventDefault(); setOffset(0); setApplied({ ...f }); }}>
      <div class="toolbar" style="margin:0">
        <label class="f grow">Club<input value=${f.q} onInput=${(e) => setF({ ...f, q: e.target.value })} placeholder="search by name"/></label>
        <label class="f">Nation<input value=${f.nation} onInput=${(e) => setF({ ...f, nation: e.target.value })} placeholder="e.g. Austria"/></label>
        <button class="btn primary" type="submit">Search</button>
        <span class="small mute">Reputation and league aren't decoded yet; squad strength comes from the players' Meta.</span>
      </div>
    </form>
    ${res.error ? html`<${Err} e=${res.error}/>` : !res.data ? html`<${Loading}/>` : html`
      <${Pager} total=${res.data.total} offset=${offset} limit=${50} onChange=${setOffset} noun="clubs"/>
      <${Table} cols=${cols} rows=${res.data.rows} sort=${sort} serverSort=${(n) => { setOffset(0); setSort(n); }} onRow=${(c) => go("/club/" + c.id)}/>
      <${Pager} total=${res.data.total} offset=${offset} limit=${50} onChange=${setOffset} noun="clubs"/>`}`;
}

export function Club({ id }) {
  const { data, error, loading } = useApi("club?id=" + id);
  if (loading) return html`<${Loading}/>`;
  if (error) return html`<${Err} e=${error}/>`;
  const c = data.club || {}, st = data.stats || {}, F = c.finances || {};
  const cols = [
    { k: "name", t: "Player", cls: "name", f: (p) => html`<${PLink} p=${p}/><${Tags} p=${p}/>` },
    { k: "age", t: "Age", num: true }, { k: "positions", t: "Pos", f: (p) => p.positions.join(" ") },
    { k: "nation", t: "Nation", f: (p) => html`<${Nat} p=${p}/>` },
    { k: "ca", t: "CA", num: true }, { k: "pa", t: "PA", num: true }, { k: "cap", t: "Cap", num: true, title: "CA where his growth stops: PA, or lower under FM's hidden development ceiling (1-5)", f: (r) => html`${r.cap ?? "–"}${r.dev_ceiling ? html`<span class=${"small " + (r.dev_ceiling <= 2 ? "neg" : "mute")}> ·${r.dev_ceiling}</span>` : null}` },
    { k: "meta", t: "Meta", num: true, f: (p) => html`<${MetaV} v=${p.meta}/>` },
    { k: "peak", t: "Peak", num: true, f: (p) => html`<${MetaV} v=${p.peak}/>` },
  ];
  return html`
    <div class="row" style="margin-bottom:14px"><h2 style="margin:0">${c.name}</h2><span class="pill">${c.nation || "–"}</span>
      ${c.founded ? html`<span class="pill">founded ${c.founded}</span>` : null}</div>
    <div class="grid g3" style="margin-bottom:14px">
      <div class="card"><h3>Squad</h3><div class="grid g2">
        <div class="stat"><b>${st.players ?? "–"}</b><span>players</span></div><div class="stat"><b>${f1(st.top11_meta)}</b><span>top-11 rating</span></div>
        <div class="stat"><b>${st.avg_ca ?? "–"}</b><span>Ø CA</span></div><div class="stat"><b>${st.avg_age ?? "–"}</b><span>Ø age</span></div></div></div>
      <div class="card"><h3>Facilities</h3>${c.facilities ? Object.entries(c.facilities).map(([k, v]) => html`
        <div class="row small" style="margin:4px 0"><span style="width:130px">${label(k)}</span><div class="bar grow"><i style="width:${v * 5}%"></i></div><b style="width:22px;text-align:right">${v}</b></div>`)
        : html`<div class="mute">not read</div>`}</div>
      <div class="card"><h3>Finances</h3>${F.balance_gbp != null ? html`
        <div class="small">Balance <b>${money(F.balance_gbp)}</b></div><div class="small">Transfer budget <b>${money(F.transfer_budget_gbp)}</b></div>
        <div class="small">Wages <b>${money(F.wage_spend_gbp_week, true)}</b> of ${money(F.wage_budget_gbp_week, true)}</div>`
        : html`<div class="mute small">FM only keeps detailed finances for some clubs.</div>`}</div>
    </div>
    <${Table} cols=${cols} rows=${data.players} sort=${{ k: "meta", dir: "desc" }} onRow=${(p) => go("/player/" + p.uid)}/>`;
}
