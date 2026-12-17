import React, { useState } from "react";
import { api } from "../api.js";
import { Badge, Flash, itemLabel, timeAgo, zoneName } from "./common.jsx";

export default function Volunteer({ data, refresh }) {
  const [vid, setVid] = useState(data.volunteers[0]?.volunteerId || "");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const me = data.volunteers.find((v) => v.volunteerId === vid);
  const tasks = data.tasks.filter((t) => t.volunteerId === vid);
  const active = tasks.filter((t) => ["Assigned", "In Progress"].includes(t.status));
  const past = tasks.filter((t) => !["Assigned", "In Progress"].includes(t.status));

  async function act(t, action) {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.taskAction(t.taskId, { action, actor: "volunteer" });
      setMsg({ type: "good", text: r.details });
    } catch (e) {
      setMsg({ type: "bad", text: e.message });
    } finally {
      setBusy(false);
      refresh();
    }
  }

  return (
    <div className="narrow">
      <Flash msg={msg} />
      <div className="card">
        <label>I am
          <select value={vid} onChange={(e) => setVid(e.target.value)}>
            {data.volunteers.map((v) => <option key={v.volunteerId} value={v.volunteerId}>{v.displayName}</option>)}
          </select>
        </label>
        {me && <p className="muted">Home zone: {zoneName(data, me.zoneId)} · {me.availability}</p>}
      </div>

      <div className="card">
        <h2>My current task</h2>
        {active.length === 0 && <p className="muted">Nothing assigned right now.</p>}
        {active.map((t) => (
          <div key={t.taskId} className="vtask">
            <div className="vtask-main">
              <div className="big">{t.qty} × {itemLabel(data, t.itemType)}</div>
              <div>Deliver to <strong>{zoneName(data, t.zoneId)}</strong></div>
              <div className="muted small">Request {t.requestId} · assigned {timeAgo(t.assignedAt)}</div>
            </div>
            <Badge kind={t.status}>{t.status}</Badge>
            <div className="row">
              {t.status === "Assigned" && <button className="primary" disabled={busy} onClick={() => act(t, "start")}>Start delivery</button>}
              <button className="primary" disabled={busy} onClick={() => act(t, "deliver")}>Mark delivered</button>
            </div>
          </div>
        ))}
      </div>

      {past.length > 0 && (
        <div className="card">
          <h2>Earlier</h2>
          {past.map((t) => (
            <div key={t.taskId} className="task">
              <div>{t.qty} × {itemLabel(data, t.itemType)} → {zoneName(data, t.zoneId)}</div>
              <Badge kind={t.status}>{t.status}</Badge>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
