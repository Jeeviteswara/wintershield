import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import Shell from "../components/Shell.jsx";
import Icon from "../components/icons.jsx";
import RiskMap, { REGION_INK } from "../components/RiskMap.jsx";
import { BandPill, Empty, Flash, Panel, RiskPill, Spinner, StatCard, StatusPill, clock, duration, timeAgo, useInterval, LoadFailed } from "../components/ui.jsx";

const band = (s) => (s >= 70 ? "High" : s >= 40 ? "Elevated" : "Normal");
const WAITING = ["PENDING", "PARTIAL", "ALLOCATED"];
const REGION_IDS = ["north", "east", "west", "south"];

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
const Sim = ({ on }) => (on ? <span className="pill sim sm">SIM</span> : null);

export default function HQApp({ user, onSignOut }) {
  const [page, setPage] = useState("overview");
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
  const realMoving = data?.regions.some((r) => r.ongoing.some((o) => !o.simulated && o.status !== "DELIVERED"));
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
  const byId = Object.fromEntries(regions.map((r) => [r.branch.branchId, r]));
  const total = (k) => regions.reduce((s, r) => s + (r.summary[k] || 0), 0);
  const sim = data.simulation;
  const nav = [
    { id: "overview", label: "All regions", icon: "grid" },
    ...REGION_IDS.map((id) => ({ id, label: `${byId[id]?.branch.name || id} region`, icon: "pin", badge: byId[id]?.summary.active || null })),
    { id: "partners", label: "Delivery partners", icon: "truck" },
    { id: "history", label: "Completed orders", icon: "history" },
    { id: "activity", label: "Activity by region", icon: "pulse" },
  ];
  const region = byId[page];
  const titles = {
    overview: ["WinterShield India", "4 regions · orders are ranked and delivered only inside their own region · dispatch is automatic"],
    partners: ["Delivery partners", "Fixed partners in each region. The system gives each free partner the highest-priority order."],
    history: ["Completed orders", "Every confirmed and cancelled order, kept permanently."],
    activity: ["Activity by region", "Everything the system and customers did, newest first."],
  };
  const [title, subtitle] = region
    ? [`${region.branch.name} region`, `${region.branch.hub} hub · active orders ranked by priority score`]
    : titles[page];

  const simPanel = (
    <Panel title="Live simulation" icon="play" className="sim-bar" action={
      <div className="row">
        {running ? <span className="live-dot">Running · {Math.round((Date.now() - startedAt) / 1000)}s</span> : null}
        <button className="btn primary" disabled={running} onClick={start}>
          <Icon name="play" size={16} />{sim.orders ? "Run again" : "Start simulation"}</button>
        <button className="btn ghost danger" disabled={running || (!sim.orders && !sim.partners)} onClick={clear}>Clear</button>
      </div>}>
      <p className="muted">5 simulated customers in each region place orders (20 in total) and 3 simulated partners per region
        deliver them. The real backend scores every order, reserves stock, gives each free partner the highest-priority order in
        its region and moves deliveries along. Simulated customers confirm receipt automatically. Everything simulated is
        marked <span className="pill sim sm">SIM</span> and Clear removes only that.</p>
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
          Each partner moved straight on to the next highest-priority order in its region.</div>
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
            {regions.map((r) => <RegionBoard key={r.branch.branchId} region={r} onOpen={() => setPage(r.branch.branchId)} />)}
          </div>
          <div className="grid hq-top">
            <Panel title="India: regions and cold risk" icon="pin" className="span-2">
              <RiskMap cities={data.cities} regions={regions.map((r) => r.branch)} grid={data.map} defaultMode="regions" height={460} />
            </Panel>
            <Panel title="Live activity" icon="spark">
              <Feed items={data.feed.slice(0, 30)} showRegion />
            </Panel>
          </div>
        </div>
      )}

      {region && (
        <div className="stack">
          <div className="stats six">
            <StatCard icon="list" tone="blue" label="Active orders" value={region.summary.active} />
            <StatCard icon="alert" tone="red" label="High priority" value={region.summary.highPriority} />
            <StatCard icon="clock" tone="amber" label="Waiting" value={region.summary.waiting} />
            <StatCard icon="truck" tone="violet" label="Being delivered" value={region.summary.delivering} />
            <StatCard icon="check" tone="green" label="Completed" value={region.summary.completedTotal} />
            <StatCard icon="users" tone="blue" label="Partners available" value={`${region.summary.partnersFree}/${region.summary.partnersTotal}`} />
          </div>
          <RegionBoard region={region} detailed />
          <div className="grid hq-top">
            <Panel title="Stock at the hub" icon="box">
              <table className="table compact">
                <thead><tr><th>Item</th><th>Available</th><th>Reserved</th><th>Delivered</th></tr></thead>
                <tbody>{region.inventory.map((i) => (
                  <tr key={i.itemType}><td>{i.label}</td><td><b>{i.availableQty}</b></td><td>{i.reservedQty || 0}</td><td>{i.deliveredQty || 0}</td></tr>
                ))}</tbody>
              </table>
            </Panel>
            <Panel title={`${region.branch.name} activity`} icon="pulse" className="span-2">
              <Feed items={region.activity} />
            </Panel>
          </div>
        </div>
      )}

      {page === "partners" && <PartnersPage regions={regions} />}
      {page === "history" && <HistoryPage regions={regions} />}

      {page === "activity" && (
        <div className="grid regions-grid">
          {regions.map((r) => (
            <Panel key={r.branch.branchId} title={`${r.branch.name} region`} icon="pulse"
              action={<span className="muted small">{r.activity.length} latest</span>}>
              <RegionDot id={r.branch.branchId} />
              <Feed items={r.activity} color={REGION_INK[r.branch.branchId]} />
            </Panel>
          ))}
        </div>
      )}
    </Shell>
  );
}

function Feed({ items, showRegion, color }) {
  if (!items.length) return <Empty icon="spark">No activity yet. Start the simulation or wait for a customer order.</Empty>;
  return (
    <ul className="activity">{items.map((a) => {
      const simulated = String(a.details).startsWith("[Sim] ");
      return (
        <li key={`${a.branchId}-${a.sk}`}>
          <span className="act-icon" style={{ color: color || REGION_INK[a.branchId] }}><Icon name="pulse" size={14} /></span>
          <div><span>{simulated && <span className="pill sim sm">SIM</span>}{simulated ? a.details.slice(6) : a.details}</span>
            <small>{showRegion && a.region ? `${a.region} · ` : ""}{timeAgo(a.timestamp)}</small></div>
        </li>
      );
    })}</ul>
  );
}

function RegionDot({ id }) {
  return <span className="region-bar" style={{ background: REGION_INK[id] }} />;
}

function RegionBoard({ region, onOpen, detailed }) {
  const now = useServerNow();
  const b = region.branch;
  const open = [...region.waiting, ...region.ongoing].sort((a, z) => scoreOf(z) - scoreOf(a));
  const nextUp = region.waiting[0]; // backend already sorts the queue by priority
  const byId = Object.fromEntries(open.map((o) => [o.orderId, o]));

  return (
    <Panel className="region-card board">
      <RegionDot id={b.branchId} />
      <header className="region-head">
        <div>
          <h2 style={{ color: REGION_INK[b.branchId] }}>{b.name} region</h2>
          <small className="muted">{b.hub} hub{b.weather ? ` · ${Math.round(b.weather.tempC)}°C now, ${Math.round(b.weather.minFeelsC)}°C tonight` : ""}</small>
        </div>
        <div className="region-stats">
          <span><b>{region.summary.waiting}</b> waiting</span>
          <span><b>{region.summary.delivering}</b> being delivered</span>
          {region.summary.awaitingConfirmation > 0 && <span><b>{region.summary.awaitingConfirmation}</b> awaiting confirmation</span>}
          <span><b>{region.summary.completedTotal}</b> completed</span>
          <span><b>{region.summary.partnersFree}/{region.summary.partnersTotal}</b> partners free</span>
          <RiskPill risk={b.risk} small />
          {onOpen && <button className="btn ghost sm" onClick={onOpen}>Open region<Icon name="chevron" size={14} /></button>}
        </div>
      </header>

      <div className="board-grid">
        <div>
          <h3 className="board-title">Priority stack <small className="muted">active orders, highest score first</small></h3>
          {!open.length ? <Empty icon="list">No active orders in this region.</Empty> : (
            <table className="table compact stack-table">
              <thead><tr><th>Rank</th><th>Customer</th><th>City</th><th>Items</th>{detailed && <th>People</th>}<th>Urgency</th><th>Score</th><th>Status</th><th>Partner</th></tr></thead>
              <tbody>
                {open.map((o, i) => (
                  <tr key={o.orderId} className={`${o === nextUp ? "next-up" : ""} row-${band(scoreOf(o)).toLowerCase()}`}>
                    <td className="rank">{i + 1}</td>
                    <td className="nowrap"><strong>{o.customerName}</strong><Sim on={o.simulated} />
                      <div className="mono muted">{o.orderId}</div></td>
                    <td>{o.cityName}</td>
                    <td className="items">{o.lines.map((l) => <div key={l.itemType}>{l.qty} × {l.label}</div>)}</td>
                    {detailed && <td>{o.people}</td>}
                    <td><span className={`pill sm ${URG[o.urgency]?.[1] || "gray"}`}>{URG[o.urgency]?.[0] || o.urgency}</span></td>
                    <td><ScoreCell value={scoreOf(o)} band={isWaiting(o) ? o.effectiveBand : band(scoreOf(o))} /></td>
                    <td><StatusPill status={o.status} />{o === nextUp && <div className="next-tag">Next to dispatch</div>}</td>
                    <td className="nowrap">{o.partnerName || <span className="muted">In queue</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div>
          <h3 className="board-title">Active deliveries <small className="muted">partners auto-assigned by priority</small></h3>
          {!region.partners.length ? <Empty icon="users">No delivery partners in this region.</Empty> : (
            <ul className="lanes">
              {region.partners.map((p) => <PartnerLane key={p.partnerId} p={p} order={byId[p.activeOrderId]} now={now}
                waiting={region.waiting.some((o) => !!o.simulated === !!p.simulated)} />)}
            </ul>
          )}
        </div>
      </div>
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

function PartnerLane({ p, order, now, waiting }) {
  let stage = null, pct = 0, label = "";
  if (order?.status === "ASSIGNED") {
    const el = (now - new Date(order.assignedAt || order.updatedAt).getTime()) / 1000;
    stage = 0; pct = Math.min(100, (el / 1.5) * 100); label = "Loading items at the hub";
  } else if (order?.status === "ON_THE_WAY") {
    const el = (now - new Date(order.departedAt).getTime()) / 1000, eta = order.etaSeconds || 12;
    stage = 1; pct = Math.min(100, (el / eta) * 100);
    label = el >= eta ? "Arriving…" : `${duration(eta - el)} to ${order.cityName}${order.distanceKm && !order.simulated ? ` (${order.distanceKm} km)` : ""}`;
  }
  const done = p.deliveries || 0;
  const state = order ? (order.status === "ASSIGNED" ? "Assigned" : "On the way")
    : p.availability !== "available" ? "Off duty" : waiting ? "Free · next order coming" : "Free";
  return (
    <li className={`lane ${order ? "busy" : "free"}`}>
      <div className="lane-head">
        <span className="avatar sm">{p.name[0]}</span>
        <div><strong>{p.name}</strong><Sim on={p.simulated} />
          <small className="muted">{done} deliver{done === 1 ? "y" : "ies"} done</small></div>
        <span className={`pill sm ${order ? "violet" : p.availability === "available" ? "green" : "gray"}`}>{state}</span>
      </div>
      {order ? (
        <>
          <div className="lane-dest"><Icon name="pin" size={14} />{order.customerName} · {order.cityName}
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

function PartnersPage({ regions }) {
  return (
    <div className="grid regions-grid">
      {regions.map((r) => {
        const orders = Object.fromEntries(r.ongoing.map((o) => [o.orderId, o]));
        return (
          <Panel key={r.branch.branchId} title={`${r.branch.name} region`} icon="truck"
            action={<span className="muted small">{r.summary.partnersFree} of {r.summary.partnersTotal} free</span>}>
            <RegionDot id={r.branch.branchId} />
            <table className="table compact">
              <thead><tr><th>Partner</th><th>Status</th><th>Current delivery</th><th>Done</th></tr></thead>
              <tbody>{r.partners.map((p) => {
                const o = orders[p.activeOrderId];
                return (
                  <tr key={p.partnerId}>
                    <td className="nowrap"><strong>{p.name}</strong><Sim on={p.simulated} /></td>
                    <td>{o ? <StatusPill status={o.status} /> : <span className="pill green sm">Free</span>}</td>
                    <td>{o ? <>{o.customerName} · {o.cityName}<div className="muted small">{itemsText(o, "allocated")}</div></> : <span className="muted">—</span>}</td>
                    <td>{p.deliveries || 0}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </Panel>
        );
      })}
    </div>
  );
}

function HistoryPage({ regions }) {
  const [region, setRegion] = useState("");
  const [showSim, setShowSim] = useState(true);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => {
    try { setRows((await api.hqHistory(region)).orders); setErr(""); } catch (e) { setErr(e.message); }
  }, [region]);
  useEffect(() => { setRows(null); load(); }, [load]);
  useInterval(load, 15000);
  const list = (rows || []).filter((o) => showSim || !o.simulated);

  return (
    <Panel title="Order history" icon="history" action={
      <div className="row">
        <select value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Region">
          <option value="">All regions</option>
          {regions.map((r) => <option key={r.branch.branchId} value={r.branch.branchId}>{r.branch.name}</option>)}
        </select>
        <label className="check inline"><input type="checkbox" checked={showSim} onChange={(e) => setShowSim(e.target.checked)} />Show simulated</label>
      </div>}>
      {err && <div className="flash bad">{err}</div>}
      {!rows ? <Spinner /> : !list.length ? <Empty icon="history">No completed orders yet.</Empty> : (
        <table className="table compact">
          <thead><tr><th>Confirmed</th><th>Order</th><th>Customer</th><th>City · region</th><th>Products delivered</th><th>Score</th><th>Partner</th><th>Status</th></tr></thead>
          <tbody>{list.map((o) => {
            const s = Math.round(o.scoreAtDispatch ?? o.scoreAtIntake ?? 0);
            return (
              <tr key={o.orderId}>
                <td className="nowrap">{clock(o.acknowledgedAt || o.updatedAt)}<div className="muted small">placed {clock(o.createdAt)}</div></td>
                <td className="mono">{o.orderId}<Sim on={o.simulated} /></td>
                <td>{o.customerName}</td>
                <td>{o.cityName}<div className="muted small">{o.region}</div></td>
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
