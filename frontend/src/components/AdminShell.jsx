import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { getUserEmail, getUserName, logout } from "../auth";

export default function AdminShell() {
  const email = getUserEmail();
  const name = getUserName();
  const initials = (name || email || "A").slice(0, 1).toUpperCase();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="shell admin-shell">
      <header className="shell-nav admin-nav">
        <div className="shell-nav-inner">
          <NavLink to="/admin/dashboard" className="brand">
            <span className="brand-mark brand-mark-admin" aria-hidden="true" />
            Skillora Admin
          </NavLink>

          <button
            type="button"
            className="nav-toggle"
            aria-label="Toggle menu"
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span />
            <span />
            <span />
          </button>

          <nav className={`nav-links${menuOpen ? " open" : ""}`}>
            <NavLink
              to="/admin/dashboard"
              className={({ isActive }) => (isActive ? "active" : "")}
              onClick={() => setMenuOpen(false)}
            >
              Overview
            </NavLink>
            <NavLink
              to="/admin/jobs"
              className={({ isActive }) => (isActive ? "active" : "")}
              onClick={() => setMenuOpen(false)}
            >
              Job Database
            </NavLink>
          </nav>

          <div className="nav-user">
            <div className="user-pill user-pill-admin">
              <span className="user-avatar">{initials}</span>
              <span className="user-meta">
                <strong>{name || "Admin"}</strong>
                <small>{email}</small>
              </span>
            </div>
            <button type="button" className="btn btn-ghost" onClick={logout}>
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="shell-main page-fade">
        <Outlet />
      </main>
    </div>
  );
}
