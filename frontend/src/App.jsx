import React, { useCallback, useEffect, useState } from "react";
import { api, API_URL } from "./api.js";
import Coordinator from "./views/Coordinator.jsx";
import RequestForm from "./views/RequestForm.jsx";
import Volunteer from "./views/Volunteer.jsx";

const TABS = [
  ["coordinator", "Coordinator"],
  ["request", "Request help"],
  ["volunteer", "Volunteer"],
];

export default function App() {
  const [tab, setTab] = useState("coordinator");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setData(await api.dashboard());
      setError("");
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!API_URL) return;
    refresh();
    const id = setInterval(refresh, 10000);
    return () => clearInterval(id);
  }, [refresh]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">❄</span>
          <div>
            <h1>WinterShield</h1>
            <p>Winter relief requests → explainable priorities → fair allocation → tracked deliveries</p>
          </div>
        </div>
        <nav className="tabs" role="tablist">
          {TABS.map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id}
              className={tab === id ? "tab active" : "tab"} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </nav>
      </header>

      <div className="notice">
        Demo data: all requests and volunteers are fictional. Weather is live from Open-Meteo where a reading is shown.
        WinterShield suggests; a coordinator decides. It does not replace emergency services.
      </div>

      <main>
        {!API_URL && (
          <div className="card error">
            Set <code>VITE_API_URL</code> in <code>frontend/.env</code> (or Amplify environment variables) to the
            <code> ApiUrl</code> printed by <code>sam deploy</code>, then restart.
          </div>
        )}
        {error && <div className="card error">Could not reach the API: {error}</div>}
        {API_URL && loading && <div className="card muted">Loading…</div>}
        {data && tab === "coordinator" && <Coordinator data={data} refresh={refresh} />}
        {data && tab === "request" && <RequestForm data={data} refresh={refresh} />}
        {data && tab === "volunteer" && <Volunteer data={data} refresh={refresh} />}
      </main>

      <footer>Built on AWS Amplify · API Gateway · Lambda · DynamoDB · EventBridge Scheduler</footer>
    </div>
  );
}
