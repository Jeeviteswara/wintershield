import React from "react";

export function Donut({ segments, total, label = "Total" }) {
  const sum = segments.reduce((s, x) => s + x.value, 0) || 1;
  const r = 52, c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="donut">
      <svg viewBox="0 0 140 140" width="150" height="150" role="img" aria-label="Stock breakdown">
        <circle cx="70" cy="70" r={r} fill="none" stroke="var(--line)" strokeWidth="16" />
        {segments.map((s) => {
          const len = (s.value / sum) * c;
          const el = (
            <circle key={s.label} cx="70" cy="70" r={r} fill="none" stroke={s.color} strokeWidth="16"
              strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset} transform="rotate(-90 70 70)" />
          );
          offset += len;
          return el;
        })}
        <text x="70" y="68" textAnchor="middle" className="donut-total">{total ?? sum}</text>
        <text x="70" y="88" textAnchor="middle" className="donut-label">{label}</text>
      </svg>
      <ul className="donut-legend">
        {segments.map((s) => (
          <li key={s.label}><i style={{ background: s.color }} />{s.label}<b>{s.value}</b></li>
        ))}
      </ul>
    </div>
  );
}

export function ForecastChart({ forecast }) {
  if (!forecast?.length) return <p className="muted">No forecast available.</p>;
  const W = 520, H = 190, pl = 34, pr = 10, pt = 14, pb = 26;
  const vals = forecast.flatMap((f) => [f.tempC, f.feelsC]);
  const lo = Math.floor(Math.min(...vals) - 1), hi = Math.ceil(Math.max(...vals) + 1);
  const x = (i) => pl + (i / (forecast.length - 1)) * (W - pl - pr);
  const y = (v) => pt + ((hi - v) / (hi - lo || 1)) * (H - pt - pb);
  const line = (k) => forecast.map((f, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(f[k]).toFixed(1)}`).join(" ");
  const area = `${line("feelsC")} L${x(forecast.length - 1)},${H - pb} L${x(0)},${H - pb} Z`;
  const minI = forecast.reduce((m, f, i) => (f.feelsC < forecast[m].feelsC ? i : m), 0);
  const ticks = [lo, Math.round((lo + hi) / 2), hi];
  const hour = (t) => new Date(t).toLocaleTimeString("en-IN", { hour: "numeric", hour12: true }).replace(" ", "").toLowerCase();
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Temperature for the next 12 hours">
      <defs>
        <linearGradient id="fc" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#60a5fa" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#60a5fa" stopOpacity="0" />
        </linearGradient>
      </defs>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pl} x2={W - pr} y1={y(t)} y2={y(t)} className="grid" />
          <text x={pl - 6} y={y(t) + 4} textAnchor="end" className="axis">{t}°</text>
        </g>
      ))}
      <path d={area} fill="url(#fc)" />
      <path d={line("tempC")} className="l-temp" />
      <path d={line("feelsC")} className="l-feels" />
      {forecast.map((f, i) => (i % 3 === 0 || i === forecast.length - 1) && (
        <text key={f.time} x={x(i)} y={H - 6} textAnchor="middle" className="axis">{i === 0 ? "Now" : hour(f.time)}</text>
      ))}
      <circle cx={x(minI)} cy={y(forecast[minI].feelsC)} r="4.5" className="min-dot" />
      <text x={x(minI)} y={y(forecast[minI].feelsC) - 10} textAnchor="middle" className="min-label">
        {Math.round(forecast[minI].feelsC)}° low
      </text>
    </svg>
  );
}
