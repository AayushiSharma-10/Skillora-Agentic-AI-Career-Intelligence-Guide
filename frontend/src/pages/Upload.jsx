import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";

export default function Upload() {
  const inputRef = useRef(null);
  const [file, setFile] = useState(null);
  const [dragOver, setDragOver] = useState(false);
  const [loading, setLoading] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);
  const [resumes, setResumes] = useState([]);
  const [aiConsent, setAiConsent] = useState(false);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisResumeId, setAnalysisResumeId] = useState(null);
  const [analysisError, setAnalysisError] = useState("");
  const [analysis, setAnalysis] = useState(null);

  async function loadResumes() {
    setListLoading(true);
    try {
      const response = await API.get("/student/resumes");
      setResumes(response.data.resumes || []);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load your resumes.");
    } finally {
      setListLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function initialLoad() {
      setListLoading(true);
      try {
        const response = await API.get("/student/resumes");
        if (!active) return;
        setResumes(response.data.resumes || []);
      } catch (err) {
        if (active) setError(err.response?.data?.detail || "Could not load your resumes.");
      } finally {
        if (active) setListLoading(false);
      }
    }
    initialLoad();
    return () => {
      active = false;
    };
  }, []);

  const pickFile = (next) => {
    setError("");
    setResult(null);
    if (!next) return setFile(null);
    if (next.type !== "application/pdf" && !next.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF files are allowed.");
      return setFile(null);
    }
    setFile(next);
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!file) return setError("Choose a PDF resume first.");

    setLoading(true);
    setError("");
    setResult(null);
    setAnalysis(null);
    setAnalysisError("");

    try {
      const formData = new FormData();
      formData.append("file", file);
      const response = await API.post("/student/resume/upload", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setResult(response.data);
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      await loadResumes();
    } catch (err) {
      setError(err.response?.data?.detail || "Upload failed.");
    } finally {
      setLoading(false);
    }
  };

  const analyzeResume = async (resumeId) => {
    if (!aiConsent) return;
    setAnalysisLoading(true);
    setAnalysisResumeId(resumeId);
    setAnalysisError("");
    setAnalysis(null);
    setAiConsent(false);
    try {
      const response = await API.post(`/ai/resumes/${resumeId}/analysis`, {
        consent_to_external_processing: true,
      });
      setAnalysis(response.data);
    } catch (err) {
      setAnalysisError(
        err.response?.data?.message ||
          err.response?.data?.detail ||
          "AI resume analysis failed."
      );
    } finally {
      setAnalysisLoading(false);
      setAnalysisResumeId(null);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="My resumes"
        title="Upload & manage resumes"
        description="Each upload gets the next serial number in your account. Only you can access these files."
      />

      <div className="grid-2 section-gap">
        <section className="panel panel-hover">
          <h2>Upload PDF</h2>
          <p className="lede">Drag and drop or browse. Skills are extracted on the server.</p>

          <form onSubmit={handleUpload}>
            <div
              className={`dropzone${dragOver ? " dragover" : ""}${loading ? " uploading" : ""}`}
              onClick={() => !loading && inputRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOver(false);
                const dropped = e.dataTransfer.files?.[0];
                if (dropped) pickFile(dropped);
              }}
            >
              <div className="dropzone-icon">↑</div>
              <strong>{loading ? "Uploading…" : "Drop your resume here"}</strong>
              <p>PDF only · assigned Resume # automatically</p>
              {file && <div className="file-name">{file.name}</div>}
              <input ref={inputRef} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => pickFile(e.target.files?.[0] || null)} />
            </div>

            {error && <div className="alert alert-error section-gap-sm">{error}</div>}
            {result && (
              <div className="alert alert-success section-gap-sm">
                Saved as <strong>Resume #{result.resume_number}</strong> — {result.filename}
              </div>
            )}

            <div className="btn-row section-gap-sm">
              <button className="btn btn-primary" type="submit" disabled={loading || !file}>
                {loading ? "Uploading…" : "Upload to my account"}
              </button>
              {result && <Link to="/match" className="btn btn-amber">Auto-match jobs</Link>}
            </div>
          </form>
        </section>

        <section className="panel">
          <h2>Your resume library</h2>
          <p className="lede">{resumes.length} resume{resumes.length === 1 ? "" : "s"} in your account</p>
          <div className="alert alert-info section-gap-sm">
            AI analysis sends the selected resume text to the configured external AI provider.
            Contact email and North American phone numbers are redacted before sending.
          </div>
          <label className="consent-field section-gap-sm">
            <input
              type="checkbox"
              checked={aiConsent}
              onChange={(e) => setAiConsent(e.target.checked)}
            />
            I consent to external processing for an AI resume analysis request.
          </label>
          {listLoading ? (
            <LoadingState />
          ) : resumes.length === 0 ? (
            <EmptyState title="No resumes yet" description="Your uploads will appear here with serial numbers." />
          ) : (
            resumes.map((resume) => (
              <div className="resume-card" key={resume.resume_id}>
                <div className="resume-card-head">
                  <strong>Resume #{resume.resume_number}</strong>
                  <span className="chip">{resume.skills?.length || 0} skills</span>
                </div>
                <p>{resume.filename}</p>
                <div className="chip-row">
                  {(resume.skills || []).slice(0, 8).map((skill) => (
                    <span className="chip" key={skill}>{skill}</span>
                  ))}
                </div>
                <button
                  className="btn btn-secondary section-gap-sm"
                  type="button"
                  disabled={!aiConsent || analysisLoading}
                  onClick={() => analyzeResume(resume.resume_id)}
                >
                  {analysisLoading && analysisResumeId === resume.resume_id
                    ? "Analyzing…"
                    : "AI resume analysis"}
                </button>
              </div>
            ))
          )}
          {analysisLoading && <LoadingState message="Preparing structured resume insights…" />}
          {analysisError && <div className="alert alert-error section-gap-sm">{analysisError}</div>}
        </section>
      </div>

      {analysis && (
        <section className="panel section-gap" aria-live="polite">
          <h2>AI resume insights</h2>
          <p className="lede">
            AI-generated suggestions can be inaccurate. Verify every detail; deterministic
            match scores and extracted skills were not changed.
          </p>
          <h3>Resume summary</h3>
          <p>{analysis.resume_summary || "No summary available."}</p>
          <h3>Professional summary</h3>
          <p>{analysis.professional_summary || "No summary available."}</p>
          {[
            ["Technical skills", analysis.technical_skills],
            ["Soft skills", analysis.soft_skills],
            ["Education", analysis.education],
            ["Work experience", analysis.work_experience],
            ["Projects", analysis.projects],
            ["Certifications", analysis.certifications],
            ["Strengths", analysis.strengths],
            ["Areas for improvement", analysis.areas_for_improvement],
            ["Missing or unclear information", analysis.missing_or_unclear_information],
            ["Improvement suggestions", analysis.improvement_suggestions],
            ["Recommended skills", analysis.recommended_skills],
            ["Suitable job categories", analysis.suitable_job_categories],
          ].map(([title, items]) => (
            <div className="section-gap-sm" key={title}>
              <h3>{title}</h3>
              {items?.length ? (
                <ul>{items.map((item, index) => <li key={`${title}-${index}`}>{item}</li>)}</ul>
              ) : (
                <p className="empty">No information returned.</p>
              )}
            </div>
          ))}
        </section>
      )}
    </>
  );
}
