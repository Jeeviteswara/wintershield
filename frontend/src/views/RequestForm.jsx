import React, { useState } from "react";
import { api } from "../api.js";
import { Badge, Flash } from "./common.jsx";

const EMPTY = { zoneId: "", itemType: "", qty: 1, urgency: "soon", description: "", requesterName: "", consent: false };

export default function RequestForm({ data, refresh }) {
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [done, setDone] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => {
    const v = e.target.type === "checkbox" ? e.target.checked : e.target.value;
    setForm({ ...form, [k]: v });
    setErrors({ ...errors, [k]: undefined });
  };

  function validate() {
    const e = {};
    if (!form.zoneId) e.zoneId = "Choose a zone";
    if (!form.itemType) e.itemType = "Choose what is needed";
    const q = Number(form.qty);
    if (!Number.isInteger(q) || q < 1 || q > 500) e.qty = "Enter a whole number from 1 to 500";
    if (!form.description.trim()) e.description = "Describe the need in a few words";
    if (!form.consent) e.consent = "Consent is needed to store the request";
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    if (!validate()) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.createRequest({ ...form, qty: Number(form.qty) });
      setDone(r);
      setForm(EMPTY);
      refresh();
    } catch (e) {
      setMsg({ type: "bad", text: e.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="narrow">
      <Flash msg={msg} />
      {done && (
        <div className="card ack">
          <h2>Request received</h2>
          <p>Reference <strong>{done.requestId}</strong>. A coordinator will review it.</p>
          <p><Badge kind={done.effectiveBand}>{done.effectiveBand}</Badge> score {done.score} — {done.reasons.join(" · ")}</p>
          <button className="ghost" onClick={() => setDone(null)}>Submit another</button>
        </div>
      )}
      {!done && (
        <form className="card form" onSubmit={submit} noValidate>
          <h2>Request winter help</h2>
          <p className="muted">For the demo, use fictional names only. Don't enter phone numbers or addresses.</p>

          <label>Zone
            <select value={form.zoneId} onChange={set("zoneId")}>
              <option value="">Select…</option>
              {data.zones.map((z) => <option key={z.zoneId} value={z.zoneId}>{z.name}</option>)}
            </select>
            {errors.zoneId && <span className="err">{errors.zoneId}</span>}
          </label>

          <div className="two">
            <label>What is needed
              <select value={form.itemType} onChange={set("itemType")}>
                <option value="">Select…</option>
                {data.inventory.map((i) => <option key={i.itemType} value={i.itemType}>{i.label}</option>)}
              </select>
              {errors.itemType && <span className="err">{errors.itemType}</span>}
            </label>
            <label>Quantity
              <input type="number" min="1" max="500" value={form.qty} onChange={set("qty")} />
              {errors.qty && <span className="err">{errors.qty}</span>}
            </label>
          </div>

          <fieldset>
            <legend>How urgent?</legend>
            {[["routine", "This week"], ["soon", "Within a day"], ["urgent", "Tonight"]].map(([v, l]) => (
              <label key={v} className="radio">
                <input type="radio" name="urgency" value={v} checked={form.urgency === v} onChange={set("urgency")} /> {l}
              </label>
            ))}
          </fieldset>

          <label>Short description
            <textarea rows="3" maxLength="280" value={form.description} onChange={set("description")}
              placeholder="e.g. 12 people sleeping at the bus stand, no blankets" />
            {errors.description && <span className="err">{errors.description}</span>}
          </label>

          <label>Your name (optional)
            <input maxLength="60" value={form.requesterName} onChange={set("requesterName")} />
          </label>

          <label className="radio">
            <input type="checkbox" checked={form.consent} onChange={set("consent")} />
            I agree that this request is stored so relief volunteers can respond.
          </label>
          {errors.consent && <span className="err">{errors.consent}</span>}

          <button className="primary" type="submit" disabled={busy}>{busy ? "Sending…" : "Submit request"}</button>
        </form>
      )}
    </div>
  );
}
