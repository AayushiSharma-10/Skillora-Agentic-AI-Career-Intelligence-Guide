import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import API from "../api";
import AuthLayout from "../components/AuthLayout";
import { isAuthenticated, isStudent, saveSession } from "../auth";

export default function Login() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (isAuthenticated() && isStudent()) {
    return <Navigate to="/dashboard" replace />;
  }

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      const response = await API.post("/student/login", { email, password });
      saveSession(response.data.access_token, response.data);
      navigate("/dashboard");
    } catch (err) {
      setError(err.response?.data?.detail || "Student login failed. Check your credentials.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      variant="student"
      title="Welcome back"
      subtitle="Sign in to view your resumes, job matches, and learning roadmaps."
      footer={
        <>
          <p className="auth-switch">
            New student? <Link to="/register">Create free account</Link>
          </p>
          <p className="auth-switch">
            Admin? <Link to="/admin/login">Go to admin portal</Link>
          </p>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleLogin}>
        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@university.edu"
            autoComplete="email"
            required
          />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Your password"
            autoComplete="current-password"
            required
          />
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? "Signing in…" : "Sign in to dashboard"}
        </button>
      </form>
    </AuthLayout>
  );
}
