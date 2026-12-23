import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import AdminShell from "./components/AdminShell";
import AppShell from "./components/AppShell";
import { AdminRoute, StudentRoute } from "./components/ProtectedRoutes";
import AdminDashboard from "./pages/AdminDashboard";
import AdminJobs from "./pages/AdminJobs";
import AdminLogin from "./pages/AdminLogin";
import AdminRegister from "./pages/AdminRegister";
import CareerAssistant from "./pages/CareerAssistant";
import Dashboard from "./pages/Dashboard";
import JobSearch from "./pages/JobSearch";
import JobIntelligence from "./pages/JobIntelligence";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Match from "./pages/Match";
import Register from "./pages/Register";
import ResumeIntelligence from "./pages/ResumeIntelligence";
import SkillGapLearning from "./pages/SkillGapLearning";
import StudentMemory from "./pages/StudentMemory";
import CareerIntelligence from "./pages/CareerIntelligence";
import Upload from "./pages/Upload";
import AuthProvider from "./context/AuthProvider";

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/admin/login" element={<AdminLogin />} />
          <Route path="/admin/register" element={<AdminRegister />} />

          <Route
            element={
              <StudentRoute>
                <AppShell />
              </StudentRoute>
            }
          >
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/upload" element={<Upload />} />
            <Route path="/jobs" element={<JobSearch />} />
            <Route path="/job-intelligence" element={<JobIntelligence />} />
            <Route path="/match" element={<Match />} />
            <Route path="/assistant" element={<CareerAssistant />} />
            <Route path="/resume-intelligence" element={<ResumeIntelligence />} />
            <Route path="/skill-gap-learning" element={<SkillGapLearning />} />
            <Route path="/student-memory" element={<StudentMemory />} />
            <Route path="/career-intelligence" element={<CareerIntelligence />} />
          </Route>

          <Route
            element={
              <AdminRoute>
                <AdminShell />
              </AdminRoute>
            }
          >
            <Route path="/admin/dashboard" element={<AdminDashboard />} />
            <Route path="/admin/jobs" element={<AdminJobs />} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
