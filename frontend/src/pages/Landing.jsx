import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import { isAdmin, isAuthenticated, isStudent } from "../auth";

const SERVICES = [
  {
    title: "For students",
    points: ["Private resume vault", "Instant job matching", "Skill-gap roadmaps"],
    cta: { label: "Open student app", to: "/register" },
    accent: "teal",
  },
  {
    title: "For employers",
    points: ["Curated job database", "Dataset-powered skills", "Admin-only publishing"],
    cta: { label: "Admin console", to: "/admin/login" },
    accent: "amber",
  },
  {
    title: "Intelligence layer",
    points: ["Semantic + skill scoring", "Trained on real postings", "Persistent PostgreSQL storage"],
    cta: { label: "Explore platform", to: "#platform" },
    accent: "slate",
  },
];

export default function Landing() {
  const loggedInStudent = isAuthenticated() && isStudent();
  const loggedInAdmin = isAuthenticated() && isAdmin();
  const [stats, setStats] = useState({ jobs_in_database: 0, students_registered: 0 });

  useEffect(() => {
    API.get("/public/stats")
      .then((res) => setStats(res.data))
      .catch(() => {});
  }, []);

  return (
    <div className="landing commercial">
      <nav className="site-nav">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true" />
          Skillora
        </Link>
        <div className="site-nav-actions">
          <a href="#platform">Platform</a>
          <a href="#services">Services</a>
          {loggedInStudent ? (
            <Link to="/dashboard" className="btn btn-primary btn-sm">Dashboard</Link>
          ) : loggedInAdmin ? (
            <Link to="/admin/dashboard" className="btn btn-amber btn-sm">Admin</Link>
          ) : (
            <>
              <Link to="/login">Student sign in</Link>
              <Link to="/register" className="btn btn-primary btn-sm">Start free</Link>
            </>
          )}
        </div>
      </nav>

      <section className="hero-commercial">
        <div className="hero-commercial-inner">
          <div className="hero-copy-block">
            <span className="eyebrow">Career intelligence platform</span>
            <h1>Match talent to opportunity with clarity.</h1>
            <p>
              Skillora helps students explore relevant roles, understand skill gaps, and follow
              actionable learning roadmaps using your uploaded resume.
            </p>
            <div className="hero-cta-row">
              <Link to={loggedInStudent ? "/dashboard" : "/register"} className="btn btn-primary btn-lg">
                {loggedInStudent ? "Go to dashboard" : "Start as student"}
              </Link>
              <Link to="/admin/login" className="btn btn-secondary btn-lg">Employer login</Link>
            </div>
          </div>

          <div className="hero-showcase" id="platform">
            <div className="showcase-stat">
              <strong>{stats.jobs_in_database.toLocaleString()}</strong>
              <span>Jobs in database</span>
            </div>
            <div className="showcase-stat">
              <strong>{stats.students_registered.toLocaleString()}</strong>
              <span>Students onboarded</span>
            </div>
            <div className="showcase-panel">
              <div className="showcase-row">
                <span>Match engine</span>
                <strong>Live</strong>
              </div>
              <div className="showcase-meter"><i style={{ width: "82%" }} /></div>
              <div className="showcase-tags">
                <span>Python</span><span>React</span><span>SQL</span><span>Docker</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="services-section" id="services">
        <div className="section-head">
          <span className="eyebrow">What we provide</span>
          <h2>Built like a commercial career service</h2>
        </div>
        <div className="services-grid">
          {SERVICES.map((service) => (
            <article className={`service-card service-${service.accent}`} key={service.title}>
              <h3>{service.title}</h3>
              <ul>
                {service.points.map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
              <Link to={service.cta.to} className="text-link">{service.cta.label} →</Link>
            </article>
          ))}
        </div>
      </section>

      <section className="cta-final">
        <h2>Start building career readiness</h2>
        <p>Accounts, resumes, jobs, and matches persist in PostgreSQL—ready for real daily use.</p>
        <div className="hero-cta-row">
          <Link to="/register" className="btn btn-primary btn-lg">Create student account</Link>
          <Link to="/admin/login" className="btn btn-amber btn-lg">Employer access</Link>
        </div>
      </section>

      <footer className="site-footer">
        <div className="brand"><span className="brand-mark" aria-hidden="true" />Skillora</div>
        <div className="footer-links">
          <Link to="/login">Student sign in</Link>
          <Link to="/admin/login">Employer access</Link>
        </div>
        <small>© {new Date().getFullYear()} Skillora · Career intelligence · Secure accounts</small>
      </footer>
    </div>
  );
}
