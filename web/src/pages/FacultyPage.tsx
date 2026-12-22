import { useEffect, useState } from "react";
import { RefreshCw, Save, UploadCloud } from "lucide-react";
import { ApiError, apiFetch } from "../api";
import type { CourseConfig, DeckJSON } from "../types";

interface FacultyPageProps {
  course: CourseConfig;
}

interface ClassReport {
  students_count: number;
  students: Array<{ email: string; lessons_watched: number; attempts: number; average_score: number }>;
  total_attempts: number;
  class_average: number;
  weakest_topics: Array<{ topic: string; average_score: number; attempts: number }>;
}

export function FacultyPage({ course }: FacultyPageProps) {
  const [lessons, setLessons] = useState<DeckJSON[]>([]);
  const [selected, setSelected] = useState<DeckJSON | null>(null);
  const [classReport, setClassReport] = useState<ClassReport | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Local edits per bullet id
  const [edits, setEdits] = useState<Record<string, { text: string; narration: string }>>({});

  useEffect(() => {
    void loadAll();
  }, [course.id]);

  async function loadAll() {
    setError("");
    try {
      const [ls, cr] = await Promise.all([
        apiFetch<{ lessons: DeckJSON[] }>(`/courses/${course.id}/lessons`),
        apiFetch<ClassReport>(`/courses/${course.id}/class`),
      ]);
      setLessons(ls.lessons || []);
      setClassReport(cr);
      if (ls.lessons && ls.lessons.length > 0) {
        pickLesson(ls.lessons[0]);
      } else {
        setSelected(null);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError("Access denied (403). Faculty or admin role required for this course.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load faculty data.");
      }
    }
  }

  function pickLesson(d: DeckJSON) {
    setSelected(d);
    const map: Record<string, { text: string; narration: string }> = {};
    for (const s of d.slides) {
      for (const b of s.bullets) {
        map[b.id] = { text: b.text, narration: b.narration };
      }
    }
    setEdits(map);
  }

  async function runIngest() {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const env = await apiFetch<{ result: { chunks_upserted: number; files_processed: number; pages_extracted: number } }>(
        `/courses/${course.id}/ingest`,
        { method: "POST" }
      );
      setMessage(
        `Ingested ${env.result.files_processed} files (${env.result.pages_extracted} pages, ${env.result.chunks_upserted} chunks).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingest failed.");
    } finally {
      setBusy(false);
    }
  }

  async function saveSlide(slideNo: number) {
    if (!selected) return;
    const slide = selected.slides.find((s) => s.slide_no === slideNo);
    if (!slide) return;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const bullets = slide.bullets.map((b) => ({
        id: b.id,
        text: edits[b.id]?.text ?? b.text,
        narration: edits[b.id]?.narration ?? b.narration,
      }));
      const updated = await apiFetch<DeckJSON>(
        `/lessons/${selected.lesson_id}/slides/${slideNo}`,
        {
          method: "PATCH",
          body: JSON.stringify({ bullets, regenerate_audio: true }),
        }
      );
      pickLesson(updated);
      setMessage(`Slide ${slideNo} saved and audio regenerated.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed.");
    } finally {
      setBusy(false);
    }
  }

  async function publishSelected() {
    if (!selected) return;
    setBusy(true);
    setMessage("");
    try {
      const updated = await apiFetch<DeckJSON>(`/lessons/${selected.lesson_id}/publish`, {
        method: "POST",
      });
      pickLesson(updated);
      setMessage("Lesson published for students.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <section className="panel">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h1>Faculty workspace: {course.title}</h1>
          <button className="btn btn-primary" disabled={busy} onClick={runIngest}>
            <RefreshCw size={16} />
            Ingest course sources
          </button>
        </div>
        {error && <div className="error-text" role="alert" style={{ marginTop: 12 }}>{error}</div>}
        {message && <div className="panel-light" style={{ marginTop: 12 }}>{message}</div>}
      </section>

      {classReport && (
        <section className="panel">
          <h2>Class progress</h2>
          <div className="row" style={{ marginBottom: 12 }}>
            <div className="panel-light"><strong>Students:</strong> {classReport.students_count}</div>
            <div className="panel-light"><strong>Attempts:</strong> {classReport.total_attempts}</div>
            <div className="panel-light"><strong>Class average:</strong> {classReport.class_average}/10</div>
          </div>

          <div className="two-col">
            <div>
              <h3>Students</h3>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Email</th>
                    <th>Lessons</th>
                    <th>Attempts</th>
                    <th>Average</th>
                  </tr>
                </thead>
                <tbody>
                  {classReport.students.length === 0 ? (
                    <tr><td colSpan={4}>No student activity yet.</td></tr>
                  ) : (
                    classReport.students.map((st) => (
                      <tr key={st.email}>
                        <td>{st.email}</td>
                        <td>{st.lessons_watched}</td>
                        <td>{st.attempts}</td>
                        <td>{st.average_score}/10</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div>
              <h3>3 weakest topics</h3>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Topic</th>
                    <th>Attempts</th>
                    <th>Average</th>
                  </tr>
                </thead>
                <tbody>
                  {classReport.weakest_topics.length === 0 ? (
                    <tr><td colSpan={3}>No graded attempts yet.</td></tr>
                  ) : (
                    classReport.weakest_topics.map((wt) => (
                      <tr key={wt.topic}>
                        <td>{wt.topic}</td>
                        <td>{wt.attempts}</td>
                        <td>{wt.average_score}/10</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {lessons.length > 0 && selected && (
        <section className="panel">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
            <div className="row">
              <label htmlFor="fac-lesson"><strong>Lesson:</strong></label>
              <select
                id="fac-lesson"
                value={selected.lesson_id}
                onChange={(e) => {
                  const found = lessons.find((l) => l.lesson_id === e.target.value);
                  if (found) pickLesson(found);
                }}
                style={{ padding: 6, border: "1px solid #36382E", borderRadius: 4, background: "#EDE6E3" }}
              >
                {lessons.map((l) => (
                  <option key={l.lesson_id} value={l.lesson_id}>
                    {l.topic} ({l.status})
                  </option>
                ))}
              </select>
            </div>

            <button className="btn btn-aqua" disabled={busy} onClick={publishSelected}>
              <UploadCloud size={16} />
              {selected.status === "published" ? "Republish lesson" : "Publish lesson"}
            </button>
          </div>

          <div className="stack">
            {selected.slides.map((s) => (
              <div className="panel-light" key={s.slide_no}>
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
                  <h3>
                    Slide {s.slide_no}: {s.title} ({s.layout})
                  </h3>
                  {s.bullets.length > 0 && (
                    <button className="btn btn-primary" disabled={busy} onClick={() => saveSlide(s.slide_no)}>
                      <Save size={16} />
                      Save and regenerate audio
                    </button>
                  )}
                </div>
                {s.bullets.map((b) => (
                  <div key={b.id} style={{ marginBottom: 12 }}>
                    <div className="field">
                      <label>Bullet {b.id}</label>
                      <input
                        value={edits[b.id]?.text ?? b.text}
                        onChange={(e) =>
                          setEdits((prev) => ({
                            ...prev,
                            [b.id]: { ...prev[b.id], text: e.target.value },
                          }))
                        }
                      />
                    </div>
                    <div className="field">
                      <label>Narration ({b.duration_s}s)</label>
                      <textarea
                        rows={2}
                        value={edits[b.id]?.narration ?? b.narration}
                        onChange={(e) =>
                          setEdits((prev) => ({
                            ...prev,
                            [b.id]: { ...prev[b.id], narration: e.target.value },
                          }))
                        }
                      />
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
