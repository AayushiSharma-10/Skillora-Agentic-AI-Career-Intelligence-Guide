import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import API from "../api";
import AuthLayout from "../components/AuthLayout";
import { isAdmin, isAuthenticated, saveSession } from "../auth";

export default function AdminLogin() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (isAuthenticated() && isAdmin()) {
    return <Navigate to="/admin/dashboard" replace />;
  }

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      const response = await API.post("/admin/login", { email, password });
      saveSession(response.data.access_token, response.data);
      navigate("/admin/dashboard");
    } catch (err) {
      setError(err.response?.data?.detail || "Admin login failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      variant="admin"
      title="Welcome back"
      subtitle="Sign in to upload jobs and manage the Skillora job database."
      footer={
        <>
          <p className="auth-switch">
            Need an account? <Link to="/admin/register">Register as admin</Link>
          </p>
          <p className="auth-switch">
            Student? <Link to="/login">Go to student login</Link>
          </p>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleLogin}>
        <div className="field">
          <label htmlFor="email">Admin email</label>
          <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="admin@example.com" required />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Your password"
            required
          />
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        <button className="btn btn-amber" type="submit" disabled={loading}>
          {loading ? "Signing in…" : "Sign in to admin portal"}
        </button>
      </form>
    </AuthLayout>
  );
}
