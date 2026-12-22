import { Link } from "react-router-dom";

export default function AuthLayout({
  variant = "student",
  title,
  subtitle,
  children,
  footer,
  highlights = [],
}) {
  const isAdmin = variant === "admin";

  return (
    <div className={`auth-page ${isAdmin ? "auth-page-admin" : "auth-page-student"}`}>
      <aside className="auth-aside">
        <Link to="/" className="brand auth-brand">
          <span className="brand-mark" aria-hidden="true" />
          Skillora{isAdmin ? " Admin" : ""}
        </Link>

        <div className="auth-aside-content">
          <span className="auth-badge">{isAdmin ? "Employer portal" : "Student portal"}</span>
          <h2>{isAdmin ? "Manage the job database" : "Find your best-fit roles"}</h2>
          <p>
            {isAdmin
              ? "Upload openings, extract required skills, and power student auto-matching across the platform."
              : "Upload your resume, discover matching jobs, and follow a personalized roadmap to close skill gaps."}
          </p>

          <ul className="auth-highlights">
            {(highlights.length
              ? highlights
              : isAdmin
                ? [
                    "Centralized job database for all students",
                    "Automatic skill extraction from descriptions",
                    "Separate secure admin authentication",
                  ]
                : [
                    "Serial resume numbers per your account",
                    "Auto-match against every job in the database",
                    "Roadmaps with skills and improvement areas",
                  ]
            ).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>

        <div className="auth-aside-glow" aria-hidden="true" />
      </aside>

      <section className="auth-main">
        <div className={`auth-card ${isAdmin ? "admin-card" : ""}`}>
          <h1>{title}</h1>
          {subtitle && <p className="lede">{subtitle}</p>}
          {children}
          {footer}
        </div>
      </section>
    </div>
  );
}
