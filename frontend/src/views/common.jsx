import React from "react";

export function itemLabel(data, itemType) {
  return data.inventory.find((i) => i.itemType === itemType)?.label || itemType;
}

export function zoneName(data, zoneId) {
  return data.zones.find((z) => z.zoneId === zoneId)?.name || zoneId;
}

export function volunteerName(data, id) {
  return data.volunteers.find((v) => v.volunteerId === id)?.displayName || id;
}

export function Badge({ kind, children }) {
  return <span className={`badge ${String(kind).toLowerCase().replace(/\s+/g, "-")}`}>{children}</span>;
}

export function timeAgo(iso) {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const h = Math.floor(mins / 60);
  return h < 24 ? `${h}h ${mins % 60}m ago` : `${Math.floor(h / 24)}d ago`;
}

export function Flash({ msg }) {
  if (!msg) return null;
  return <div className={`flash ${msg.type}`} role="status">{msg.text}</div>;
}
