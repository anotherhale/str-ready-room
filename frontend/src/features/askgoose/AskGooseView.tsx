import { useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError } from "../../services/apiClient";
import type { JevAnswer, JevCitation, JevHistoryTurn, JevStatus } from "../../types";

const SAMPLE_QUESTIONS = [
  "Where is my squadron spending the most time on administrative work rather than mission-critical tasks?",
  "What are the top three processes we could streamline or improve?",
  "What tasks can I delegate to members of my squad?",
  "Who appears to have capacity to take on more work this week?",
];

const CITATION_RE = /(\[(?:task|series|member|team|position|squadron):[A-Za-z0-9_-]+\])/g;

interface Props {
  onOpenTask: (taskId: string) => void;
  currentUserId?: string;
}

export function AskGooseView({ onOpenTask, currentUserId = "" }: Props) {
  const [status, setStatus] = useState<JevStatus | null>(null);
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<JevHistoryTurn[]>([]);
  const [answer, setAnswer] = useState<JevAnswer | null>(null);
  const [asked, setAsked] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let active = true;
    api
      .getJevStatus()
      .then((value) => active && setStatus(value))
      .catch(() => active && setStatus(null));
    return () => {
      active = false;
    };
  }, []);

  const citationsById = useMemo(() => {
    const map = new Map<string, JevCitation>();
    for (const citation of answer?.citations ?? []) map.set(citation.citation_id, citation);
    return map;
  }, [answer]);

  async function submit(text: string) {
    const clean = text.trim();
    if (clean.length < 3 || loading) return;
    setLoading(true);
    setError(null);
    setAsked(clean);
    try {
      const result = await api.askGoose(clean, history);
      setAnswer(result);
      if (result.available) {
        setHistory((prev) =>
          [
            ...prev,
            { role: "user" as const, content: clean },
            { role: "assistant" as const, content: result.answer },
          ].slice(-6),
        );
      }
      setQuestion("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "ASK GOOSE could not answer.");
      setAnswer(null);
    } finally {
      setLoading(false);
    }
  }

  function providerBadgeClass(value: JevStatus | JevAnswer | null): string {
    if (!value) return "none";
    return value.available ? value.provider_kind : "unavailable";
  }

  function providerLabel(
    value: JevStatus | JevAnswer | null,
    role: "status" | "answer" = "answer",
  ): string {
    if (!value) return "Provider status unknown";
    if (!value.available) {
      if (value.provider_kind === "none") return "No AI provider configured";
      return "Provider unavailable";
    }
    if (value.provider_kind === "live") {
      return role === "status" ? `Live model configured: ${value.provider}` : `Live model: ${value.provider}`;
    }
    if (value.provider_kind === "deterministic_fake") {
      return "Deterministic offline analysis — not a live model";
    }
    return "No AI provider configured";
  }

  function canOpenTask(citation: JevCitation): boolean {
    return Boolean(
      citation.task_id && citation.owner_id && citation.owner_id === currentUserId,
    );
  }

  function renderAnswer(text: string) {
    const parts = text.split(CITATION_RE);
    return parts.map((part, index) => {
      const citation = citationsById.get(part.slice(1, -1));
      if (!citation) return <span key={index}>{part}</span>;
      return (
        <button
          key={index}
          type="button"
          className="citation-chip"
          title={`${citation.title} — ${citation.detail}`}
          onClick={() => canOpenTask(citation) && onOpenTask(citation.task_id!)}
          disabled={!canOpenTask(citation)}
        >
          {citation.kind === "task" ? citation.title : part.slice(1, -1)}
        </button>
      );
    });
  }

  return (
    <section className="ask-goose" aria-label="ASK GOOSE">
      <header className="ask-goose-header">
        <div>
          <h1>ASK GOOSE</h1>
          <p className="muted">
            Operational questions answered from authorised squadron records. Every factual claim is cited.
          </p>
        </div>
        <span className={`provider-badge ${providerBadgeClass(answer ?? status)}`}>
          {providerLabel(answer ?? status, answer ? "answer" : "status")}
        </span>
      </header>

      {status && !status.available && (
        <div className="error-banner">
          <span>{status.detail ?? "ASK GOOSE is unavailable."}</span>
        </div>
      )}

      <div className="ask-goose-samples">
        {SAMPLE_QUESTIONS.map((sample) => (
          <button key={sample} type="button" className="btn btn-sm" onClick={() => void submit(sample)}>
            {sample}
          </button>
        ))}
      </div>

      <form
        className="ask-goose-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit(question);
        }}
      >
        <textarea
          ref={inputRef}
          value={question}
          placeholder="Ask about workload, administrative burden, delegation, or capacity…"
          rows={3}
          maxLength={1000}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
              event.preventDefault();
              void submit(question);
            }
          }}
        />
        <button className="btn primary" type="submit" disabled={loading || question.trim().length < 3}>
          {loading ? "Asking GOOSE…" : "Ask"}
        </button>
      </form>

      {loading && <div className="status">Compiling authorised context and asking the provider…</div>}
      {error && (
        <div className="error-banner">
          <span>{error}</span>
        </div>
      )}

      {answer && !loading && (
        <article className={`answer-card ${answer.grounded ? "grounded" : "ungrounded"}`}>
          <div className="answer-meta">
            <span>{providerLabel(answer, "answer")}</span>
            <span>{answer.grounded ? "Grounded in cited records" : "Ungrounded / unavailable"}</span>
            {asked && <span className="muted">Question: {asked}</span>}
          </div>

          {!answer.available && <p className="answer-unavailable">{answer.answer}</p>}
          {answer.available && <p className="answer-body">{renderAnswer(answer.answer)}</p>}

          {answer.citations.length > 0 && (
            <div className="answer-citations">
              <h3>Citations</h3>
              <ul>
                {answer.citations.map((citation) => (
                  <li key={citation.citation_id}>
                    <button
                      type="button"
                      className="citation-link"
                      onClick={() => canOpenTask(citation) && onOpenTask(citation.task_id!)}
                      disabled={!canOpenTask(citation)}
                    >
                      <strong>{citation.title}</strong>
                      <span>
                        {citation.kind} · {citation.citation_id} · {citation.detail}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {answer.warnings.length > 0 && (
            <ul className="answer-warnings">
              {answer.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}

          <details className="answer-context">
            <summary>Context used</summary>
            <p>{answer.context_summary.basis}</p>
            <p>
              {Object.entries(answer.context_summary.item_counts)
                .map(([kind, count]) => `${count} ${kind}`)
                .join(" · ")}
            </p>
            <p className="muted">
              {answer.context_summary.squadron_name ?? "No squadron context"} ·{" "}
              {answer.context_summary.timezone} · {answer.context_summary.generated_at}
            </p>
          </details>
        </article>
      )}

      {!answer && !loading && !error && (
        <div className="status">
          Ask a question above, or choose one of the demo questions. Answers are based on tasks you are
          authorised to see.
        </div>
      )}
    </section>
  );
}
