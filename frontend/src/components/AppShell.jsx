import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { getUserEmail, getUserName, logout } from "../auth";

const NAV = [
  { to: "/dashboard", label: "Dashboard" },
  { to: "/upload", label: "My Resumes" },
  { to: "/resume-intelligence", label: "Resume Intelligence" },
  { to: "/jobs", label: "Job Search" },
  { to: "/job-intelligence", label: "Job Intelligence" },
  { to: "/match", label: "Match & Roadmap" },
  { to: "/skill-gap-learning", label: "Skill Gap & Learning" },
  { to: "/assistant", label: "Career Assistant" },
  { to: "/student-memory", label: "Memory" },
  { to: "/career-intelligence", label: "Career Intelligence" },
];

export default function AppShell() {
  const email = getUserEmail();
  const name = getUserName();
  const initials = (name || email || "S").slice(0, 1).toUpperCase();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="shell">
      <header className="shell-nav">
        <div className="shell-nav-inner">
          <NavLink to="/dashboard" className="brand">
            <span className="brand-mark" aria-hidden="true" />
            Skillora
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
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) => (isActive ? "active" : "")}
                onClick={() => setMenuOpen(false)}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="nav-user">
            <div className="user-pill">
              <span className="user-avatar">{initials}</span>
              <span className="user-meta">
                <strong>{name || "Student"}</strong>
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
