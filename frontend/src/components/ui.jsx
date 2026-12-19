import React, { useEffect, useRef } from "react";
import Icon from "./icons.jsx";

export const RISK_COLOR = { Critical: "#ef4444", High: "#f97316", Moderate: "#eab308", Low: "#22c55e" };
export const RISK_ORDER = { Critical: 4, High: 3, Moderate: 2, Low: 1 };

export const STATUS = {
  PENDING: { label: "Waiting for stock", tone: "amber" },
  PARTIAL: { label: "Partly reserved", tone: "amber" },
  ALLOCATED: { label: "Ready to dispatch", tone: "blue" },
  ASSIGNED: { label: "Partner assigned", tone: "violet" },
  ON_THE_WAY: { label: "On the way", tone: "violet" },
  DELIVERED: { label: "Awaiting confirmation", tone: "green" },
  COMPLETED: { label: "Completed", tone: "green" },
  CANCELLED: { label: "Cancelled", tone: "gray" },
};

export const URGENCY = { tonight: "Today / tonight", soon: "Within 2 days", week: "This week" };

export function StatusPill({ status }) {
  const s = STATUS[status] || { label: status, tone: "gray" };
  return <span className={`pill ${s.tone}`}>{s.label}</span>;
}

export function BandPill({ band, score }) {
  if (!band) return null;
  return <span className={`pill band-${band.toLowerCase()}`}>{band}{score !== undefined ? ` · ${score}` : ""}</span>;
}

export function RiskPill({ risk, small }) {
  if (!risk) return <span className={`pill gray ${small ? "sm" : ""}`}>No data</span>;
  return (
    <span className={`pill risk ${small ? "sm" : ""}`} style={{ "--rc": RISK_COLOR[risk] }}>
      <span className="dot" />{risk}
    </span>
  );
}

export function StatCard({ icon, label, value, tone = "blue", hint }) {
  return (
    <div className={`stat tone-${tone}`}>
      <div className="stat-icon"><Icon name={icon} size={20} /></div>
      <div>
        <div className="stat-value">{value}</div>
        <div className="stat-label">{label}</div>
        {hint && <div className="stat-hint">{hint}</div>}
      </div>
    </div>
  );
}

export function Panel({ title, icon, action, children, className = "" }) {
  return (
    <section className={`panel ${className}`}>
      {(title || action) && (
        <header className="panel-head">
          <h2>{icon && <Icon name={icon} size={17} />}{title}</h2>
          {action}
        </header>
      )}
      {children}
    </section>
  );
}

export function Empty({ icon = "check", children }) {
  return <div className="empty"><Icon name={icon} size={22} /><p>{children}</p></div>;
}

export function Flash({ msg, onClose }) {
  if (!msg) return null;
  return (
    <div className={`flash ${msg.type}`} role="status">
      <span>{msg.text}</span>
      {onClose && <button className="icon-btn" aria-label="Dismiss" onClick={onClose}><Icon name="x" size={16} /></button>}
    </div>
  );
}

export function FactorBars({ factors }) {
  if (!factors) return null;
  const names = [["urgency", "Urgency"], ["exposure", "Cold"], ["waiting", "Waiting"], ["unmet", "Unmet"]];
  return (
    <div className="factors">
      {names.map(([k, l]) => (
        <span key={k} className="factor" title={`${l}: ${Math.round(factors[k] * 100)}%`}>
          <span className="fbar"><span style={{ width: `${factors[k] * 100}%` }} /></span>{l}
        </span>
      ))}
    </div>
  );
}

export function timeAgo(iso) {
  if (!iso) return "";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const h = Math.floor(mins / 60);
  if (h < 24) return `${h}h ${mins % 60}m ago`;
  return `${Math.floor(h / 24)}d ago`;
}

export function clock(iso) {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function itemsSummary(lines) {
  return lines.map((l) => `${l.qty} × ${l.label}`).join(", ");
}

export function useInterval(fn, ms) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    const id = setInterval(() => saved.current(), ms);
    return () => clearInterval(id);
  }, [ms]);
}

export function Spinner() {
  return <div className="spinner" role="status" aria-label="Loading" />;
}

export function LoadFailed({ msg, onRetry, onSignOut }) {
  return (
    <div className="center">
      <div className="panel load-failed">
        <h2>Couldn't load your dashboard</h2>
        <p className="muted">{msg?.text || "Something went wrong."}</p>
        <p className="muted small">If you were just moved to a new role or region, sign out and sign in again.</p>
        <div className="row">
          <button className="btn primary" onClick={onRetry}>Try again</button>
          <button className="btn" onClick={onSignOut}>Sign out</button>
        </div>
      </div>
    </div>
  );
}

// 42 -> "42 s", 750 -> "12 min 30 s", 26000 -> "7 h 13 min"
export function duration(seconds) {
  const t = Math.max(0, Math.round(seconds));
  if (t < 60) return `${t} s`;
  if (t < 3600) return `${Math.floor(t / 60)} min${t % 60 ? ` ${t % 60} s` : ""}`;
  const h = Math.floor(t / 3600), m = Math.round((t % 3600) / 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}

// Gold divider: a pulsing ✦ between two shimmering lines
export function Divider() {
  return <div className="gold-divider" aria-hidden="true"><span className="ln" /><span className="star">✦</span><span className="ln" /></div>;
}
