export const API_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function call(method, path, body, headers = {}) {
  const res = await fetch(API_URL + path, {
    method,
    headers: { "content-type": "application/json", ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

export const api = {
  dashboard: () => call("GET", "/dashboard"),
  createRequest: (b) => call("POST", "/requests", b),
  override: (id, b) => call("PATCH", `/requests/${id}`, b),
  allocate: (dryRun) => call("POST", "/allocate", { dryRun, actor: "coordinator" }),
  taskAction: (id, b) => call("PATCH", `/tasks/${id}`, b),
  refreshWeather: () => call("POST", "/weather/refresh", {}),
  reset: (key) => call("POST", "/admin/reset", {}, { "x-demo-key": key }),
};
