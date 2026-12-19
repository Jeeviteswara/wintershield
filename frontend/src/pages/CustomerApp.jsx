import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import Shell from "../components/Shell.jsx";
import Icon from "../components/icons.jsx";
import RiskMap from "../components/RiskMap.jsx";
import { Empty, Flash, Panel, RiskPill, Spinner, StatusPill, URGENCY, clock, duration, timeAgo, useInterval } from "../components/ui.jsx";

const STEPS = [
  ["PENDING", "Order placed"], ["ALLOCATED", "Items reserved"], ["ASSIGNED", "Partner assigned"],
  ["ON_THE_WAY", "On the way"], ["DELIVERED", "Delivered"], ["COMPLETED", "Received"],
];
const STEP_INDEX = { PENDING: 0, PARTIAL: 0, ALLOCATED: 1, ASSIGNED: 2, ON_THE_WAY: 3, DELIVERED: 4, COMPLETED: 5 };
const MOVING = ["ASSIGNED", "ON_THE_WAY"];

// Delivery times come from the server, so correct for any difference between its clock and this device's.
let clockOffset = 0;
function useServerNow(active) {
  const [now, setNow] = useState(Date.now() + clockOffset);
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(Date.now() + clockOffset), 500);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

export default function CustomerApp({ user, network, onSignOut }) {
  const [page, setPage] = useState("order");
  const [orders, setOrders] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = useCallback(async () => {
    try {
      const t0 = Date.now();
      const d = await api.myOrders();
      if (d.serverTime) clockOffset = new Date(d.serverTime).getTime() - (t0 + Date.now()) / 2;
      setOrders(d);
    } catch (e) { setMsg({ type: "bad", text: e.message }); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const current = orders?.current || [];
  const moving = current.some((o) => MOVING.includes(o.status));
  const soon = current.some((o) => o.status === "ASSIGNED" || (o.status === "ON_THE_WAY" &&
    (Date.now() + clockOffset - new Date(o.departedAt).getTime()) / 1000 > (o.etaSeconds || 0) - 120));
  useInterval(load, soon ? 4000 : moving ? 30000 : 15000); // refresh faster when something is about to change

  const nav = [
    { id: "order", label: "New order", icon: "plus" },
    { id: "current", label: "Active orders", icon: "bag", badge: current.length || null },
    { id: "history", label: "Order history", icon: "history" },
  ];
  const titles = { order: ["Request winter relief", "Your order goes to the WinterShield branch nearest to you, with its own stock and delivery partners."],
    current: ["Active orders", "Waiting, assigned, on the way, or delivered and waiting for you to confirm."],
    history: ["Order history", "Orders you confirmed as received, and cancelled orders. Kept permanently."] };

  return (
    <Shell user={{ ...user, roleLabel: "Customer" }} nav={nav} page={page} onNavigate={setPage} onSignOut={onSignOut}
      title={titles[page][0]} subtitle={titles[page][1]}
      actions={<button className="btn ghost" onClick={load}><Icon name="refresh" size={16} />Refresh</button>}>
      <Flash msg={msg} onClose={() => setMsg(null)} />
      {page === "order" && (
        <OrderForm network={network} openCount={current.length} defaultName={user.name && !user.name.includes("@") ? user.name : ""}
          onPlaced={(o) => { setMsg({ type: "good", text: `Order ${o.orderId} placed with the ${o.region} region for ${o.city}. Priority score: ${o.scoreAtIntake ?? "—"}/100.` }); load(); setPage("current"); }} />
      )}
      {page === "current" && (orders ? (
        current.length ? <div className="stack">{current.map((o) => (
          <OrderCard key={o.orderId} order={o} onChanged={(t) => { setMsg(t); load(); }} />
        ))}</div> : <Empty icon="bag">No active orders. Place one from “New order”.</Empty>
      ) : <Spinner />)}
      {page === "history" && (orders ? (
        orders.history.length ? (
          <Panel>
            <table className="table">
              <thead><tr><th>Order date</th><th>Order ID</th><th>City</th><th>Products</th><th>Status</th><th>Confirmed received</th></tr></thead>
              <tbody>{orders.history.map((o) => (
                <tr key={o.orderId}>
                  <td className="nowrap">{clock(o.createdAt)}</td>
                  <td className="mono">{o.orderId}</td><td>{o.locality || o.city}<div className="muted small">{o.branchName} · {o.region} region</div></td>
                  <td>{o.lines.map((l) => <div key={l.itemType}>{o.status === "COMPLETED" ? `${l.delivered || 0} of ${l.qty}` : l.qty} × {l.label}</div>)}</td>
                  <td><StatusPill status={o.status} /></td>
                  <td className="nowrap">{o.acknowledgedAt ? clock(o.acknowledgedAt) : "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          </Panel>
        ) : <Empty icon="history">Nothing here yet. Orders move here once you confirm you received them.</Empty>
      ) : <Spinner />)}
    </Shell>
  );
}

// Turning coordinates into a town name uses BigDataCloud's free reverse-geocoding service (no key needed).
const GEO_URL = "https://api.bigdatacloud.net/data/reverse-geocode-client";
const CITY_ALIAS = { bangalore: "bengaluru", bombay: "mumbai", calcutta: "kolkata", madras: "chennai", trivandrum: "thiruvananthapuram",
  cochin: "kochi", vizag: "visakhapatnam", hubli: "hubballi", "new delhi": "delhi", gurgaon: "gurugram" };
const normName = (n) => { const s = String(n || "").toLowerCase().replace(/\s+(city|district)$/, "").trim(); return CITY_ALIAS[s] || s; };
const normState = (n) => {
  let s = String(n || "").toLowerCase().replace(/&/g, " and ").replace(/\s+/g, " ").trim();
  for (const p of ["national capital territory of ", "nct of ", "state of ", "union territory of "]) if (s.startsWith(p)) s = s.slice(p.length);
  return s;
};
async function lookupTown(lat, lon) {
  const r = await fetch(`${GEO_URL}?latitude=${lat}&longitude=${lon}&localityLanguage=en`);
  if (!r.ok) throw new Error("lookup failed");
  const d = await r.json();
  if (d.countryCode && d.countryCode !== "IN") return { outside: true, country: d.countryName };
  // locality is the most specific place (e.g. Kolathur); city is the town it belongs to (e.g. Chennai)
  const town = d.city || d.locality || "", areaName = d.locality || d.city || "";
  return { name: town, area: areaName, state: d.principalSubdivision || "" };
}

function kmBetween(a, b, c, d) {
  const r = Math.PI / 180, x = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(x));
}

function nearest(cities, lat, lon) {
  let best = null, bestD = Infinity;
  for (const b of cities) {
    const d = (b.lat - lat) ** 2 + ((b.lon - lon) * Math.cos((lat * Math.PI) / 180)) ** 2;
    if (d < bestD) { bestD = d; best = b; }
  }
  return best;
}

function OrderForm({ network, openCount, onPlaced, defaultName }) {
  const cities = network?.cities || [];
  const regions = network?.regions || [];
  const items = network?.items || [];
  const [cityId, setCityId] = useState("");
  const [qty, setQty] = useState({});
  const [form, setForm] = useState({ customerName: defaultName || "", urgency: "tonight", people: 1, phone: "", address: "", note: "", consent: false });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [locMsg, setLocMsg] = useState("");
  const [locality, setLocality] = useState(null); // the customer's own town, when "Use my location" found it
  const city = cities.find((c) => c.cityId === cityId);
  const region = regions.find((r) => r.branchId === city?.region);
  const set = (k, v) => { setForm({ ...form, [k]: v }); setErrors({ ...errors, [k]: undefined }); };
  const total = Object.values(qty).reduce((s, v) => s + v, 0);
  const groups = useMemo(() => items.reduce((g, i) => ({ ...g, [i.group]: [...(g[i.group] || []), i] }), {}), [items]);

  const bump = (t, d) => {
    setQty((q) => ({ ...q, [t]: Math.max(0, Math.min(50, (q[t] || 0) + d)) }));
    setErrors((e) => ({ ...e, items: undefined }));
  };

  const locate = () => {
    if (!navigator.geolocation) return setLocMsg("Location isn't available in this browser.");
    setLocMsg("Finding your area…");
    navigator.geolocation.getCurrentPosition(async (p) => {
      const lat = p.coords.latitude, lon = p.coords.longitude;
      let town = null;
      try { town = await lookupTown(lat, lon); } catch { town = null; }
      if (town?.outside) { setLocality(null); return setLocMsg(`You seem to be in ${town.country}. WinterShield delivers only within India.`); }
      const regionId = town?.state ? network?.stateRegions?.[normState(town.state)] : null;
      const pool = regionId ? cities.filter((c) => c.region === regionId) : cities;
      const exact = town?.name && pool.find((c) => normName(c.name) === normName(town.name));
      const c = exact || nearest(pool, lat, lon);
      if (!c) return setLocMsg("Couldn't match your location. Choose your city instead.");
      setCityId(c.cityId);
      // Your area and a position rounded to about 1 km pick the nearest branch and measure the trip.
      const area = town?.area || town?.name || `Near ${c.name}`;
      const townName = town?.name || c.name;
      setLocality({ name: area, town: townName, state: town?.state || c.state, lat: Math.round(lat * 100) / 100, lon: Math.round(lon * 100) / 100 });
      const where = area !== townName ? `${area}, ${townName}` : townName;
      setLocMsg(town?.name ? `You're in ${where}${town.state ? `, ${town.state}` : ""}.` + (exact ? "" : ` Nearest WinterShield city: ${c.name}.`)
        : `Nearest WinterShield city: ${c.name}. (We couldn't look up your area's name.)`);
    }, () => setLocMsg("Couldn't get your location. Choose your city instead."), { timeout: 10000 });
  };

  // The branch that will handle the order: the nearest one in the region, to the customer's area or chosen city
  const dest = locality ? [locality.lat, locality.lon] : city ? [city.lat, city.lon] : null;
  const myBranch = dest && (network?.branches || []).filter((b) => b.region === city?.region)
    .map((b) => ({ ...b, km: kmBetween(b.lat, b.lon, dest[0], dest[1]) })).sort((a, z) => a.km - z.km)[0];

  async function submit(e) {
    e.preventDefault();
    const er = {};
    if (!cityId) er.cityId = "Choose your city";
    if (form.customerName.trim().length < 2) er.customerName = "Enter the name the partner should ask for";
    if (!total) er.items = "Add at least one item";
    if (!/^[6-9]\d{9}$/.test(form.phone.replace(/[\s-]/g, "").replace(/^\+91/, ""))) er.phone = "Enter a 10-digit mobile number";
    if (form.address.trim().length < 8) er.address = "Add an address or landmark the partner can find";
    const people = Number(form.people);
    if (!Number.isInteger(people) || people < 1 || people > 100) er.people = "Enter 1 to 100";
    if (!form.consent) er.consent = "Please agree so the branch can deliver to you";
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    try {
      const lines = Object.entries(qty).filter(([, v]) => v > 0).map(([itemType, v]) => ({ itemType, qty: v }));
      const o = await api.placeOrder({ cityId, lines, ...form, people, ...(locality ? { locality } : {}) });
      setQty({}); setForm({ ...form, note: "", consent: false });
      onPlaced(o);
    } catch (err) {
      setErrors({ submit: err.message });
    } finally { setBusy(false); }
  }

  return (
    <div className="grid order-grid">
      <form className="panel form" onSubmit={submit} noValidate>
        <div className="field">
          <span className="field-label">City</span>
          <div className="row">
            <select value={cityId} onChange={(e) => { setCityId(e.target.value); setLocality(null); setLocMsg(""); setErrors({ ...errors, cityId: undefined }); }}>
              <option value="">Choose your city…</option>
              {regions.map((r) => (
                <optgroup key={r.branchId} label={`${r.name} region (${r.hub} hub)`}>
                  {cities.filter((c) => c.region === r.branchId).sort((a, b) => a.name.localeCompare(b.name))
                    .map((c) => <option key={c.cityId} value={c.cityId}>{c.name}, {c.state}</option>)}
                </optgroup>
              ))}
            </select>
            <button type="button" className="btn ghost" onClick={locate}><Icon name="locate" size={16} />Use my location</button>
          </div>
          {locMsg && <small className="muted">{locMsg}</small>}
          {locality && <small className="muted">To find your area, your position was sent once to BigDataCloud. WinterShield keeps only the
            area name and a position rounded to about 1 km, to pick your nearest branch and estimate the trip.</small>}
          {errors.cityId && <span className="err">{errors.cityId}</span>}
          {myBranch && <small className="nearest-branch"><Icon name="pin" size={14} />Your nearest branch: <b>{myBranch.name} branch</b>
            ({region?.name} region), about {Math.max(1, Math.round(myBranch.km * 1.25))} km away by road. Its own stock and delivery partners serve your order.</small>}
        </div>

        <div className="field">
          <span className="field-label">What do you need?</span>
          {Object.entries(groups).map(([g, list]) => (
            <div key={g} className="item-group">
              <small className="muted">{g}</small>
              {list.map((i) => (
                <div key={i.itemType} className={`item-row ${qty[i.itemType] ? "on" : ""}`}>
                  <span>{i.label}</span>
                  <div className="stepper">
                    <button type="button" aria-label={`Less ${i.label}`} onClick={() => bump(i.itemType, -1)}><Icon name="minus" size={14} /></button>
                    <output aria-live="polite">{qty[i.itemType] || 0}</output>
                    <button type="button" aria-label={`More ${i.label}`} onClick={() => bump(i.itemType, 1)}><Icon name="plus" size={14} /></button>
                  </div>
                </div>
              ))}
            </div>
          ))}
          {errors.items && <span className="err">{errors.items}</span>}
        </div>

        <div className="field">
          <span className="field-label">How soon?</span>
          <div className="segmented">
            {Object.entries(URGENCY).map(([v, l]) => (
              <button type="button" key={v} className={form.urgency === v ? "on" : ""} onClick={() => set("urgency", v)}>{l}</button>
            ))}
          </div>
        </div>

        <label className="field">Your name
          <input autoComplete="name" maxLength="60" placeholder="e.g. Arjun Sharma" value={form.customerName}
            onChange={(e) => set("customerName", e.target.value)} />
          {errors.customerName && <span className="err">{errors.customerName}</span>}
        </label>
        <div className="two">
          <label className="field">People this is for
            <input type="number" min="1" max="100" value={form.people} onChange={(e) => set("people", e.target.value)} />
            {errors.people && <span className="err">{errors.people}</span>}
          </label>
          <label className="field">Mobile number
            <input inputMode="tel" placeholder="98765 43210" value={form.phone} onChange={(e) => set("phone", e.target.value)} />
            {errors.phone && <span className="err">{errors.phone}</span>}
          </label>
        </div>
        <label className="field">Delivery address or landmark
          <textarea rows="2" maxLength="200" placeholder="e.g. Night shelter behind ISBT gate 2" value={form.address}
            onChange={(e) => set("address", e.target.value)} />
          {errors.address && <span className="err">{errors.address}</span>}
        </label>
        <label className="field">Anything the team should know? (optional)
          <textarea rows="2" maxLength="280" value={form.note} onChange={(e) => set("note", e.target.value)} />
        </label>
        <label className="check">
          <input type="checkbox" checked={form.consent} onChange={(e) => set("consent", e.target.checked)} />
          I agree to share my phone and address with the branch and the assigned delivery partner for this order.
        </label>
        {errors.consent && <span className="err">{errors.consent}</span>}
        {errors.submit && <div className="flash bad">{errors.submit}</div>}
        {openCount >= 3 && <div className="flash warn">You have 3 open orders. You can place another once one is finished.</div>}
        <button className="btn primary block" disabled={busy || openCount >= 3}>
          {busy ? "Placing order…" : `Place order${total ? ` · ${total} item${total > 1 ? "s" : ""}` : ""}`}
        </button>
      </form>

      <div className="stack">
        <Panel title={city ? `${city.name} tonight` : "Cold risk tonight"} icon="thermo">
          {city ? (
            <div className="city-now">
              <div><span className="big">{Math.round(city.tempC ?? 0)}°C</span><small>now</small></div>
              <div><span className="big">{Math.round(city.minFeelsC ?? 0)}°C</span><small>feels like tonight</small></div>
              <RiskPill risk={city.risk} />
            </div>
          ) : <p className="muted">Choose your city, or tap a dot on the map.</p>}
          <RiskMap cities={cities} regions={regions} depots={network?.branches} grid={network?.map} selectedId={cityId} onSelect={(id) => { setCityId(id); setLocality(null); setLocMsg(""); }}
            focusRegion={city?.region} height={440} />
        </Panel>
        <p className="muted small">Your region ranks every order with a priority score out of 100: how soon you need it (40%),
          tonight's cold in your city (25%), how long you've waited (20%) and how much is still unmet (15%). A delivery partner is
          assigned automatically to the highest-priority order as soon as one is free. You can cancel an order within 1 hour of
          placing it, as long as it hasn't been delivered. In an emergency, call 112.</p>
      </div>
    </div>
  );
}

function OrderCard({ order, onChanged }) {
  const [busy, setBusy] = useState(false);
  const now = useServerNow(MOVING.includes(order.status) || order.canCancel);
  const cancelLeft = order.cancelUntil ? (new Date(order.cancelUntil).getTime() - now) / 1000 : 0;
  const showCancel = order.canCancel && cancelLeft > 0;
  const step = STEP_INDEX[order.status] ?? 0;
  const short = order.lines.reduce((s, l) => s + (l.qty - (l.allocated || 0)), 0);
  const when = (status) => order.timeline.find((t) => t.status === status || (status === "ALLOCATED" && t.status === "PARTIAL"))?.at;

  async function act(fn, text) {
    setBusy(true);
    try { await fn(); onChanged({ type: "good", text }); } catch (e) { onChanged({ type: "bad", text: e.message }); }
    finally { setBusy(false); }
  }

  return (
    <article className="panel order-card">
      <header className="order-head">
        <div>
          <strong>{order.locality || order.city}{order.locality && order.localityTown ? `, ${order.localityTown}` : ""} · {order.region} region</strong>
          <div className="muted small">Handled by the {order.branchName}</div>
          <span className="muted mono"> · {order.orderId}</span>
          <div className="muted small">Placed {timeAgo(order.createdAt)} · {URGENCY[order.urgency]}
            {order.people ? ` · ${order.people} ${order.people > 1 ? "people" : "person"}` : ""}
            {order.scoreAtIntake !== undefined && order.scoreAtIntake !== null ? ` · priority score ${Math.round(order.scoreAtIntake)}/100` : ""}</div>
        </div>
        <StatusPill status={order.status} />
      </header>
      <ol className="steps">
        {STEPS.map(([s, label], i) => (
          <li key={s} className={i < step ? "done" : i === step ? "now" : ""}>
            <span className="step-dot">{i < step ? <Icon name="check" size={12} /> : i + 1}</span>
            <span>{label}</span>
            {when(s) && i <= step && <small>{clock(when(s))}</small>}
          </li>
        ))}
      </ol>
      <div className="order-items">
        {order.lines.map((l) => (
          <div key={l.itemType}><span>{l.label}</span><span>{l.allocated || 0}/{l.qty} reserved</span></div>
        ))}
      </div>
      {order.status === "PARTIAL" && <p className="muted small">The branch has reserved part of your order and is waiting for more stock.</p>}
      {short > 0 && ["ASSIGNED", "ON_THE_WAY", "DELIVERED"].includes(order.status) &&
        <p className="muted small">{short} item{short > 1 ? "s were" : " was"} out of stock and couldn't be sent.</p>}
      {order.travelSeconds && !["DELIVERED", "COMPLETED"].includes(order.status) && (
        <p className="muted small"><Icon name="clock" size={14} /> Estimated trip from the {order.branchName}:
          about {duration(order.travelSeconds)}{order.distanceKm ? ` for ${order.distanceKm} km by road` : ""}.
          This is an estimate from distance; there is no live traffic data.</p>
      )}
      {order.partnerName && <Progress order={order} now={now} />}
      {order.status === "ALLOCATED" && <p className="muted small">Your items are reserved. All partners in your region are busy;
        the next free partner is assigned to the highest-priority order.</p>}
      {order.status === "DELIVERED" && <div className="flash warn">Your partner has marked this order delivered. Please confirm
        once you have it. It moves to your history after you confirm.</div>}
      <div className="row end">
        {showCancel && <span className="muted small cancel-left">You can cancel for another {duration(cancelLeft > 60 ? Math.floor(cancelLeft / 60) * 60 : cancelLeft)}</span>}
        {showCancel && <button className="btn ghost danger" disabled={busy}
          onClick={() => window.confirm(MOVING.includes(order.status)
            ? `${order.partnerName} is already assigned. Cancel anyway? The items go back to the hub and the partner moves on to the next order.`
            : "Cancel this order? Your reserved items go back to the hub's stock.")
            && act(() => api.cancelMine(order.orderId), "Order cancelled. It's now in your history.")}>Cancel order</button>}
        {order.canAcknowledge && <button className="btn primary" disabled={busy}
          onClick={() => act(() => api.acknowledge(order.orderId), "Thanks for confirming. The order is now in your history.")}>
          <Icon name="check" size={16} />I Received My Order</button>}
      </div>
    </article>
  );
}

function Progress({ order, now }) {
  let pct = 0, text = "";
  if (order.status === "ASSIGNED") {
    text = `${order.partnerName} is loading your items at the hub`;
  } else if (order.status === "ON_THE_WAY" && order.departedAt) {
    const dep = new Date(order.departedAt).getTime(), el = (now - dep) / 1000, eta = order.etaSeconds || 30;
    pct = Math.min(100, (el / eta) * 100);
    const arrive = new Date(dep + eta * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    text = el >= eta ? `${order.partnerName} is arriving` :
      `${order.partnerName} is on the way · about ${duration(eta - el)} left (arrives around ${arrive})`;
  } else {
    pct = 100;
    text = `Delivered by ${order.partnerName}${order.deliveredAt ? ` at ${clock(order.deliveredAt)}` : ""}`;
  }
  return (
    <div className="cust-progress">
      <p className="partner-line"><Icon name="truck" size={16} />{text}</p>
      <div className={`track ${order.status === "ON_THE_WAY" ? "go" : ""}`}>
        <span className="end start"><Icon name="box" size={13} /></span>
        <span className="road" />
        <span className="fill" style={{ width: `calc((100% - 44px) * ${pct / 100})` }} />
        <span className="truck" style={{ left: `calc(22px + (100% - 44px) * ${pct / 100})` }}><Icon name="truck" size={16} /></span>
        <span className="end finish"><Icon name="home" size={13} /></span>
      </div>
    </div>
  );
}
