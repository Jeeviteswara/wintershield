import React, { useCallback, useEffect, useState } from "react";
import { api, API_URL } from "./api.js";
import { currentUser, signOut } from "./auth.js";
import AuthPage from "./pages/AuthPage.jsx";
import CustomerApp from "./pages/CustomerApp.jsx";
import HQApp from "./pages/HQApp.jsx";
import { useInterval } from "./components/ui.jsx";
import Snow from "./components/Snow.jsx";

export default function App() {
  const [user, setUser] = useState(() => currentUser());
  const [network, setNetwork] = useState(null);
  const [error, setError] = useState("");

  const loadNetwork = useCallback(async () => {
    if (!API_URL) return;
    try { setNetwork(await api.publicBranches()); setError(""); } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { loadNetwork(); }, [loadNetwork]);
  useInterval(loadNetwork, 120000);

  const out = () => { signOut(); setUser(null); };

  if (!API_URL) {
    return <div className="center"><Snow /><div className="flash bad">Set VITE_API_URL in frontend/.env to the ApiUrl from sam deploy.</div></div>;
  }
  return (
    <>
      <Snow />
      {error && !user && <div className="flash bad top">Couldn't reach WinterShield: {error}</div>}
      {!user && <AuthPage network={network} onSignedIn={setUser} />}
      {user?.role === "customer" && <CustomerApp user={user} network={network} onSignOut={out} />}
      {user?.role === "retired" && (
        <div className="center"><div className="panel narrow">
          <h2>This account type is no longer used</h2>
          <p className="muted">WinterShield now has customer accounts and one main admin. Delivery partners are managed
            automatically by the system, so branch and partner sign-ins have been retired.</p>
          <button className="btn primary" onClick={out}>Sign out</button>
        </div></div>
      )}
      {user?.role === "admin" && <HQApp user={user} onSignOut={out} />}
    </>
  );
}
