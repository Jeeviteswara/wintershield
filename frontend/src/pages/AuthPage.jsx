import React, { useRef, useState } from "react";
import * as auth from "../auth.js";
import RiskMap from "../components/RiskMap.jsx";
import { Divider, RiskPill, RISK_ORDER } from "../components/ui.jsx";

export default function AuthPage({ network, onSignedIn }) {
  const [mode, setMode] = useState("signin"); // signin | signup | confirm | newpass | forgot | reset
  const [form, setForm] = useState({ name: "", email: "", password: "", code: "", newPassword: "" });
  const [session, setSession] = useState(null);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);
  const formRef = useRef(null), mapRef = useRef(null);
  const go = (m) => {
    setMode(m); setError(""); setInfo("");
    formRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(() => formRef.current?.querySelector("input")?.focus({ preventScroll: true }), 450);
  };
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setError(""); };

  async function run(fn) {
    setBusy(true); setError(""); setInfo("");
    try { await fn(); } catch (e) {
      if (e.code === "UserNotConfirmedException") {
        setMode("confirm"); setInfo("Enter the code we emailed you to finish creating your account.");
      } else setError(e.message);
    } finally { setBusy(false); }
  }

  const strong = (p) => p.length >= 8 && /[a-z]/i.test(p) && /\d/.test(p);

  const submit = (e) => {
    e.preventDefault();
    if (!form.email.includes("@")) return setError("Enter your email address");
    if (mode === "signin") return run(async () => {
      if (!form.password) throw new Error("Enter your password");
      const r = await auth.signIn(form.email, form.password);
      if (r.challenge) { setSession(r.session); setMode("newpass"); setInfo("Choose a new password to finish setting up your account."); }
      else onSignedIn(r.user);
    });
    if (mode === "signup") return run(async () => {
      if (form.name.trim().length < 2) throw new Error("Enter your name");
      if (!strong(form.password)) throw new Error("Password needs 8+ characters with a letter and a number");
      await auth.signUp(form.email, form.password, form.name);
      setMode("confirm"); setInfo(`We sent a 6-digit code to ${form.email}.`);
    });
    if (mode === "confirm") return run(async () => {
      if (!/^\d{6}$/.test(form.code.trim())) throw new Error("Enter the 6-digit code from the email");
      await auth.confirmSignUp(form.email, form.code);
      const r = await auth.signIn(form.email, form.password);
      if (r.user) onSignedIn(r.user); else { setMode("signin"); setInfo("Account confirmed. Please sign in."); }
    });
    if (mode === "newpass") return run(async () => {
      if (!strong(form.newPassword)) throw new Error("Password needs 8+ characters with a letter and a number");
      const r = await auth.completeNewPassword(form.email, session, form.newPassword);
      onSignedIn(r.user);
    });
    if (mode === "forgot") return run(async () => {
      await auth.forgotPassword(form.email);
      setMode("reset"); setInfo("If that account exists, we emailed a reset code.");
    });
    if (mode === "reset") return run(async () => {
      if (!/^\d{6}$/.test(form.code.trim())) throw new Error("Enter the 6-digit code from the email");
      if (!strong(form.newPassword)) throw new Error("Password needs 8+ characters with a letter and a number");
      await auth.confirmForgotPassword(form.email, form.code, form.newPassword);
      setMode("signin"); setInfo("Password changed. Sign in with your new password.");
    });
  };

  const cities = network?.cities || [];
  const top = [...cities].filter((c) => c.risk).sort((a, b) => RISK_ORDER[b.risk] - RISK_ORDER[a.risk]
    || a.minFeelsC - b.minFeelsC).slice(0, 4);
  const title = { signin: "Sign in", signup: "Create your account", confirm: "Verify your email",
    newpass: "Set a new password", forgot: "Reset your password", reset: "Choose a new password" }[mode];

  return (
    <div className="gold-auth">
      <nav className="gold-nav">
        <span className="gold-logo">WinterShield</span>
        <div className="links">
          <button type="button" onClick={() => mapRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>Live map</button>
          <button type="button" onClick={() => go("signin")}>Sign in</button>
          <button type="button" onClick={() => go("signup")}>Create account</button>
        </div>
      </nav>
      <header className="gold-hero">
        <p className="eyebrow rise">Winter relief network · India</p>
        <h1 className="rise d1">Warmth, food and first aid, delivered where it's <span className="gold-word">coldest</span>.</h1>
        <p className="subtitle rise d2">Request winter relief from the WinterShield branch nearest to you, in one of 4 regions: North, East, West or South. Requests are
          prioritised by need and tonight's live temperature, then delivered by local partners.</p>
        <div className="hero-actions rise d3">
          <button type="button" className="btn" onClick={() => go("signin")}>Sign in</button>
          <button type="button" className="btn primary" onClick={() => go("signup")}>Create an account</button>
        </div>
      </header>
      <Divider />
    <div className="auth">
      <section className="auth-hero" ref={mapRef}>
        <h2 className="section-title">Tonight's cold</h2>
        <RiskMap cities={cities} regions={network?.regions} depots={network?.branches} grid={network?.map} height={420} />
        <div className="hero-cities">
          {top.map((b) => (
            <div key={b.cityId} className="hero-city">
              <span>{b.name}</span>
              <strong>{Math.round(b.minFeelsC)}°C</strong>
              <RiskPill risk={b.risk} small />
            </div>
          ))}
        </div>
      </section>

      <section className="auth-card-wrap">
        <form className="auth-card" onSubmit={submit} noValidate ref={formRef}>
          <h2>{title}</h2>
          {!auth.authConfigured && <div className="flash bad">Set VITE_COGNITO_CLIENT_ID in frontend/.env</div>}
          {info && <div className="flash good">{info}</div>}

          {mode === "signup" && (
            <label>Full name<input autoComplete="name" value={form.name} onChange={set("name")} /></label>
          )}
          {["signin", "signup", "forgot"].includes(mode) && (
            <label>Email<input type="email" autoComplete="email" value={form.email} onChange={set("email")} /></label>
          )}
          {["signin", "signup"].includes(mode) && (
            <label>Password
              <input type="password" autoComplete={mode === "signup" ? "new-password" : "current-password"}
                value={form.password} onChange={set("password")} />
            </label>
          )}
          {["confirm", "reset"].includes(mode) && (
            <label>6-digit code<input inputMode="numeric" autoComplete="one-time-code" value={form.code} onChange={set("code")} /></label>
          )}
          {["newpass", "reset"].includes(mode) && (
            <label>New password<input type="password" autoComplete="new-password" value={form.newPassword} onChange={set("newPassword")} /></label>
          )}
          {error && <p className="err" role="alert">{error}</p>}

          <button className="btn primary block" disabled={busy}>{busy ? "Please wait…" : title}</button>

          <div className="auth-links">
            {mode === "signin" && <>
              <button type="button" className="link" onClick={() => setMode("signup")}>New here? Create an account</button>
              <button type="button" className="link" onClick={() => setMode("forgot")}>Forgot password?</button>
            </>}
            {mode === "signup" && <button type="button" className="link" onClick={() => setMode("signin")}>Already have an account? Sign in</button>}
            {mode === "confirm" && <button type="button" className="link" disabled={busy}
              onClick={() => run(async () => { await auth.resendCode(form.email); setInfo("A new code is on its way."); })}>Resend code</button>}
            {["forgot", "reset", "newpass"].includes(mode) && <button type="button" className="link" onClick={() => setMode("signin")}>Back to sign in</button>}
          </div>
          <p className="auth-note">Customers can create an account here. The main admin account is created by invitation;
            use the temporary password from that email the first time you sign in.</p>
        </form>
      </section>
    </div>
      <footer className="gold-footer">WinterShield · Winter relief network · In an emergency, call 112</footer>
    </div>
  );
}
