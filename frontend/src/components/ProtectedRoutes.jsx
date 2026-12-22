import { Navigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";

export function StudentRoute({ children }) {
  const { authenticated, role } = useAuth();
  if (!authenticated) {
    return <Navigate to="/login" replace />;
  }
  if (role !== "student") {
    return <Navigate to="/admin/dashboard" replace />;
  }
  return children;
}

export function AdminRoute({ children }) {
  const { authenticated, role } = useAuth();
  if (!authenticated) {
    return <Navigate to="/admin/login" replace />;
  }
  if (role !== "admin") {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
}
