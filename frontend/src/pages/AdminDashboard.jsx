import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState, StatCard } from "../components/UI";

export default function AdminDashboard() {
  const [jobs, setJobs] = useState([]);
  const [stats, setStats] = useState({ students_registered: 0, resumes_uploaded: 0 });
  const [students, setStudents] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([API.get("/admin/jobs"), API.get("/public/stats"), API.get("/admin/students")])
      .then(([jobsResponse, statsResponse, studentsResponse]) => {
        setJobs(jobsResponse.data.jobs || []);
        setStats(statsResponse.data);
        setStudents(studentsResponse.data.students || []);
      })
      .finally(() => setLoading(false));
  }, []);

  return (
    <>
      <PageHeader
        eyebrow="Admin overview"
        title="Job database control center"
        description="A clear operating view of the opportunities and learners moving through Skillora."
        action={<Link to="/admin/jobs" className="btn btn-amber">Upload job</Link>}
      />

      <div className="grid-3 section-gap">
        <StatCard label="Total jobs" value={jobs.length} hint="In database" accent="amber" />
        <StatCard label="Students" value={stats.students_registered} hint="Registered accounts" accent="teal" />
        <StatCard label="Resumes" value={stats.resumes_uploaded} hint="Uploaded for matching" accent="blue" />
      </div>

      <section className="panel section-gap">
        <div className="section-heading-row">
          <div>
            <h2>Recent opportunities</h2>
            <p className="lede">The latest roles available to students.</p>
          </div>
          <Link to="/admin/jobs" className="text-link">Manage jobs →</Link>
        </div>
        {loading ? (
          <LoadingState />
        ) : jobs.length === 0 ? (
          <EmptyState
            title="No jobs yet"
            description="Upload your first job to enable student matching."
            action={<Link to="/admin/jobs" className="btn btn-amber">Upload job</Link>}
          />
        ) : (
          jobs.slice(0, 10).map((job) => (
            <div className="list-item list-item-rich" key={job.job_id}>
              <div>
                <strong>{job.title}</strong>
                <span>ID {job.job_id} · {(job.required_skills || []).length} skills extracted</span>
              </div>
            </div>
          ))
        )}
      </section>

      <section className="panel section-gap">
        <div className="section-heading-row">
          <div>
            <h2>Student and resume data</h2>
            <p className="lede">Accounts and uploaded resumes stored in the database.</p>
          </div>
        </div>
        {loading ? (
          <LoadingState />
        ) : students.length === 0 ? (
          <EmptyState title="No students yet" description="Registered student accounts will appear here." />
        ) : (
          students.map((student) => (
            <div className="list-item list-item-rich" key={student.user_id}>
              <div>
                <strong>{student.name}</strong>
                <span>{student.email} · {student.resumes.length} resume{student.resumes.length === 1 ? "" : "s"}</span>
                {student.resumes.length > 0 && (
                  <div className="chip-row section-gap-sm">
                    {student.resumes.map((resume) => (
                      <span className="chip" key={resume.resume_id}>Resume #{resume.resume_number}: {resume.filename}</span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))
        )}
      </section>
    </>
  );
}
