import { useState, type FormEvent } from "react";
import { FileText, Search, X } from "lucide-react";
import { apiFetch } from "../api";
import type { CourseConfig, ResponseEnvelope, SourceRef } from "../types";

interface QaPageProps {
  course: CourseConfig;
  forceOffline: boolean;
}

interface EvalRow {
  question: string;
  expected_file: string;
  expected_page: number | null;
  hit: boolean;
  rank: number | null;
}

export function QaPage({ course, forceOffline }: QaPageProps) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reply, setReply] = useState<
    ResponseEnvelope<{
      supported: boolean;
      answer: string;
      nearest_topic?: string;
      suggestion?: string;
      chunks?: Array<{ chunk_id: string; file: string; page: number; text: string; score: number }>;
    }> | null
  >(null);
  const [activeChunk, setActiveChunk] = useState<{ file: string; page: number; text: string } | null>(null);

  // Evaluation
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalData, setEvalData] = useState<{
    questions: number;
    hits_at_5: number;
    hit_rate_at_5: number;
    mrr: number;
    details: EvalRow[];
  } | null>(null);

  async function submitQuestion(e: FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError("");
    try {
      const env = await apiFetch<
        ResponseEnvelope<{
          supported: boolean;
          answer: string;
          nearest_topic?: string;
          suggestion?: string;
          chunks?: Array<{ chunk_id: string; file: string; page: number; text: string; score: number }>;
        }>
      >(`/courses/${course.id}/ask`, {
        method: "POST",
        body: JSON.stringify({ question: question.trim(), top_k: 5, force_offline: forceOffline }),
      });
      setReply(env);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Question failed.");
    } finally {
      setLoading(false);
    }
  }

  async function openSource(src: SourceRef) {
    if (src.excerpt) setActiveChunk({ file: src.file, page: src.page, text: src.excerpt });
    if (src.chunk_id) {
      try {
        const doc = await apiFetch<{ file: string; page: number; text: string }>(
          `/courses/${course.id}/chunks/${src.chunk_id}`
        );
        setActiveChunk(doc);
      } catch {
        // Retain excerpt
      }
    }
  }

  async function runEval() {
    setEvalLoading(true);
    setError("");
    try {
      const env = await apiFetch<
        ResponseEnvelope<{
          questions: number;
          hits_at_5: number;
          hit_rate_at_5: number;
          mrr: number;
          details: EvalRow[];
        }>
      >(`/courses/${course.id}/eval`, { method: "POST" });
      setEvalData(env.result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed.");
    } finally {
      setEvalLoading(false);
    }
  }

  return (
    <div className="stack">
      {course.notice && (
        <div className="notice-bar" role="note">
          <strong>Notice:</strong>
          <span>{course.notice}</span>
        </div>
      )}

      <section className="panel">
        <h1>Course Q&amp;A: {course.title}</h1>
        <p className="muted" style={{ marginTop: 0 }}>
          Task: {course.tasks.text.name}. Answers draw strictly from the top 5 chunks of this course.
        </p>

        <form onSubmit={submitQuestion} className="row" style={{ alignItems: "flex-end" }}>
          <div className="field" style={{ flex: 1, marginBottom: 0 }}>
            <label htmlFor="qa-input">Ask a question</label>
            <input
              id="qa-input"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder={`Ask about ${course.topics.slice(0, 2).join(" or ")}`}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            <Search size={16} />
            {loading ? "Searching" : "Ask"}
          </button>
        </form>

        {error && (
          <div className="error-text" role="alert" style={{ marginTop: 12 }}>
            {error}
          </div>
        )}

        {reply && (
          <div className="panel-light" style={{ marginTop: 16 }}>
            <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
              {reply.result.answer}
            </div>
            {!reply.result.supported && reply.result.suggestion && (
              <div className="muted" style={{ marginBottom: 8 }}>
                No source covers this. {reply.result.suggestion}
              </div>
            )}
            {reply.sources.length > 0 && (
              <div className="row" style={{ marginTop: 8 }}>
                {reply.sources.map((s, idx) => (
                  <button key={`${s.chunk_id}-${idx}`} className="source-chip" onClick={() => openSource(s)}>
                    <FileText size={12} />
                    {s.file}, p.{s.page}
                  </button>
                ))}
              </div>
            )}
            <div className="muted" style={{ marginTop: 12 }}>
              Mode: {reply.model.mode} | Model: {reply.model.name} | Latency: {reply.metrics.latency_ms} ms
            </div>

            {reply.result.chunks && reply.result.chunks.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <h3>Retrieved chunks (top 5)</h3>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Page</th>
                      <th>Similarity</th>
                      <th>Excerpt</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reply.result.chunks.map((c) => (
                      <tr key={c.chunk_id}>
                        <td>{c.file}</td>
                        <td>{c.page}</td>
                        <td>{c.score.toFixed(3)}</td>
                        <td>
                          <button
                            className="btn"
                            onClick={() => setActiveChunk({ file: c.file, page: c.page, text: c.text })}
                          >
                            View text
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>

      <section className="panel">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
          <div>
            <h2 style={{ marginBottom: 4 }}>Retrieval evaluation</h2>
            <div className="muted">Runs eval/questions.jsonl against this course index.</div>
          </div>
          <button className="btn btn-primary" disabled={evalLoading} onClick={runEval}>
            {evalLoading ? "Running eval" : "Run eval"}
          </button>
        </div>

        {evalData && (
          <div className="stack">
            <div className="row">
              <div className="panel-light">
                <strong>Hit Rate@5:</strong> {(evalData.hit_rate_at_5 * 100).toFixed(1)}% ({evalData.hits_at_5}/{evalData.questions})
              </div>
              <div className="panel-light">
                <strong>MRR:</strong> {evalData.mrr.toFixed(4)}
              </div>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Question</th>
                  <th>Expected source</th>
                  <th>Hit</th>
                  <th>Rank</th>
                </tr>
              </thead>
              <tbody>
                {evalData.details.map((row, idx) => (
                  <tr key={idx}>
                    <td>{row.question}</td>
                    <td>
                      {row.expected_file}
                      {row.expected_page ? `, p.${row.expected_page}` : ""}
                    </td>
                    <td>{row.hit ? "Yes" : "No"}</td>
                    <td>{row.rank ?? "Miss"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {activeChunk && (
        <div className="modal-backdrop" onClick={() => setActiveChunk(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()}>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <h2 style={{ margin: 0 }}>
                {activeChunk.file}, page {activeChunk.page}
              </h2>
              <button className="btn" onClick={() => setActiveChunk(null)}>
                <X size={16} />
                Close
              </button>
            </div>
            <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{activeChunk.text}</p>
          </div>
        </div>
      )}
    </div>
  );
}
