import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { signOut } from "./auth.js";
import "./styles.css";
import "./theme-gold.css";
import "./effects.js";

class ErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error) { console.error("WinterShield crashed:", error); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="center">
        <div className="panel load-failed">
          <h2>Something went wrong</h2>
          <p className="muted">{String(this.state.error.message || this.state.error)}</p>
          <p className="muted small">This usually means the backend hasn't been redeployed with the latest code, or your account's
            role or region just changed. Redeploy with <code>sam build</code> and <code>sam deploy</code>, then sign in again.</p>
          <div className="row">
            <button className="btn primary" onClick={() => window.location.reload()}>Reload</button>
            <button className="btn" onClick={() => { signOut(); window.location.reload(); }}>Sign out</button>
          </div>
        </div>
      </div>
    );
  }
}

createRoot(document.getElementById("root")).render(<ErrorBoundary><App /></ErrorBoundary>);
