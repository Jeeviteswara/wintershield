import React, { useState } from "react";
import { api } from "../api.js";
import { Badge, Flash, itemLabel, timeAgo, volunteerName, zoneName } from "./common.jsx";

const FACTOR_NAMES = { urgency: "Urgency 40%", exposure: "Cold 25%", waiting: "Waiting 20%", unmet: "Unmet 15%" };

export default function Coordinator({ data, refresh }) {
  const [plan, setPlan] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);

  async function run(label, fn) {
    setBusy(label);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ type: "bad", text: e.message });
    } finally {
      setBusy("");
      refresh();
    }
  }

  const preview = () => run("preview", async () => {
    setResult(null);
    setPlan(await api.allocate(true));
  });

  const confirm = () => run("confirm", async () => {
    const r = await api.allocate(false);
    setResult(r);
    setPlan(null);
    setMsg({ type: r.conflicts ? "warn" : "good",
      text: `${r.committed} deliveries reserved${r.conflicts ? `, ${r.conflicts} skipped because stock changed` : ""}.` });
  });

  const override = (r) => {
    const band = window.prompt("Set priority band: High, Elevated or Normal (leave empty to clear)", r.effectiveBand);
    if (band === null) return;
    const clean = band.trim();
    if (!clean) return run("override", () => api.override(r.requestId, { band: null }));
    const reason = window.prompt("Reason for the change (recorded in the activity log)");
    if (!reason) return;
    run("override", () => api.override(r.requestId, { band: clean, reason }));
  };

  const taskAction = (t, action, extra = {}) =>
    run(`task-${t.taskId}`, () => api.taskAction(t.taskId, { action, actor: "coordinator", ...extra }));

  const reset = () => {
    const key = window.prompt("Demo key (set during sam deploy) - this reloads all demo data");
    if (key) run("reset", async () => {
      await api.reset(key);
      setPlan(null);
      setResult(null);
      setMsg({ type: "good", text: "Demo data reloaded." });
    });
  };

  const s = data.summary;
  const freeVols = data.volunteers.filter((v) => v.availability === "available" && !v.activeTaskId);

  return (
    <div className="grid">
      <Flash msg={msg} />

      <section className="stats">
        <Stat label="High-priority open" value={s.openHighPriority} tone="hot" />
        <Stat label="Open requests" value={s.openRequests} />
        <Stat label="Items in stock" value={s.stockAvailable} />
        <Stat label="Volunteers free" value={s.volunteersFree} />
        <Stat label="Pending deliveries" value={s.pendingDeliveries} />
      </section>

      <section className="card wide">
        <div className="card-head">
          <h2>Zones and weather</h2>
          <button className="ghost" disabled={!!busy} onClick={() => run("weather", api.refreshWeather)}>
            {busy === "weather" ? "Refreshing…" : "Refresh weather"}
          </button>
        </div>
        <div className="zones">
          {data.zones.map((z) => (
            <div key={z.zoneId} className="zone">
              <strong>{z.name}</strong>
              {z.weather ? (
                <>
                  <span className="temp">{Number(z.weather.tempC).toFixed(1)}°C</span>
                  <Badge kind={z.weatherFreshness}>
                    {z.weatherFreshness === "stale" ? "Stale" : "Live"} · {z.weather.source} · {timeAgo(z.weather.observedAt)}
                  </Badge>
                </>
              ) : (
                <Badge kind="missing">Weather unavailable</Badge>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="card wide">
        <div className="card-head">
          <h2>Priority queue</h2>
          <span className="muted">Score = 100 × (0.40 urgency + 0.25 cold + 0.20 waiting + 0.15 unmet)</span>
        </div>
        <table>
          <thead>
            <tr><th>Priority</th><th>Request</th><th>Zone</th><th>Items</th><th>Status</th><th>Why</th><th></th></tr>
          </thead>
          <tbody>
            {data.requests.map((r) => (
              <tr key={r.requestId} className={["Open", "Partial"].includes(r.status) ? "" : "dim"}>
                <td>
                  <Badge kind={r.effectiveBand}>{r.effectiveBand}</Badge>
                  <div className="score">{r.score}</div>
                </td>
                <td>
                  <div>{r.description}</div>
                  <div className="muted small">{r.requestId} · {timeAgo(r.createdAt)}</div>
                </td>
                <td>{zoneName(data, r.zoneId)}</td>
                <td>
                  {itemLabel(data, r.itemType)}
                  <div className="muted small">{r.qtyAllocated}/{r.qtyRequested} allocated · {r.qtyDelivered} delivered</div>
                </td>
                <td><Badge kind={r.status}>{r.status}</Badge></td>
                <td>
                  <div className="factors">
                    {Object.entries(r.factors).map(([k, v]) => (
                      <span key={k} className="factor" title={FACTOR_NAMES[k]}>
                        <span className="bar"><span style={{ width: `${v * 100}%` }} /></span>
                        {FACTOR_NAMES[k].split(" ")[0]}
                      </span>
                    ))}
                  </div>
                  <div className="muted small">{r.reasons.join(" · ")}</div>
                </td>
                <td><button className="link" onClick={() => override(r)}>Override</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card wide">
        <div className="card-head">
          <h2>Allocation</h2>
          <div className="row">
            <button disabled={!!busy} onClick={preview}>{busy === "preview" ? "Working…" : "Preview allocation"}</button>
            {plan && plan.lines.length > 0 && (
              <button className="primary" disabled={!!busy} onClick={confirm}>
                {busy === "confirm" ? "Reserving…" : `Confirm ${plan.lines.length} deliveries`}
              </button>
            )}
          </div>
        </div>
        {!plan && !result && (
          <p className="muted">Preview shows what the system suggests. Nothing is reserved until you confirm,
            and stock is re-checked inside a DynamoDB transaction when you do.</p>
        )}
        {plan && <PlanTable data={data} lines={plan.lines} />}
        {plan && plan.lines.length === 0 && <p className="muted">Nothing to allocate: no open requests have stock available.</p>}
        {result && <PlanTable data={data} lines={result.results} showResult />}
        {(plan?.unmet?.length > 0 || result?.unmet?.length > 0) && (
          <div className="unmet">
            <strong>Unmet demand after this run:</strong>{" "}
            {(plan || result).unmet.map((u) => `${u.unmet} × ${itemLabel(data, u.itemType)} (${u.requestId})`).join(", ")}
          </div>
        )}
      </section>

      <section className="card">
        <h2>Inventory</h2>
        {data.inventory.map((i) => {
          const total = i.availableQty + i.reservedQty + i.deliveredQty || 1;
          return (
            <div key={i.itemType} className="inv">
              <div className="inv-head"><strong>{i.label}</strong><span>{i.availableQty} available</span></div>
              <div className="stack" aria-label={`${i.availableQty} available, ${i.reservedQty} reserved, ${i.deliveredQty} delivered`}>
                <span className="s-avail" style={{ width: `${(i.availableQty / total) * 100}%` }} />
                <span className="s-res" style={{ width: `${(i.reservedQty / total) * 100}%` }} />
                <span className="s-del" style={{ width: `${(i.deliveredQty / total) * 100}%` }} />
              </div>
              <div className="muted small">{i.reservedQty} reserved · {i.deliveredQty} delivered</div>
            </div>
          );
        })}
      </section>

      <section className="card">
        <h2>Delivery tasks</h2>
        {data.tasks.length === 0 && <p className="muted">No tasks yet. Confirm an allocation to create them.</p>}
        {data.tasks.map((t) => (
          <div key={t.taskId} className="task">
            <div>
              <strong>{t.qty} × {itemLabel(data, t.itemType)}</strong> → {zoneName(data, t.zoneId)}
              <div className="muted small">
                {t.taskId} · {t.volunteerId ? volunteerName(data, t.volunteerId) : "No volunteer"} · {timeAgo(t.updatedAt)}
              </div>
            </div>
            <div className="row">
              <Badge kind={t.status}>{t.status}</Badge>
              {["Unassigned", "Assigned"].includes(t.status) && freeVols.length > 0 && (
                <select aria-label="Assign volunteer" value="" disabled={!!busy}
                  onChange={(e) => taskAction(t, "assign", { volunteerId: e.target.value })}>
                  <option value="">{t.volunteerId ? "Reassign…" : "Assign…"}</option>
                  {freeVols.map((v) => <option key={v.volunteerId} value={v.volunteerId}>{v.displayName}</option>)}
                </select>
              )}
              {["Unassigned", "Assigned", "In Progress"].includes(t.status) && (
                <button className="link" disabled={!!busy} onClick={() => taskAction(t, "cancel")}>Cancel</button>
              )}
            </div>
          </div>
        ))}
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Activity</h2>
          <button className="link" onClick={reset} disabled={!!busy}>Reset demo data</button>
        </div>
        <ul className="activity">
          {data.activity.map((a) => (
            <li key={a.eventId}>
              <span className="muted small">{timeAgo(a.timestamp)} · {a.actorType}</span>
              <div>{a.details}</div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Stat({ label, value, tone }) {
  return (
    <div className={`stat ${tone || ""}`}>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

function PlanTable({ data, lines, showResult }) {
  if (!lines.length) return null;
  return (
    <table>
      <thead>
        <tr><th>Request</th><th>Zone</th><th>Give</th><th>Still unmet</th><th>Volunteer</th>{showResult && <th>Result</th>}</tr>
      </thead>
      <tbody>
        {lines.map((l) => (
          <tr key={l.requestId + (l.taskId || "")}>
            <td><Badge kind={l.band}>{l.band}</Badge> {l.requestId}</td>
            <td>{l.zoneName}</td>
            <td>{l.qty} × {itemLabel(data, l.itemType)}</td>
            <td>{l.unmetAfter > 0 ? <Badge kind="partial">{l.unmetAfter} short</Badge> : "—"}</td>
            <td>{l.volunteerName || <span className="muted">None free (task stays unassigned)</span>}</td>
            {showResult && <td><Badge kind={l.result === "committed" ? "delivered" : "stale"}>{l.result}</Badge>
              {l.note && <div className="muted small">{l.note}</div>}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
