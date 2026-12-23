import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import API from "../api";
import PageHeader, { EmptyState, LoadingState } from "../components/UI";

const SUGGESTED_PROMPTS = [
  "Review the skills in my latest resume.",
  "Find roles that fit my experience.",
  "What should I prioritize to improve my job readiness?",
];

function responseMessage(error) {
  return (
    error.response?.data?.message ||
    error.response?.data?.detail ||
    "The career assistant could not complete the request."
  );
}

export default function CareerAssistant() {
  const [searchParams] = useSearchParams();
  const resumeContext = Number(searchParams.get("resume_id"));
  const jobContext = Number(searchParams.get("job_id"));
  const resumeId = Number.isInteger(resumeContext) && resumeContext > 0
    ? resumeContext
    : null;
  const jobId = Number.isInteger(jobContext) && jobContext > 0
    ? jobContext
    : null;
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [consent, setConsent] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [agentStatus, setAgentStatus] = useState("checking");
  const [orchestrated, setOrchestrated] = useState(true);
  const [memoryEnabled, setMemoryEnabled] = useState(false);

  useEffect(() => {
    let active = true;
    API.get("/agent/health")
      .then((response) => {
        if (active) setAgentStatus(response.data.status);
      })
      .catch(() => {
        if (active) setAgentStatus("unavailable");
      });
    API.get("/student-memory/settings")
      .then((response) => {
        if (active) setMemoryEnabled(response.data.memory_enabled);
      })
      .catch(() => {
        if (active) setMemoryEnabled(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const startNewConversation = () => {
    setMessages([]);
    setConversationId(null);
    setDraft("");
    setError("");
    setConsent(false);
  };

  const sendMessage = async (event) => {
    event.preventDefault();
    const message = draft.trim();
    if (!message || sending) return;
    if (!consent) {
      setError("Consent is required before sending a message to the AI provider.");
      return;
    }

    setSending(true);
    setError("");
    setMessages((current) => [...current, { role: "user", content: message }]);
    setDraft("");
    try {
      const endpoint = orchestrated
        ? "/career-orchestrator/chat"
        : "/agent/chat";
      const response = await API.post(endpoint, {
        message,
        consent_to_external_processing: true,
        ...(conversationId ? { conversation_id: conversationId } : {}),
        ...(resumeId ? { resume_id: resumeId } : {}),
        ...(jobId ? { job_id: jobId } : {}),
      });
      const result = response.data;
      setConversationId(result.conversation_id);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: result.message,
          status: result.status,
          toolActivities: result.tool_activities || [],
          specialists: result.selected_specialists || [],
          partialResult: result.partial_result || false,
          memoryCandidates: result.memory_candidates || [],
        },
      ]);
    } catch (requestError) {
      setError(responseMessage(requestError));
    } finally {
      setConsent(false);
      setSending(false);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Career assistant"
        title="Ask Skillora about your next step"
        description="Get grounded guidance from your resumes, saved matches, and the available job database."
        action={
          <button
            className="btn btn-secondary"
            type="button"
            onClick={startNewConversation}
            disabled={sending || messages.length === 0}
          >
            New conversation
          </button>
        }
      />

      <section className="assistant-panel panel">
        <div className="assistant-status-row">
          <span
            className={`assistant-status assistant-status-${agentStatus}`}
            role="status"
          >
            {agentStatus === "ready"
              ? "Assistant ready"
              : agentStatus === "checking"
                ? "Checking assistant"
                : "Assistant unavailable"}
          </span>
          <p>Career information is used only when a relevant tool is requested.</p>
        </div>
        <div className="assistant-status-row">
          <label className="consent-field">
            <input
              type="checkbox"
              checked={orchestrated}
              onChange={(event) => setOrchestrated(event.target.checked)}
              disabled={sending}
            />
            Use bounded LangGraph multi-specialist orchestration
          </label>
          <span className="assistant-limit-note">
            {memoryEnabled
              ? "Approved student memory enabled"
              : "Persistent student memory disabled"}
          </span>
        </div>

        <section
          className="assistant-transcript"
          aria-label="Conversation"
          aria-live="polite"
          aria-relevant="additions"
        >
          {messages.length === 0 ? (
            <div className="assistant-welcome">
              <EmptyState
                title="Start with a career question"
                description="The assistant can review your resume, search jobs, explain saved matches, and identify skill gaps."
              />
              <div className="assistant-suggestions" aria-label="Suggested prompts">
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    className="assistant-suggestion"
                    key={prompt}
                    type="button"
                    disabled={sending}
                    onClick={() => setDraft(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((item, index) => (
              <article
                className={`assistant-message assistant-message-${item.role}`}
                key={`${item.role}-${index}`}
              >
                <span className="assistant-message-label">
                  {item.role === "user" ? "You" : "Skillora"}
                </span>
                <p>{item.content}</p>
                {item.specialists?.length > 0 && (
                  <div className="assistant-limit-note">
                    Specialists: {item.specialists.join(", ").replaceAll("_", " ")}
                  </div>
                )}
                {item.partialResult && (
                  <div className="assistant-limit-note">
                    Partial result: one or more specialists was skipped or failed.
                  </div>
                )}
                {item.memoryCandidates?.length > 0 && (
                  <div className="assistant-limit-note">
                    Memory candidates require review in Student Memory.
                  </div>
                )}
                {item.status === "limit_reached" && (
                  <span className="assistant-limit-note">
                    Execution limit reached
                  </span>
                )}
                {item.toolActivities?.length > 0 && (
                  <ul className="assistant-activity-list" aria-label="Tool activity">
                    {item.toolActivities.map((activity, activityIndex) => (
                      <li
                        className={`assistant-activity assistant-activity-${activity.status}`}
                        key={`${activity.tool_name}-${activityIndex}`}
                      >
                        <strong>{activity.tool_name.replaceAll("_", " ")}</strong>
                        <span>{activity.summary}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </article>
            ))
          )}
          {sending && <LoadingState message="Working through your request…" />}
        </section>

        {error && (
          <div className="alert alert-error section-gap-sm" role="alert">
            {error}
          </div>
        )}

        <form className="assistant-composer section-gap" onSubmit={sendMessage}>
          <div className="field">
            <label htmlFor="career-message">Your question</label>
            <textarea
              id="career-message"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="For example: Which skills should I strengthen for the roles I’m targeting?"
              maxLength={8000}
              rows={3}
              disabled={sending}
            />
            <span className="field-hint">{draft.length}/8000 characters</span>
          </div>
          {(resumeId || jobId) && (
            <p className="ji-muted">
              This conversation is linked to
              {resumeId ? ` resume ${resumeId}` : ""}
              {resumeId && jobId ? " and" : ""}
              {jobId ? ` job ${jobId}` : ""}.
            </p>
          )}
          <label className="consent-field assistant-consent">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              disabled={sending}
            />
            I consent to sending this message and relevant career data to the
            configured external AI provider. Conversation messages are retained
            for the configured period.
          </label>
          <button
            className="btn btn-primary"
            type="submit"
            disabled={sending || !draft.trim() || !consent}
          >
            {sending ? "Sending…" : "Send"}
          </button>
        </form>
      </section>
    </>
  );
}
