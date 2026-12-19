import React from "react";
import Icon from "./icons.jsx";
import { Divider } from "./ui.jsx";

export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark"><Icon name="snow" size={22} /></span>
      <div>
        <strong>WinterShield</strong>
        <small>Winter relief network</small>
      </div>
    </div>
  );
}

export default function Shell({ user, nav, page, onNavigate, onSignOut, title, subtitle, actions, children }) {
  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav>
          {nav.map((n) => (
            <button key={n.id} className={page === n.id ? "nav active" : "nav"} onClick={() => onNavigate(n.id)}>
              <Icon name={n.icon} />{n.label}
              {n.badge ? <span className="nav-badge">{n.badge}</span> : null}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="me">
            <span className="avatar">{(user.name || "?").slice(0, 1).toUpperCase()}</span>
            <div><strong>{user.name}</strong><small>{user.roleLabel}</small></div>
          </div>
          <button className="nav" onClick={onSignOut}><Icon name="logout" />Sign out</button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div>
            <h1>{title}</h1>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <div className="topbar-actions">{actions}</div>
        </header>
        <nav className="mobile-nav">
          {nav.map((n) => (
            <button key={n.id} className={page === n.id ? "active" : ""} onClick={() => onNavigate(n.id)}>
              <Icon name={n.icon} size={18} /><span>{n.label}</span>
            </button>
          ))}
          <button onClick={onSignOut}><Icon name="logout" size={18} /><span>Sign out</span></button>
        </nav>
        <Divider />
        <div className="content">{children}</div>
      </div>
    </div>
  );
}
