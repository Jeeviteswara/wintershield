import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import Shell from "../components/Shell.jsx";
import Icon from "../components/icons.jsx";
import RiskMap, { REGION_INK } from "../components/RiskMap.jsx";
import { BandPill, Empty, Flash, Panel, RiskPill, Spinner, StatCard, StatusPill, clock, duration, timeAgo, useInterval, LoadFailed } from "../components/ui.jsx";

const band = (s) => (s >= 70 ? "High" : s >= 40 ? "Elevated" : "Normal");
const WAITING = ["PENDING", "PARTIAL", "ALLOCATED"];

// Server clock (timestamps come from Lambda), corrected for any difference with this browser's clock.
let clockOffset = 0;
function useServerNow(ms = 250) {
  const [now, setNow] = useState(Date.now() + clockOffset);
  useEffect(() => { const id = setInterval(() => setNow(Date.now() + clockOffset), ms); return () => clearInterval(id); }, [ms]);
  return now;
}
const URG = { tonight: ["Tonight", "red"], soon: ["2 days", "amber"], week: ["This week", "blue"] };
const STAGES = [["ASSIGNED", "Assigned"], ["ON_THE_WAY", "On the way"], ["DELIVERED", "Delivered"], ["COMPLETED", "Completed"]];
const isWaiting = (o) => WAITING.includes(o.status);
const scoreOf = (o) => Math.round(isWaiting(o) ? o.score ?? 0 : o.scoreAtDispatch ?? o.score ?? o.scoreAtIntake ?? 0);
const itemsText = (o, key = "qty") => o.lines.map((l) => `${l[key] ?? l.qty} × ${l.label}`).join(", ");
const place = (o) => o.localityName || o.cityName;
const Sim = ({ on }) => (on ? <span className="pill sim sm">SIM</span> : null);

export default function HQApp({ user, onSignOut }) {
  const [page, setPage] = useState("overview");
  const [picked, setPicked] = useState({}); // region id -> chosen branch id
  const [data, setData] = useState(null);
  const [msg, setMsg] = useState(null);
  const [running, setRunning] = useState(false);
  const [startedAt, setStartedAt] = useState(null);
  const [result, setResult] = useState(null);
  const busy = useRef(false);

  const load = useCallback(async () => {
    try {
      const t0 = Date.now();
      const d = await api.hqOverview();
      if (d.serverTime) clockOffset = new Date(d.serverTime).getTime() - (t0 + Date.now()) / 2;
      setData(d);
    } catch (e) { setMsg({ type: "bad", text: e.message }); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const snaps = useMemo(() => (data ? data.regions.flatMap((r) => r.branches) : []), [data]);
  const realMoving = snaps.some((b) => b.ongoing.some((o) => !o.simulated && o.status !== "DELIVERED"));
  useInterval(() => { if (!running) load(); }, realMoving ? 4000 : 10000);

  // While the simulation runs, move it forward every 2 s using the real backend delivery engine.
  useInterval(async () => {
    if (!running || busy.current) return;
    busy.current = true;
    try {
      const r = await api.hqSimulate("tick");
      await load();
      if (r.done) {
        setRunning(false);
        setResult({ seconds: Math.round((Date.now() - startedAt) / 1000), orders: r.orders });
      }
    } catch (e) { setMsg({ type: "bad", text: e.message }); setRunning(false); }
    finally { busy.current = false; }
  }, 2000);

  async function start() {
    busy.current = true;
    setMsg(null); setResult(null);
    try {
      await api.hqSimulate("start");
      await load();
      setStartedAt(Date.now());
      setRunning(true);
    } catch (e) { setMsg({ type: "bad", text: e.message }); }
    finally { busy.current = false; }
  }

  async function clear() {
    if (!window.confirm("Remove the simulated orders, simulated partners and simulation log entries? Real orders are not touched.")) return;
    setRunning(false); setResult(null);
    try { await api.hqSimulate("clear"); await load(); setMsg({ type: "good", text: "Simulation cleared. Real orders, partners and history were not changed." }); }
    catch (e) { setMsg({ type: "bad", text: e.message }); }
  }

  if (!data) return msg ? <LoadFailed msg={msg} onRetry={() => { setMsg(null); load(); }} onSignOut={onSignOut} /> : <div className="center"><Spinner /></div>;
  const regions = data.regions;
  const byId = Object.fromEntries(regions.map((r) => [r.region.regionId, r]));
  const total = (k) => regions.reduce((s, r) => s + (r.summary[k] || 0), 0);
  const sim = data.simulation;
  const branches = snaps.map((b) => b.branch);
  const openBranch = (regionId, branchId) => { setPicked((p) => ({ ...p, [regionId]: branchId })); setPage(regionId); };
  const nav = [
    { id: "overview", label: "All regions", icon: "grid" },
    ...regions.map((r) => ({ id: r.region.regionId, label: `${r.region.name} region`, icon: "pin", badge: r.summary.active || null })),
    { id: "partners", label: "Delivery partners", icon: "truck" },
    { id: "history", label: "Completed orders", icon: "history" },
    { id: "activity", label: "Activity by region", icon: "pulse" },
  ];
  const region = byId[page];
  const titles = {
    overview: ["WinterShield India", `4 regions · ${branches.filter((b) => b.cityId).length} branches · each order goes to the customer's nearest branch`],
    partners: ["Delivery partners", "3 fixed partners per branch. The system gives each free partner the highest-priority order in its branch."],
    history: ["Completed orders", "Every confirmed and cancelled order, kept permanently."],
    activity: ["Activity by region", "Everything the system and customers did, newest first."],
  };
  const [title, subtitle] = region
    ? [`${region.region.name} region`, `${region.branches.length} branches · pick a branch to see its own queue, partners and stock`]
    : titles[page];

  const simPanel = (
    <Panel title="Live simulation" icon="play" className="sim-bar" action={
      <div className="row">
        {running ? <span className="live-dot">Running · {Math.round((Date.now() - startedAt) / 1000)}s</span> : null}
        <button className="btn primary" disabled={running} onClick={start}>
          <Icon name="play" size={16} />{sim.orders ? "Run again" : "Start simulation"}</button>
        <button className="btn ghost danger" disabled={running || (!sim.orders && !sim.partners)} onClick={clear}>Clear</button>
      </div>}>
      <p className="muted">5 simulated customers in each region place orders (20 in total). Each order goes to the branch nearest
        its city, and every branch that receives orders gets 3 simulated partners. The real backend scores every order, reserves
        the branch's stock, gives each free partner the highest-priority order in its branch and moves deliveries along.
        Simulated customers confirm receipt automatically. Everything simulated is marked <span className="pill sim sm">SIM</span> and
        Clear removes only that.</p>
      <div className="stage-legend">
        <span className="pill amber">Waiting in queue</span><Icon name="chevron" size={14} />
        {STAGES.map(([k, l], i) => <React.Fragment key={k}><span className="pill violet">{l}</span>{i < 3 && <Icon name="chevron" size={14} />}</React.Fragment>)}
        <span className="muted small">Loading ~1.5 s · trip 10–15 s · receipt ~3 s</span>
      </div>
      {sim.orders > 0 && (
        <div className="progress-line">
          <div className="bar"><span style={{ width: `${(sim.completed / sim.orders) * 100}%` }} /></div>
          <b>{sim.completed}/{sim.orders}</b> simulated orders completed
        </div>
      )}
      {result && (
        <div className="flash good">Simulation complete: all {result.orders} orders delivered and confirmed in {result.seconds} seconds.
          Each partner moved straight on to the next highest-priority order in its branch.</div>
      )}
    </Panel>
  );

  return (
    <Shell user={{ ...user, roleLabel: "Main admin" }} nav={nav} page={page} onNavigate={setPage} onSignOut={onSignOut}
      title={title} subtitle={subtitle}
      actions={<button className="icon-btn" aria-label="Refresh" onClick={load}><Icon name="refresh" /></button>}>
      <Flash msg={msg} onClose={() => setMsg(null)} />

      {page === "overview" && (
        <div className="stack">
          <div className="stats six">
            <StatCard icon="list" tone="blue" label="Active orders" value={total("active")} />
            <StatCard icon="alert" tone="red" label="High priority" value={total("highPriority")} />
            <StatCard icon="clock" tone="amber" label="Waiting" value={total("waiting")} />
            <StatCard icon="truck" tone="violet" label="Being delivered" value={total("delivering")}
              hint={total("awaitingConfirmation") ? `${total("awaitingConfirmation")} awaiting customer confirmation` : null} />
            <StatCard icon="check" tone="green" label="Completed" value={total("completedTotal")} />
            <StatCard icon="users" tone="blue" label="Partners available" value={`${total("partnersFree")}/${total("partnersTotal")}`} />
          </div>
          {simPanel}
          <div className="stack">
            {regions.map((r) => <RegionBoard key={r.region.regionId} region={r} onOpen={(bid) => openBranch(r.region.regionId, bid)} />)}
          </div>
          <div className="grid hq-top">
            <Panel title="India: regions, branches and cold risk" icon="pin" className="span-2">
              <RiskMap cities={data.cities} depots={branches.filter((b) => b.cityId)} grid={data.map} defaultMode="regions" height={460} />
            </Panel>
            <Panel title="Live activity" icon="spark">
              <Feed items={data.feed.slice(0, 30)} showWhere />
            </Panel>
          </div>
        </div>
      )}

      {region && <RegionPage region={region} branchId={picked[region.region.regionId]} map={data}
        onPick={(bid) => setPicked((p) => ({ ...p, [region.region.regionId]: bid }))} />}

      {page === "partners" && <PartnersPage regions={regions} />}
      {page === "history" && <HistoryPage regions={regions} />}

      {page === "activity" && (
        <div className="grid regions-grid">
          {regions.map((r) => {
            const items = r.branches.flatMap((b) => b.activity.map((a) => ({ ...a, branchLabel: b.branch.label })))
              .sort((a, z) => (a.sk < z.sk ? 1 : -1)).slice(0, 40);
            return (
              <Panel key={r.region.regionId} title={`${r.region.name} region`} icon="pulse"
                action={<span className="muted small">{items.length} latest</span>}>
                <RegionDot id={r.region.regionId} />
                <Feed items={items} color={REGION_INK[r.region.regionId]} showWhere />
              </Panel>
            );
          })}
        </div>
      )}
    </Shell>
  );
}

function Feed({ items, showWhere, color }) {
  if (!items.length) return <Empty icon="spark">No activity yet. Start the simulation or wait for a customer order.</Empty>;
  return (
    <ul className="activity">{items.map((a) => {
      const simulated = String(a.details).startsWith("[Sim] ");
      return (
        <li key={`${a.branchId}-${a.sk}`}>
          <span className="act-icon" style={{ color: color || REGION_INK[String(a.branchId).split("-")[0]] }}><Icon name="pulse" size={14} /></span>
          <div><span>{simulated && <span className="pill sim sm">SIM</span>}{simulated ? a.details.slice(6) : a.details}</span>
            <small>{showWhere && a.branchLabel ? `${a.branchLabel} · ` : ""}{timeAgo(a.timestamp)}</small></div>
        </li>
      );
    })}</ul>
  );
}

function RegionDot({ id }) {
  return <span className="region-bar" style={{ background: REGION_INK[id] }} />;
}

function BranchTable({ region, onOpen, selected, limit }) {
  const [all, setAll] = useState(false);
  const sorted = limit ? [...region.branches].sort((a, z) => z.summary.active - a.summary.active || a.branch.label.localeCompare(z.branch.label))
    : region.branches;
  const rows = limit && !all ? sorted.slice(0, limit) : sorted;
  return (
    <>
    <table className="table compact branch-table">
      <thead><tr><th>Branch</th><th>Active</th><th>Waiting</th><th>Being delivered</th><th>Awaiting confirmation</th><th>Completed</th><th>Partners free</th><th>Stock left</th><th /></tr></thead>
      <tbody>{rows.map((b) => (
        <tr key={b.branch.branchId} className={`clickable ${selected === b.branch.branchId ? "picked" : ""}`} onClick={() => onOpen(b.branch.branchId)}>
          <td className="nowrap"><strong>{b.branch.label}</strong>{b.branch.cityId && <div className="muted small">{b.branch.state}</div>}</td>
          <td><b>{b.summary.active}</b></td><td>{b.summary.waiting}</td><td>{b.summary.delivering}</td>
          <td>{b.summary.awaitingConfirmation}</td><td>{b.summary.completedTotal}</td>
          <td>{b.summary.partnersFree}/{b.summary.partnersTotal}</td><td>{b.summary.stockAvailable}</td>
          <td><span className="link">Open<Icon name="chevron" size={13} /></span></td>
        </tr>
      ))}</tbody>
    </table>
    {limit && sorted.length > limit && (
      <button className="link show-all" onClick={() => setAll(!all)}>
        {all ? "Show fewer branches" : `Show all ${sorted.length} branches`}</button>
    )}
    </>
  );
}

// One region on the overview: its branches, then a combined priority stack and the partners now out on deliveries.
function RegionBoard({ region, onOpen }) {
  const now = useServerNow();
  const r = region.region;
  const open = region.branches.flatMap((b) => [...b.waiting, ...b.ongoing].map((o) => ({ ...o, _branch: b.branch.label })))
    .sort((a, z) => scoreOf(z) - scoreOf(a));
  const nextIds = new Set(region.branches.map((b) => b.waiting[0]?.orderId).filter(Boolean));
  const orders = Object.fromEntries(open.map((o) => [o.orderId, o]));
  const out = region.branches.flatMap((b) => b.partners.filter((p) => p.activeOrderId && orders[p.activeOrderId])
    .map((p) => ({ p, branch: b.branch.label })));
  return (
    <Panel className="region-card board">
      <RegionDot id={r.regionId} />
      <header className="region-head">
        <div>
          <h2 style={{ color: REGION_INK[r.regionId] }}>{r.name} region</h2>
          <small className="muted">{region.branches.filter((b) => b.branch.cityId).length} branches · click a branch to see its own queue</small>
        </div>
        <div className="region-stats">
          <span><b>{region.summary.waiting}</b> waiting</span>
          <span><b>{region.summary.delivering}</b> being delivered</span>
          {region.summary.awaitingConfirmation > 0 && <span><b>{region.summary.awaitingConfirmation}</b> awaiting confirmation</span>}
          <span><b>{region.summary.completedTotal}</b> completed</span>
          <span><b>{region.summary.partnersFree}/{region.summary.partnersTotal}</b> partners free</span>
        </div>
      </header>
      <BranchTable region={region} onOpen={onOpen} limit={5} />
      {open.length > 0 && (
        <div className="board-grid">
          <div>
            <h3 className="board-title">Priority stacks <small className="muted">all branches, highest score first; each branch serves its own queue</small></h3>
            <StackTable orders={open} nextIds={nextIds} showBranch />
          </div>
          <div>
            <h3 className="board-title">Active deliveries <small className="muted">{out.length} partner{out.length === 1 ? "" : "s"} out now</small></h3>
            {!out.length ? <Empty icon="truck">No partner is out right now.</Empty> : (
              <ul className="lanes">{out.map(({ p, branch }) => <PartnerLane key={p.partnerId} p={p} order={orders[p.activeOrderId]} now={now} branch={branch} />)}</ul>
            )}
          </div>
        </div>
      )}
    </Panel>
  );
}

function StackTable({ orders, nextIds, showBranch, detailed }) {
  return (
    <table className="table compact stack-table">
      <thead><tr><th>Rank</th><th>Customer</th><th>Area</th>{showBranch && <th>Branch</th>}<th>Items</th>{detailed && <th>People</th>}<th>Urgency</th><th>Score</th><th>Status</th><th>Partner</th></tr></thead>
      <tbody>
        {orders.map((o, i) => (
          <tr key={o.orderId} className={`${nextIds.has(o.orderId) ? "next-up" : ""} row-${band(scoreOf(o)).toLowerCase()}`}>
            <td className="rank">{i + 1}</td>
            <td className="nowrap"><strong>{o.customerName}</strong><Sim on={o.simulated} />
              <div className="mono muted">{o.orderId}</div></td>
            <td>{place(o)}{o.localityName && <div className="muted small">{o.localityTown || o.cityName}</div>}</td>
            {showBranch && <td className="nowrap">{o._branch}</td>}
            <td className="items">{o.lines.map((l) => <div key={l.itemType}>{l.qty} × {l.label}</div>)}</td>
            {detailed && <td>{o.people}</td>}
            <td><span className={`pill sm ${URG[o.urgency]?.[1] || "gray"}`}>{URG[o.urgency]?.[0] || o.urgency}</span></td>
            <td><ScoreCell value={scoreOf(o)} band={isWaiting(o) ? o.effectiveBand : band(scoreOf(o))} /></td>
            <td><StatusPill status={o.status} />{nextIds.has(o.orderId) && <div className="next-tag">Next to dispatch</div>}</td>
            <td className="nowrap">{o.partnerName || <span className="muted">In queue</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// A region page: pick one of its branches from the dropdown and see that branch's own queue, partners and stock.
function RegionPage({ region, branchId, onPick, map }) {
  const now = useServerNow();
  const busiest = [...region.branches].sort((a, z) => z.summary.active - a.summary.active)[0];
  const snap = region.branches.find((b) => b.branch.branchId === branchId) || busiest;
  const b = snap.branch;
  const open = [...snap.waiting, ...snap.ongoing].sort((a, z) => scoreOf(z) - scoreOf(a));
  const nextIds = new Set(snap.waiting[0] ? [snap.waiting[0].orderId] : []);
  const orders = Object.fromEntries(open.map((o) => [o.orderId, o]));
  const waitingFor = (p) => snap.waiting.some((o) => !!o.simulated === !!p.simulated);
  return (
    <div className="stack">
      <Panel className="branch-picker">
        <div className="row">
          <label className="field branch-select">Branch
            <select value={b.branchId} onChange={(e) => onPick(e.target.value)}>
              {region.branches.map((x) => (
                <option key={x.branch.branchId} value={x.branch.branchId}>
                  {x.branch.label} · {x.summary.active} active · {x.summary.partnersFree}/{x.summary.partnersTotal} partners free
                </option>
              ))}
            </select>
          </label>
          <div className="branch-meta">
            <strong>{b.label}</strong>
            <span className="muted small">{b.state ? `${b.state} · ` : ""}{b.weather ? `${Math.round(b.weather.tempC)}°C now, ${Math.round(b.weather.minFeelsC)}°C tonight` : "weather unavailable"}</span>
          </div>
          <RiskPill risk={b.risk} small />
        </div>
      </Panel>
      <div className="stats six">
        <StatCard icon="list" tone="blue" label="Active orders" value={snap.summary.active} />
        <StatCard icon="alert" tone="red" label="High priority" value={snap.summary.highPriority} />
        <StatCard icon="clock" tone="amber" label="Waiting" value={snap.summary.waiting} />
        <StatCard icon="truck" tone="violet" label="Being delivered" value={snap.summary.delivering} />
        <StatCard icon="check" tone="green" label="Completed" value={snap.summary.completedTotal} />
        <StatCard icon="users" tone="blue" label="Partners available" value={`${snap.summary.partnersFree}/${snap.summary.partnersTotal}`} />
      </div>
      <Panel className="region-card board">
        <RegionDot id={region.region.regionId} />
        <div className="board-grid">
          <div>
            <h3 className="board-title">{b.label} queue <small className="muted">active orders, highest score first</small></h3>
            {!open.length ? <Empty icon="list">No active orders at this branch.</Empty> : <StackTable orders={open} nextIds={nextIds} detailed />}
          </div>
          <div>
            <h3 className="board-title">{b.label} partners <small className="muted">auto-assigned by priority</small></h3>
            {!snap.partners.length ? <Empty icon="users">No delivery partners at this branch.</Empty> : (
              <ul className="lanes">{snap.partners.map((p) => <PartnerLane key={p.partnerId} p={p} order={orders[p.activeOrderId]} now={now} waiting={waitingFor(p)} />)}</ul>
            )}
          </div>
        </div>
      </Panel>
      <div className="grid hq-top">
        <Panel title={`${b.label} stock`} icon="box">
          <table className="table compact">
            <thead><tr><th>Item</th><th>Available</th><th>Reserved</th><th>Delivered</th></tr></thead>
            <tbody>{snap.inventory.map((i) => (
              <tr key={i.itemType}><td>{i.label}</td><td><b>{i.availableQty}</b></td><td>{i.reservedQty || 0}</td><td>{i.deliveredQty || 0}</td></tr>
            ))}</tbody>
          </table>
        </Panel>
        <Panel title={`${b.label} activity`} icon="pulse" className="span-2">
          <Feed items={snap.activity} />
        </Panel>
      </div>
      <Panel title={`${region.region.name} region: all branches`} icon="grid">
        <BranchTable region={region} onOpen={onPick} selected={b.branchId} />
      </Panel>
      <Panel title={`${region.region.name} region map`} icon="pin">
        <RiskMap cities={map.cities} depots={region.branches.map((x) => x.branch).filter((x) => x.cityId)} grid={map.map}
          focusRegion={region.region.regionId} defaultMode="regions" height={420} />
      </Panel>
    </div>
  );
}

function PartnersPage({ regions }) {
  return (
    <div className="grid regions-grid">
      {regions.map((r) => (
        <Panel key={r.region.regionId} title={`${r.region.name} region`} icon="truck"
          action={<span className="muted small">{r.summary.partnersFree} of {r.summary.partnersTotal} free</span>}>
          <RegionDot id={r.region.regionId} />
          <table className="table compact">
            <thead><tr><th>Partner</th><th>Branch</th><th>Status</th><th>Current delivery</th><th>Done</th></tr></thead>
            <tbody>{r.branches.flatMap((b) => {
              const orders = Object.fromEntries(b.ongoing.map((o) => [o.orderId, o]));
              return b.partners.map((p) => {
                const o = orders[p.activeOrderId];
                return (
                  <tr key={p.partnerId}>
                    <td className="nowrap"><strong>{p.name}</strong><Sim on={p.simulated} /></td>
                    <td className="nowrap">{b.branch.label}</td>
                    <td>{o ? <StatusPill status={o.status} /> : <span className="pill green sm">Free</span>}</td>
                    <td>{o ? <>{o.customerName} · {place(o)}<div className="muted small">{itemsText(o, "allocated")}</div></> : <span className="muted">—</span>}</td>
                    <td>{p.deliveries || 0}</td>
                  </tr>
                );
              });
            })}</tbody>
          </table>
        </Panel>
      ))}
    </div>
  );
}

function HistoryPage({ regions }) {
  const [region, setRegion] = useState("");
  const [branch, setBranch] = useState("");
  const [showSim, setShowSim] = useState(true);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try { setRows((await api.hqHistory(region, branch)).orders); setErr(""); } catch (e) { setErr(e.message); }
  }, [region, branch]);
  useEffect(() => { setRows(null); load(); }, [load]);
  useInterval(load, 15000);
  const list = (rows || []).filter((o) => showSim || !o.simulated);
  const branchOptions = regions.filter((r) => !region || r.region.regionId === region).flatMap((r) => r.branches.map((b) => b.branch));

  return (
    <Panel title="Order history" icon="history" action={
      <div className="row">
        <select value={region} onChange={(e) => { setRegion(e.target.value); setBranch(""); }} aria-label="Region">
          <option value="">All regions</option>
          {regions.map((r) => <option key={r.region.regionId} value={r.region.regionId}>{r.region.name}</option>)}
        </select>
        <select value={branch} onChange={(e) => setBranch(e.target.value)} aria-label="Branch">
          <option value="">All branches</option>
          {branchOptions.map((b) => <option key={b.branchId} value={b.branchId}>{b.label}</option>)}
        </select>
        <label className="check inline"><input type="checkbox" checked={showSim} onChange={(e) => setShowSim(e.target.checked)} />Show simulated</label>
      </div>}>
      {err && <div className="flash bad">{err}</div>}
      {!rows ? <Spinner /> : !list.length ? <Empty icon="history">No completed orders yet.</Empty> : (
        <table className="table compact">
          <thead><tr><th>Confirmed</th><th>Order</th><th>Customer</th><th>Area · city</th><th>Branch</th><th>Products delivered</th><th>Score</th><th>Partner</th><th>Status</th></tr></thead>
          <tbody>{list.map((o) => {
            const s = Math.round(o.scoreAtDispatch ?? o.scoreAtIntake ?? 0);
            return (
              <tr key={o.orderId}>
                <td className="nowrap">{clock(o.acknowledgedAt || o.updatedAt)}<div className="muted small">placed {clock(o.createdAt)}</div></td>
                <td className="mono">{o.orderId}<Sim on={o.simulated} /></td>
                <td>{o.customerName}</td>
                <td>{place(o)}<div className="muted small">{o.localityName ? `${o.localityTown || o.cityName} · ` : ""}{o.region}</div></td>
                <td className="nowrap">{o.branchLabel}</td>
                <td className="items">{o.lines.map((l) => <div key={l.itemType}>{l.delivered || 0} of {l.qty} × {l.label}</div>)}</td>
                <td><BandPill band={band(s)} score={s} /></td>
                <td>{o.partnerName || "—"}</td>
                <td><StatusPill status={o.status} /></td>
              </tr>
            );
          })}</tbody>
        </table>
      )}
    </Panel>
  );
}

function ScoreCell({ value, band: b }) {
  return (
    <div className="score-cell">
      <BandPill band={b} />
      <div className="score-num"><b>{value}</b><small>/100</small></div>
      <div className="score-bar"><span style={{ width: `${Math.min(100, value)}%` }} className={`b-${String(b).toLowerCase()}`} /></div>
    </div>
  );
}

function PartnerLane({ p, order, now, waiting, branch }) {
  let stage = null, pct = 0, label = "";
  if (order?.status === "ASSIGNED") {
    const el = (now - new Date(order.assignedAt || order.updatedAt).getTime()) / 1000;
    stage = 0; pct = Math.min(100, (el / 1.5) * 100); label = "Loading items at the branch";
  } else if (order?.status === "ON_THE_WAY") {
    const el = (now - new Date(order.departedAt).getTime()) / 1000, eta = order.etaSeconds || 12;
    stage = 1; pct = Math.min(100, (el / eta) * 100);
    label = el >= eta ? "Arriving…" : `${duration(eta - el)} to ${(order.localityName || order.cityName)}${order.distanceKm && !order.simulated ? ` (${order.distanceKm} km)` : ""}`;
  }
  const done = p.deliveries || 0;
  const state = order ? (order.status === "ASSIGNED" ? "Assigned" : "On the way")
    : p.availability !== "available" ? "Off duty" : waiting ? "Free · next order coming" : "Free";
  return (
    <li className={`lane ${order ? "busy" : "free"}`}>
      <div className="lane-head">
        <span className="avatar sm">{p.name[0]}</span>
        <div><strong>{p.name}</strong><Sim on={p.simulated} />
          <small className="muted">{branch ? `${branch} · ` : ""}{done} deliver{done === 1 ? "y" : "ies"} done</small></div>
        <span className={`pill sm ${order ? "violet" : p.availability === "available" ? "green" : "gray"}`}>{state}</span>
      </div>
      {order ? (
        <>
          <div className="lane-dest"><Icon name="pin" size={14} />{order.customerName} · {(order.localityName || order.cityName)}
            <span className="mono muted"> {order.orderId}</span></div>
          <div className="lane-items muted small">{itemsText(order, "allocated")} · score {scoreOf(order)}/100</div>
          <div className="lane-steps">
            {STAGES.map(([k, l], i) => <span key={k} className={i < stage ? "done" : i === stage ? "now" : ""}>{l}</span>)}
          </div>
          <div className={`track ${stage === 1 ? "go" : ""}`}>
            <span className="end start"><Icon name="box" size={13} /></span>
            <span className="road" />
            <span className="fill" style={{ width: `calc((100% - 44px) * ${stage === 1 ? pct / 100 : 0})` }} />
            <span className="truck" style={{ left: `calc(22px + (100% - 44px) * ${stage === 1 ? pct / 100 : 0})` }}><Icon name="truck" size={16} /></span>
            <span className="end finish"><Icon name="home" size={13} /></span>
          </div>
          <div className="lane-foot"><small>{label}</small>{stage === 0 && <div className="mini-bar"><span style={{ width: `${pct}%` }} /></div>}</div>
        </>
      ) : <p className="muted small lane-idle">{p.availability === "available"
        ? (waiting ? "Will be given the next highest-priority order." : p.simulated ? "No simulated orders waiting."
          : "No customer orders waiting. (Simulated orders go only to SIM partners.)") : "Not taking orders."}</p>}
    </li>
  );
}

