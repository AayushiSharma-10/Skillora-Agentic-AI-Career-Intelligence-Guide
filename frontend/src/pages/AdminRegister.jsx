import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import API from "../api";
import AuthLayout from "../components/AuthLayout";
import { isAdmin, isAuthenticated, saveSession } from "../auth";

export default function AdminRegister() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [adminSecret, setAdminSecret] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (isAuthenticated() && isAdmin()) {
    return <Navigate to="/admin/dashboard" replace />;
  }

  const handleRegister = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      const response = await API.post("/admin/register", {
        name,
        email,
        password,
        admin_secret: adminSecret,
      });
      saveSession(response.data.access_token, response.data);
      navigate("/admin/dashboard");
    } catch (err) {
      setError(err.response?.data?.detail || "Admin registration failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      variant="admin"
      title="Create admin account"
      subtitle="Use your admin secret to register and manage the job database."
      footer={
        <>
          <p className="auth-switch">
            Already have an account? <Link to="/admin/login">Sign in</Link>
          </p>
          <p className="auth-switch">
            Admin registration requires the secret configured by your administrator.
          </p>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleRegister}>
        <div className="field">
          <label htmlFor="name">Full name</label>
          <input id="name" value={name} onChange={(e) => setName(e.target.value)} required />
        </div>
        <div className="field">
          <label htmlFor="email">Work email</label>
          <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={6}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="adminSecret">Admin secret</label>
          <input
            id="adminSecret"
            type="password"
            value={adminSecret}
            onChange={(e) => setAdminSecret(e.target.value)}
            placeholder="From ADMIN_SECRET in backend .env"
            required
          />
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        <button className="btn btn-amber" type="submit" disabled={loading}>
          {loading ? "Creating account…" : "Create admin account"}
        </button>
      </form>
    </AuthLayout>
  );
}
