import { getIdToken, signOut } from "./auth.js";

export const API_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function call(method, path, body, { auth = true } = {}) {
  const headers = { "content-type": "application/json" };
  if (auth) {
    const token = await getIdToken();
    if (!token) throw new Error("Your session ended. Please sign in again.");
    headers.authorization = `Bearer ${token}`;
  }
  const res = await fetch(API_URL + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    signOut();
    window.location.reload();
  }
  if (!res.ok) throw new Error(data.error || data.message || `Request failed (${res.status})`);
  return data;
}

export const api = {
  publicBranches: () => call("GET", "/public/branches", null, { auth: false }),
  // customer
  placeOrder: (b) => call("POST", "/orders", b),
  myOrders: () => call("GET", "/me/orders"),
  acknowledge: (id) => call("POST", `/orders/${id}/acknowledge`, {}),
  cancelMine: (id) => call("POST", `/orders/${id}/cancel`, {}),
  // HQ (main admin)
  hqOverview: () => call("GET", "/hq/overview"),
  hqSimulate: (action) => call("POST", "/hq/simulate", { action }),
  hqHistory: (region, branch) => {
    const q = new URLSearchParams({ ...(region ? { region } : {}), ...(branch ? { branch } : {}) }).toString();
    return call("GET", `/hq/history${q ? `?${q}` : ""}`);
  },
};
