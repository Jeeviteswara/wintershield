import React, { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { RISK_COLOR } from "./ui.jsx";

// India temperature map. District boundaries (TopoJSON, pinned version) are drawn with
// no basemap tiles, so no API key is needed. Each district is coloured by temperature,
// estimated from the nearest live Open-Meteo sample points. Branch cities get a marker in
// their risk colour, and their district is outlined.
const TOPO_URL = "https://cdn.jsdelivr.net/gh/udit-001/india-maps-data@2884453/topojson/india.json";
let districtsPromise = null;

function topoToFeatures(topo) {
  const obj = topo.objects.districts || Object.values(topo.objects)[0];
  const t = topo.transform;
  const arcs = topo.arcs.map((arc) => {
    if (!t) return arc;
    let x = 0, y = 0;
    return arc.map(([dx, dy]) => { x += dx; y += dy; return [x * t.scale[0] + t.translate[0], y * t.scale[1] + t.translate[1]]; });
  });
  const arcPts = (i) => (i >= 0 ? arcs[i] : arcs[~i].slice().reverse());
  const ring = (ids) => ids.reduce((out, id, k) => { const p = arcPts(id); out.push(...(k ? p.slice(1) : p)); return out; }, []);
  return obj.geometries.map((g) => {
    const geometry = g.type === "Polygon" ? { type: "Polygon", coordinates: g.arcs.map(ring) }
      : g.type === "MultiPolygon" ? { type: "MultiPolygon", coordinates: g.arcs.map((p) => p.map(ring)) } : null;
    return geometry && { type: "Feature", properties: g.properties || {}, geometry };
  }).filter(Boolean);
}

function loadDistricts() {
  if (!districtsPromise) {
    districtsPromise = fetch(TOPO_URL).then((r) => { if (!r.ok) throw new Error("map"); return r.json(); }).then(topoToFeatures)
      .then((features) => features.map((f) => ({ ...f, centre: centre(f) })))
      .catch((e) => { districtsPromise = null; throw e; });
  }
  return districtsPromise;
}

function outerRings(f) {
  return f.geometry.type === "Polygon" ? [f.geometry.coordinates[0]] : f.geometry.coordinates.map((p) => p[0]);
}

function centre(f) {
  const ring = outerRings(f).sort((a, b) => b.length - a.length)[0];
  let x = 0, y = 0;
  ring.forEach(([lon, lat]) => { x += lon; y += lat; });
  return [y / ring.length, x / ring.length];
}

function inRing([lat, lon], ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
const contains = (f, pt) => outerRings(f).some((r) => inRing(pt, r));

// Inverse-distance weighting from the 4 nearest sample points.
function estimate([lat, lon], points, key) {
  const near = points.map((p) => {
    const dx = (p.lon - lon) * Math.cos((lat * Math.PI) / 180), dy = p.lat - lat;
    return { v: p[key], d: dx * dx + dy * dy };
  }).filter((p) => typeof p.v === "number").sort((a, b) => a.d - b.d).slice(0, 4);
  if (!near.length) return null;
  if (near[0].d < 1e-6) return near[0].v;
  let s = 0, w = 0;
  near.forEach((p) => { const k = 1 / p.d; s += k * p.v; w += k; });
  return s / w;
}

export const TEMP_STOPS = [[-15, "#1e3a8a"], [-5, "#2563eb"], [0, "#60a5fa"], [5, "#a9d6f5"], [10, "#dcefff"],
  [14, "#f7f1de"], [18, "#fde3a7"], [22, "#f9b35e"], [26, "#ef7a3c"], [32, "#c2261f"]];

export function tempColor(v) {
  if (v === null || v === undefined) return "#2a2620";
  if (v <= TEMP_STOPS[0][0]) return TEMP_STOPS[0][1];
  for (let i = 1; i < TEMP_STOPS.length; i++) {
    const [t1, c1] = TEMP_STOPS[i];
    if (v <= t1) {
      const [t0, c0] = TEMP_STOPS[i - 1], k = (v - t0) / (t1 - t0);
      const a = parseInt(c0.slice(1), 16), b = parseInt(c1.slice(1), 16);
      const mix = (s) => Math.round(((a >> s) & 255) * (1 - k) + ((b >> s) & 255) * k);
      return `rgb(${mix(16)},${mix(8)},${mix(0)})`;
    }
  }
  return TEMP_STOPS[TEMP_STOPS.length - 1][1];
}

// State -> region, matching the backend's 4 regions.
const REGION_OF = [["north", ["jammu", "kashmir", "ladakh", "himachal", "punjab", "chandigarh", "haryana", "delhi", "uttarakhand", "uttaranchal", "uttar pradesh", "rajasthan"]],
  ["east", ["bihar", "jharkhand", "bengal", "odisha", "orissa", "sikkim", "assam", "arunachal", "nagaland", "manipur", "mizoram", "tripura", "meghalaya", "andaman"]],
  ["west", ["gujarat", "maharashtra", "goa", "madhya pradesh", "chhattisgarh", "dadra", "daman"]],
  ["south", ["karnataka", "kerala", "tamil", "andhra", "telangana", "puducherry", "pondicherry", "lakshadweep"]]];
export const REGION_COLOR = { north: "#93c5fd", east: "#c4b5fd", west: "#fcd34d", south: "#86efac" };
export const REGION_INK = { north: "#8fb0ff", east: "#c4adff", west: "#f0b75a", south: "#6fdbaa" };
function regionOf(state) {
  const s = String(state || "").toLowerCase();
  for (const [r, keys] of REGION_OF) if (keys.some((k) => s.includes(k))) return r;
  return null;
}

export default function RiskMap({ cities, regions, depots, grid, selectedId, onSelect, focusRegion, defaultMode = "minFeelsC", height = 460 }) {
  const branches = cities;
  const el = useRef(null);
  const map = useRef(null);
  const layers = useRef({});
  const [districts, setDistricts] = useState(null);
  const [failed, setFailed] = useState(false);
  const [mode, setMode] = useState(defaultMode);

  const points = useMemo(() => {
    if (grid?.points?.length) return grid.points;
    return (branches || []).filter((b) => typeof b.minFeelsC === "number");
  }, [grid, branches]);

  useEffect(() => {
    let alive = true;
    loadDistricts().then((d) => alive && setDistricts(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!el.current || map.current) return;
    map.current = L.map(el.current, { zoomControl: true, attributionControl: true, scrollWheelZoom: false,
      zoomSnap: 0.25, preferCanvas: true, minZoom: 3.5, maxZoom: 9 }).setView([22.5, 80], 4.5);
    map.current.attributionControl.setPrefix(false)
      .addAttribution('Boundaries: <a href="https://github.com/udit-001/india-maps-data">india-maps-data</a> · Weather: <a href="https://open-meteo.com/">Open-Meteo</a>');
    layers.current.cities = L.layerGroup().addTo(map.current);
    return () => { map.current.remove(); map.current = null; layers.current = {}; };
  }, []);

  // District layer (built once when boundaries arrive), restyled when data or mode changes.
  useEffect(() => {
    if (!map.current || !districts) return;
    if (!layers.current.districts) {
      layers.current.districts = L.geoJSON({ type: "FeatureCollection", features: districts }, {
        renderer: L.canvas({ padding: 0.3 }),
        onEachFeature: (f, layer) => layer.bindTooltip(() => {
          const v = f._value;
          return `<strong>${f.properties.district || ""}</strong><br/>${f.properties.st_nm || ""}<br/>` +
            (v === null || v === undefined ? "No reading" : `≈ ${Math.round(v)}°C`);
        }, { sticky: true, className: "map-tip" }),
      }).addTo(map.current);
      layers.current.districts.bringToBack();
      map.current.fitBounds(layers.current.districts.getBounds(), { padding: [8, 8] });
    }
    const sel = (branches || []).find((b) => b.cityId === selectedId);
    layers.current.districts.eachLayer((layer) => {
      const f = layer.feature;
      if (f._region === undefined) f._region = regionOf(f.properties.st_nm);
      f._value = estimate(f.centre, points, mode === "regions" ? "minFeelsC" : mode);
      const picked = sel && contains(f, [sel.lat, sel.lon]);
      const dim = focusRegion && f._region !== focusRegion;
      layer.setStyle({
        fillColor: mode === "regions" ? (REGION_COLOR[f._region] || "#2a2620") : tempColor(f._value),
        fillOpacity: dim ? 0.25 : 0.92, color: picked ? "#F6E3A6" : "#0B0B0D",
        weight: picked ? 1.8 : 0.35, opacity: picked ? 0.95 : 0.8,
      });
    });
  }, [districts, points, mode, branches, selectedId, focusRegion]);

  // Branch city markers.
  useEffect(() => {
    const g = layers.current.cities;
    if (!g) return;
    g.clearLayers();
    for (const b of branches || []) {
      const selected = b.cityId === selectedId;
      const dim = focusRegion && b.region !== focusRegion;
      const m = L.circleMarker([b.lat, b.lon], { radius: selected ? 7 : 4.5, color: "#0B0B0D", weight: selected ? 3 : 1.5,
        fillColor: RISK_COLOR[b.risk] || "#64748b", fillOpacity: dim ? 0.35 : 1, opacity: dim ? 0.4 : 1 }).addTo(g);
      m.bindTooltip(`<strong>${b.name}</strong>, ${b.state} · ${b.risk || "No data"}<br/>` +
        (typeof b.tempC === "number" ? `${Math.round(b.tempC)}°C now · ${Math.round(b.minFeelsC)}°C tonight` : "No reading") +
        (b.openOrders ? `<br/>${b.openOrders} orders waiting` : ""), { direction: "top", offset: [0, -5], className: "map-tip" });
      if (selected) L.marker([b.lat, b.lon], { interactive: false, icon: L.divIcon({ className: "city-label on",
        html: `<span>${b.name}</span>`, iconSize: [0, 0] }) }).addTo(g);
      if (onSelect) m.on("click", () => onSelect(b.cityId));
    }
    // Branches: a gold diamond at each branch's spot, labelled with its city
    for (const d of depots || []) {
      const dim = focusRegion && d.region !== focusRegion;
      const label = focusRegion ? d.region === focusRegion : depots.length <= 20;
      const m = L.marker([d.lat, d.lon], { opacity: dim ? 0.35 : 1, icon: L.divIcon({ className: `depot r-${d.region}`,
        html: `<i></i>${label ? `<span>${d.name}</span>` : ""}`, iconSize: [12, 12] }) }).addTo(g);
      m.bindTooltip(`<strong>${d.name} branch</strong>`, { direction: "top", offset: [0, -6], className: "map-tip" });
    }
    if (!depots) for (const r of regions || []) {
      L.marker([r.lat, r.lon], { interactive: false, icon: L.divIcon({ className: `hub-label r-${r.branchId}`,
        html: `<span><b>${r.name}</b> · ${r.hub}</span>`, iconSize: [0, 0] }) }).addTo(g);
    }
  }, [branches, regions, depots, selectedId, onSelect, focusRegion]);

  const lo = TEMP_STOPS[0][0], hi = TEMP_STOPS[TEMP_STOPS.length - 1][0];
  return (
    <div className="map-wrap" style={{ minHeight: height }}>
      <div ref={el} className="map" />
      <div className="map-controls">
        <div className="seg-mini" role="group" aria-label="Map shows">
          <button className={mode === "regions" ? "on" : ""} onClick={() => setMode("regions")}>Regions</button>
          <button className={mode === "minFeelsC" ? "on" : ""} onClick={() => setMode("minFeelsC")}>Tonight's low</button>
          <button className={mode === "tempC" ? "on" : ""} onClick={() => setMode("tempC")}>Right now</button>
        </div>
      </div>
      <div className="map-legend">
        {mode === "regions" ? (<>
          <strong>4 regions{depots ? ` · ${depots.length} branches` : ""}</strong>
          <div className="risk-keys">{Object.entries(REGION_COLOR).map(([k, c]) => (
            <span key={k}><i className="sq" style={{ background: c }} />{k[0].toUpperCase() + k.slice(1)}</span>))}</div>
        </>) : <strong>{mode === "minFeelsC" ? "Feels-like low tonight" : "Temperature now"}</strong>}
        {mode !== "regions" && <><div className="temp-scale" style={{ background: `linear-gradient(90deg, ${TEMP_STOPS.map(([t, c]) => `${c} ${((t - lo) / (hi - lo)) * 100}%`).join(", ")})` }} />
        <div className="temp-ticks"><span>{lo}°</span><span>0°</span><span>15°</span><span>{hi}°+</span></div></>}
        <div className="risk-keys">
          {Object.entries(RISK_COLOR).map(([k, c]) => <span key={k}><i style={{ background: c }} />{k}</span>)}
        </div>
        <small>Dots: cities by tonight's cold risk</small>
      </div>
      {!districts && !failed && <div className="map-loading">Loading map of India…</div>}
      {failed && <div className="map-loading">Couldn't load district boundaries. City markers still show risk.</div>}
    </div>
  );
}
