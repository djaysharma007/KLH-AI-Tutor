import { useEffect, useRef, useState } from "react";
import { Image, Mic, Square, Upload } from "lucide-react";
import { apiFetch } from "../api";
import type { CourseConfig, ResponseEnvelope, SourceRef } from "../types";

interface PracticePageProps {
  course: CourseConfig;
  forceOffline: boolean;
}

interface QuizQuestion {
  id: string;
  question: string;
  options: string[];
  source: SourceRef;
}

interface ProgressRecord {
  course_id: string;
  attempts_count: number;
  average_score: number;
  recommended_difficulty: string;
  score_trend: Array<{ date: string; type: string; topic: string; score: number }>;
  strong_topics: string[];
  weak_topics: string[];
  lessons_completed: string[];
  next_steps: string[];
}

export function PracticePage({ course, forceOffline }: PracticePageProps) {
  const [tab, setTab] = useState<"image" | "audio" | "quiz" | "viva" | "progress">("image");
  const [error, setError] = useState("");
  const [topic, setTopic] = useState(course.topics[0] || "");

  // Image
  const [imgFile, setImgFile] = useState<File | null>(null);
  const [imgNotes, setImgNotes] = useState("");
  const [imgResult, setImgResult] = useState<ResponseEnvelope<{
    score?: number;
    detected_elements?: string[];
    missing_points?: string[];
    feedback?: string;
    message?: string;
    offline_unavailable?: boolean;
  }> | null>(null);
  const [imgBusy, setImgBusy] = useState(false);

  // Audio
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioQuestion, setAudioQuestion] = useState("");
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [audioResult, setAudioResult] = useState<{
    transcript: string;
    score: number;
    max_score: number;
    missing_points: string[];
    feedback: string;
  } | null>(null);
  const [audioBusy, setAudioBusy] = useState(false);

  // Quiz
  const [quizDiff, setQuizDiff] = useState<"beginner" | "intermediate" | "exam">("intermediate");
  const [quizCount, setQuizCount] = useState(5);
  const [quizId, setQuizId] = useState("");
  const [quizQs, setQuizQs] = useState<QuizQuestion[]>([]);
  const [quizAns, setQuizAns] = useState<Record<number, number>>({});
  const [quizReview, setQuizReview] = useState<{
    correct: number;
    total: number;
    score_pct: number;
    next_difficulty: string;
    review: Array<{ id: string; question: string; correct: boolean; explanation: string; source: SourceRef }>;
  } | null>(null);
  const [quizBusy, setQuizBusy] = useState(false);

  // Viva
  const [vivaSession, setVivaSession] = useState("");
  const [vivaQuestion, setVivaQuestion] = useState("");
  const [vivaIndex, setVivaIndex] = useState(0);
  const [vivaAnswer, setVivaAnswer] = useState("");
  const [vivaDone, setVivaDone] = useState(false);
  const [vivaFeedback, setVivaFeedback] = useState<{
    score: number;
    follow_up_question: string;
    feedback: string;
    overall_score?: number | null;
  } | null>(null);
  const [vivaBusy, setVivaBusy] = useState(false);

  // Progress
  const [progress, setProgress] = useState<ProgressRecord | null>(null);

  useEffect(() => {
    setTopic(course.topics[0] || "");
    setImgResult(null);
    setAudioResult(null);
    setQuizQs([]);
    setQuizReview(null);
    setVivaSession("");
    void loadProgress();
  }, [course.id]);

  async function loadProgress() {
    try {
      const data = await apiFetch<{ progress: ProgressRecord[] }>(`/progress?course_id=${course.id}`);
      const rec = data.progress[0] || null;
      setProgress(rec);
      if (rec?.recommended_difficulty) {
        setQuizDiff(rec.recommended_difficulty as "beginner" | "intermediate" | "exam");
      }
    } catch {
      setProgress(null);
    }
  }

  async function submitImage() {
    if (!imgFile) return;
    setError("");
    setImgBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", imgFile);
      fd.append("topic", topic);
      fd.append("notes", imgNotes);
      const env = await apiFetch<ResponseEnvelope<{
        score?: number;
        detected_elements?: string[];
        missing_points?: string[];
        feedback?: string;
        message?: string;
        offline_unavailable?: boolean;
      }>>(`/courses/${course.id}/practice/image`, { method: "POST", body: fd });
      setImgResult(env);
      await loadProgress();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Image check failed.");
    } finally {
      setImgBusy(false);
    }
  }

  async function submitAudioBlob(blob: Blob, fname: string) {
    setError("");
    setAudioBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", blob, fname);
      fd.append("topic", topic);
      fd.append("question", audioQuestion);
      fd.append("force_offline", String(forceOffline));
      const env = await apiFetch<
        ResponseEnvelope<{
          transcript: string;
          score: number;
          max_score: number;
          missing_points: string[];
          feedback: string;
        }>
      >(`/courses/${course.id}/practice/audio`, { method: "POST", body: fd });
      setAudioResult(env.result);
      await loadProgress();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Spoken answer failed.");
    } finally {
      setAudioBusy(false);
    }
  }

  async function toggleMic() {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      rec.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        stream.getTracks().forEach((t) => t.stop());
        void submitAudioBlob(blob, "spoken_answer.webm");
      };
      rec.start();
      recorderRef.current = rec;
      setRecording(true);
    } catch {
      setError("Microphone access was denied or unavailable. Upload an audio file instead.");
    }
  }

  async function startQuiz() {
    setError("");
    setQuizBusy(true);
    setQuizReview(null);
    setQuizAns({});
    try {
      const env = await apiFetch<
        ResponseEnvelope<{ quiz_id: string; questions: QuizQuestion[] }>
      >(`/courses/${course.id}/practice/quiz`, {
        method: "POST",
        body: JSON.stringify({
          topic,
          difficulty: quizDiff,
          count: quizCount,
          force_offline: forceOffline,
        }),
      });
      setQuizId(env.result.quiz_id);
      setQuizQs(env.result.questions);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Quiz generation failed.");
    } finally {
      setQuizBusy(false);
    }
  }

  async function submitQuiz() {
    setError("");
    setQuizBusy(true);
    try {
      const answers = quizQs.map((_, i) => quizAns[i] ?? -1);
      const env = await apiFetch<
        ResponseEnvelope<{
          correct: number;
          total: number;
          score_pct: number;
          next_difficulty: string;
          review: Array<{ id: string; question: string; correct: boolean; explanation: string; source: SourceRef }>;
        }>
      >(`/courses/${course.id}/practice/quiz/submit`, {
        method: "POST",
        body: JSON.stringify({ quiz_id: quizId, answers }),
      });
      setQuizReview(env.result);
      await loadProgress();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Quiz grading failed.");
    } finally {
      setQuizBusy(false);
    }
  }

  async function startViva() {
    setError("");
    setVivaBusy(true);
    setVivaDone(false);
    setVivaFeedback(null);
    try {
      const fd = new FormData();
      fd.append("action", "start");
      fd.append("topic", topic);
      fd.append("difficulty", quizDiff);
      fd.append("force_offline", String(forceOffline));
      const env = await apiFetch<
        ResponseEnvelope<{ session_id: string; question: string; question_index: number }>
      >(`/courses/${course.id}/practice/viva`, { method: "POST", body: fd });
      setVivaSession(env.result.session_id);
      setVivaQuestion(env.result.question);
      setVivaIndex(env.result.question_index);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start viva.");
    } finally {
      setVivaBusy(false);
    }
  }

  async function submitVivaAnswer() {
    if (!vivaAnswer.trim() || !vivaSession) return;
    setVivaBusy(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("action", "answer");
      fd.append("session_id", vivaSession);
      fd.append("answer_text", vivaAnswer.trim());
      fd.append("force_offline", String(forceOffline));
      const env = await apiFetch<
        ResponseEnvelope<{
          score: number;
          follow_up_question: string;
          feedback: string;
          question_index: number;
          next_question?: string | null;
          completed: boolean;
          overall_score?: number | null;
        }>
      >(`/courses/${course.id}/practice/viva`, { method: "POST", body: fd });
      setVivaFeedback({
        score: env.result.score,
        follow_up_question: env.result.follow_up_question,
        feedback: env.result.feedback,
        overall_score: env.result.overall_score,
      });
      setVivaAnswer("");
      if (env.result.completed) {
        setVivaDone(true);
        await loadProgress();
      } else {
        setVivaIndex(env.result.question_index);
        setVivaQuestion(env.result.next_question || "");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Viva answer failed.");
    } finally {
      setVivaBusy(false);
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

      <div className="tabs">
        <button className={`btn ${tab === "image" ? "btn-primary" : ""}`} onClick={() => setTab("image")}>
          {course.tasks.image.name}
        </button>
        <button className={`btn ${tab === "audio" ? "btn-primary" : ""}`} onClick={() => setTab("audio")}>
          {course.tasks.audio.name}
        </button>
        <button className={`btn ${tab === "quiz" ? "btn-primary" : ""}`} onClick={() => setTab("quiz")}>
          Quiz
        </button>
        <button className={`btn ${tab === "viva" ? "btn-primary" : ""}`} onClick={() => setTab("viva")}>
          Viva
        </button>
        <button className={`btn ${tab === "progress" ? "btn-primary" : ""}`} onClick={() => { setTab("progress"); void loadProgress(); }}>
          Progress
        </button>
      </div>

      {error && <div className="error-text" role="alert">{error}</div>}

      <div className="field" style={{ maxWidth: 360 }}>
        <label htmlFor="practice-topic">Topic</label>
        <select id="practice-topic" value={topic} onChange={(e) => setTopic(e.target.value)}>
          {course.topics.map((t) => (
            <option key={t} value={t}>{t}</option>
          ))}
        </select>
      </div>

      {tab === "image" && (
        <section className="panel">
          <h2>{course.tasks.image.name}</h2>
          <p className="muted">{course.tasks.image.description}</p>
          <div className="field">
            <label htmlFor="img-upload">Upload image (PNG, JPG, WEBP, max 10 MB)</label>
            <input
              id="img-upload"
              type="file"
              accept=".png,.jpg,.jpeg,.webp"
              onChange={(e) => setImgFile(e.target.files?.[0] || null)}
            />
          </div>
          <div className="field">
            <label htmlFor="img-notes">Notes (optional)</label>
            <input
              id="img-notes"
              value={imgNotes}
              onChange={(e) => setImgNotes(e.target.value)}
              placeholder="Explain what this image shows"
            />
          </div>
          <button className="btn btn-primary" disabled={!imgFile || imgBusy} onClick={submitImage}>
            <Image size={16} />
            {imgBusy ? "Checking image" : "Check image"}
          </button>

          {imgResult && (
            <div className="panel-light" style={{ marginTop: 16 }}>
              {imgResult.result.offline_unavailable ? (
                <div>{imgResult.result.message}</div>
              ) : (
                <>
                  <div><strong>Score: {imgResult.result.score}/10</strong></div>
                  <p>{imgResult.result.feedback}</p>
                  {imgResult.result.missing_points && imgResult.result.missing_points.length > 0 && (
                    <div>
                      <strong>Missed points:</strong>
                      <ul>
                        {imgResult.result.missing_points.map((m, i) => <li key={i}>{m}</li>)}
                      </ul>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "audio" && (
        <section className="panel">
          <h2>{course.tasks.audio.name}</h2>
          <p className="muted">{course.tasks.audio.description}</p>
          <div className="field">
            <label htmlFor="audio-q">Prompt question</label>
            <input
              id="audio-q"
              value={audioQuestion}
              onChange={(e) => setAudioQuestion(e.target.value)}
              placeholder={`Explain ${topic}`}
            />
          </div>
          <div className="row">
            <button className="btn btn-primary" disabled={audioBusy} onClick={toggleMic}>
              {recording ? <Square size={16} /> : <Mic size={16} />}
              {recording ? "Stop and score" : "Record answer"}
            </button>
            <label className="btn" htmlFor="audio-file-in">
              <Upload size={16} />
              Upload audio file
            </label>
            <input
              id="audio-file-in"
              type="file"
              accept=".wav,.mp3,.webm,.ogg,.m4a"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) {
                  setAudioFile(f);
                  void submitAudioBlob(f, f.name);
                }
              }}
            />
            {audioFile && <span className="muted">{audioFile.name}</span>}
          </div>

          {audioBusy && <p className="muted">Transcribing and scoring</p>}
          {audioResult && (
            <div className="panel-light" style={{ marginTop: 16 }}>
              <div><strong>Score: {audioResult.score}/{audioResult.max_score}</strong></div>
              <p><strong>Transcript:</strong> {audioResult.transcript}</p>
              <p><strong>Feedback:</strong> {audioResult.feedback}</p>
              {audioResult.missing_points.length > 0 && (
                <div>
                  <strong>Missing points:</strong>
                  <ul>
                    {audioResult.missing_points.map((m, i) => <li key={i}>{m}</li>)}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "quiz" && (
        <section className="panel">
          <h2>Cited quiz</h2>
          <div className="row" style={{ marginBottom: 12 }}>
            <select value={quizDiff} onChange={(e) => setQuizDiff(e.target.value as "beginner" | "intermediate" | "exam")} style={{ padding: 8, borderRadius: 4, border: "1px solid #36382E", background: "#EDE6E3" }}>
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="exam">Exam</option>
            </select>
            <select value={quizCount} onChange={(e) => setQuizCount(Number(e.target.value))} style={{ padding: 8, borderRadius: 4, border: "1px solid #36382E", background: "#EDE6E3" }}>
              <option value={5}>5 questions</option>
              <option value={7}>7 questions</option>
              <option value={10}>10 questions</option>
            </select>
            <button className="btn btn-primary" disabled={quizBusy} onClick={startQuiz}>
              {quizBusy ? "Generating" : "Generate quiz"}
            </button>
          </div>

          {quizQs.length > 0 && (
            <div className="stack">
              {quizQs.map((q, qi) => (
                <div className="panel-light" key={q.id}>
                  <div style={{ fontWeight: 600, marginBottom: 8 }}>
                    {qi + 1}. {q.question}
                    <span className="muted" style={{ marginLeft: 8 }}>
                      [{q.source.file}, p.{q.source.page}]
                    </span>
                  </div>
                  <div className="stack" style={{ gap: 6 }}>
                    {q.options.map((opt, oi) => (
                      <label key={oi} className="row" style={{ cursor: "pointer" }}>
                        <input
                          type="radio"
                          name={`q-${qi}`}
                          checked={quizAns[qi] === oi}
                          onChange={() => setQuizAns((prev) => ({ ...prev, [qi]: oi }))}
                        />
                        <span>{opt}</span>
                      </label>
                    ))}
                  </div>
                </div>
              ))}
              {!quizReview && (
                <button className="btn btn-primary" disabled={quizBusy} onClick={submitQuiz}>
                  Submit quiz
                </button>
              )}
            </div>
          )}

          {quizReview && (
            <div className="panel-light" style={{ marginTop: 16 }}>
              <h3>
                Result: {quizReview.correct}/{quizReview.total} ({quizReview.score_pct}%)
              </h3>
              <div className="muted">Next recommended difficulty: {quizReview.next_difficulty}</div>
              <ul>
                {quizReview.review.map((r) => (
                  <li key={r.id}>
                    <strong>{r.correct ? "Correct" : "Incorrect"}:</strong> {r.explanation} [{r.source.file}, p.{r.source.page}]
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {tab === "viva" && (
        <section className="panel">
          <h2>Viva practice (5 questions)</h2>
          {!vivaSession ? (
            <button className="btn btn-primary" disabled={vivaBusy} onClick={startViva}>
              {vivaBusy ? "Starting" : "Start viva"}
            </button>
          ) : (
            <div className="stack">
              {!vivaDone ? (
                <div className="panel-light">
                  <div><strong>Question {vivaIndex + 1} of 5:</strong> {vivaQuestion}</div>
                  <div className="field" style={{ marginTop: 12 }}>
                    <label htmlFor="viva-ans">Your answer</label>
                    <textarea
                      id="viva-ans"
                      rows={3}
                      value={vivaAnswer}
                      onChange={(e) => setVivaAnswer(e.target.value)}
                    />
                  </div>
                  <button className="btn btn-primary" disabled={vivaBusy || !vivaAnswer.trim()} onClick={submitVivaAnswer}>
                    {vivaBusy ? "Scoring" : "Submit answer"}
                  </button>
                </div>
              ) : (
                <div className="panel-light">
                  <h3>Viva complete</h3>
                  <div>Overall score: {vivaFeedback?.overall_score}/10</div>
                  <button className="btn" style={{ marginTop: 8 }} onClick={startViva}>
                    Start another viva
                  </button>
                </div>
              )}

              {vivaFeedback && (
                <div className="panel-light">
                  <div><strong>Last score: {vivaFeedback.score}/10</strong></div>
                  <div>{vivaFeedback.feedback}</div>
                  {vivaFeedback.follow_up_question && (
                    <div className="muted" style={{ marginTop: 4 }}>
                      Follow-up: {vivaFeedback.follow_up_question}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "progress" && (
        <section className="panel">
          <h2>Progress report: {course.title}</h2>
          {!progress ? (
            <p className="muted">No attempts recorded yet. Complete a quiz or spoken answer to see your report.</p>
          ) : (
            <div className="stack">
              <div className="row">
                <div className="panel-light"><strong>Attempts:</strong> {progress.attempts_count}</div>
                <div className="panel-light"><strong>Average score:</strong> {progress.average_score}/10</div>
                <div className="panel-light"><strong>Lessons completed:</strong> {progress.lessons_completed.length}</div>
                <div className="panel-light"><strong>Recommended level:</strong> {progress.recommended_difficulty}</div>
              </div>

              <div className="two-col">
                <div className="panel-light">
                  <h3>Strong topics</h3>
                  {progress.strong_topics.length ? (
                    <ul>{progress.strong_topics.map((t) => <li key={t}>{t}</li>)}</ul>
                  ) : (
                    <div className="muted">None recorded yet.</div>
                  )}
                </div>
                <div className="panel-light">
                  <h3>Weak topics</h3>
                  {progress.weak_topics.length ? (
                    <ul>{progress.weak_topics.map((t) => <li key={t}>{t}</li>)}</ul>
                  ) : (
                    <div className="muted">None flagged yet.</div>
                  )}
                </div>
              </div>

              <div className="panel-light">
                <h3>Next steps</h3>
                <ol>
                  {progress.next_steps.map((step, i) => <li key={i}>{step}</li>)}
                </ol>
              </div>

              {progress.score_trend.length > 0 && (
                <div className="panel-light">
                  <h3>Score trend</h3>
                  <div className="stack" style={{ gap: 8 }}>
                    {progress.score_trend.slice(-10).map((pt, i) => (
                      <div key={i}>
                        <div className="muted">
                          {pt.date} | {pt.type} | {pt.topic}: {pt.score}/10
                        </div>
                        <div className="bar-track">
                          <div className="bar-fill" style={{ width: `${Math.min(100, pt.score * 10)}%` }} />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
