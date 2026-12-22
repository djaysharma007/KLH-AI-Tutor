import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  Hand,
  Mic,
  Pause,
  Play,
  RotateCcw,
  Square,
  FileText,
  X,
} from "lucide-react";
import { apiFetch, withTokenUrl } from "../api";
import { Robot } from "../components/Robot";
import { SlideCanvas } from "../components/SlideCanvas";
import type { CourseConfig, DeckJSON, ResponseEnvelope, SourceRef } from "../types";

interface LessonPageProps {
  course: CourseConfig;
  forceOffline: boolean;
}

function fmtTime(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${r.toString().padStart(2, "0")}`;
}

export function LessonPage({ course, forceOffline }: LessonPageProps) {
  const [lessons, setLessons] = useState<DeckJSON[]>([]);
  const [deck, setDeck] = useState<DeckJSON | null>(null);

  const [topic, setTopic] = useState(course.topics[0] || "");
  const [level, setLevel] = useState<"beginner" | "intermediate" | "exam">("intermediate");
  const [lengthMin, setLengthMin] = useState<5 | 10>(5);
  const [building, setBuilding] = useState(false);
  const [jobProgress, setJobProgress] = useState(0);
  const [jobMessage, setJobMessage] = useState("");
  const [error, setError] = useState("");

  // Player state
  const [slideIdx, setSlideIdx] = useState(0);
  const [bulletIdx, setBulletIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [elapsedS, setElapsedS] = useState(0);
  const [completedSlides, setCompletedSlides] = useState<Set<number>>(new Set());
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const fallbackTimerRef = useRef<number | null>(null);

  // Raise hand / Ask tutor state
  const [handOpen, setHandOpen] = useState(false);
  const [recording, setRecording] = useState(false);
  const [tutorQuestion, setTutorQuestion] = useState("");
  const [tutorLoading, setTutorLoading] = useState(false);
  const [tutorReply, setTutorReply] = useState<{
    transcript: string;
    answer: string;
    sources: SourceRef[];
    audio_url?: string | null;
    suggestion?: string | null;
  } | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const tutorAudioRef = useRef<HTMLAudioElement | null>(null);

  // Citation modal
  const [activeSource, setActiveSource] = useState<{ file: string; page: number; text: string } | null>(null);

  // 3 Check questions
  const [showChecks, setShowChecks] = useState(false);
  const [checkAnswers, setCheckAnswers] = useState<Record<number, string>>({});
  const [checkResult, setCheckResult] = useState<{ score: number; feedback: string; missing_points: string[] } | null>(null);
  const [submittingCheck, setSubmittingCheck] = useState(false);

  useEffect(() => {
    setTopic(course.topics[0] || "");
    setDeck(null);
    setSlideIdx(0);
    setBulletIdx(0);
    setPlaying(false);
    setCompletedSlides(new Set());
    setTutorReply(null);
    setShowChecks(false);
    setCheckResult(null);
    void loadLessons();
  }, [course.id]);

  async function loadLessons() {
    try {
      const data = await apiFetch<{ lessons: DeckJSON[] }>(`/courses/${course.id}/lessons`);
      setLessons(data.lessons || []);
      if (data.lessons && data.lessons.length > 0 && !deck) {
        setDeck(data.lessons[0]);
      }
    } catch {
      setLessons([]);
    }
  }

  async function startBuild() {
    setError("");
    if (!topic.trim()) {
      setError("Enter a topic to build a lesson.");
      return;
    }
    setBuilding(true);
    setJobProgress(5);
    setJobMessage("Starting lesson build");
    try {
      const start = await apiFetch<{ job_id: string; lesson_id: string }>(
        `/courses/${course.id}/lessons`,
        {
          method: "POST",
          body: JSON.stringify({
            topic: topic.trim(),
            level,
            length_min: lengthMin,
            force_offline: forceOffline,
          }),
        }
      );

      let done = false;
      while (!done) {
        await new Promise((r) => setTimeout(r, 1500));
        const job = await apiFetch<{
          status: string;
          progress: number;
          message: string;
          lesson_id?: string;
          error?: string;
        }>(`/jobs/${start.job_id}`);
        setJobProgress(job.progress);
        setJobMessage(job.message);
        if (job.status === "completed" && job.lesson_id) {
          const built = await apiFetch<DeckJSON>(`/lessons/${job.lesson_id}`);
          setDeck(built);
          setSlideIdx(0);
          setBulletIdx(0);
          setCompletedSlides(new Set());
          setShowChecks(false);
          setCheckResult(null);
          await loadLessons();
          done = true;
        } else if (job.status === "failed") {
          setError(job.error || "Lesson build failed. Check course ingestion and model availability.");
          done = true;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not build lesson.");
    } finally {
      setBuilding(false);
    }
  }

  const currentSlide = deck?.slides[slideIdx] || null;
  const currentBullet = currentSlide?.bullets[bulletIdx] || null;

  function clearTimers() {
    if (fallbackTimerRef.current !== null) {
      window.clearTimeout(fallbackTimerRef.current);
      fallbackTimerRef.current = null;
    }
  }

  function advanceBullet() {
    if (!deck || !currentSlide) return;
    if (bulletIdx + 1 < currentSlide.bullets.length) {
      setBulletIdx((i) => i + 1);
      return;
    }
    setCompletedSlides((prev) => new Set(prev).add(slideIdx));
    if (slideIdx + 1 < deck.slides.length) {
      setSlideIdx((s) => s + 1);
      setBulletIdx(0);
    } else {
      setPlaying(false);
      setShowChecks(true);
      void apiFetch(`/courses/${course.id}/lessons/watched`, {
        method: "POST",
        body: JSON.stringify({ lesson_id: deck.lesson_id, topic: deck.topic }),
      }).catch(() => undefined);
    }
  }

  useEffect(() => {
    clearTimers();
    const audio = audioRef.current;
    if (!playing || !deck || !currentSlide || handOpen) {
      if (audio) audio.pause();
      return;
    }

    if (currentBullet && currentBullet.audio_url && audio) {
      const targetSrc = withTokenUrl(currentBullet.audio_url);
      if (audio.getAttribute("data-src") !== targetSrc) {
        audio.setAttribute("data-src", targetSrc);
        audio.src = targetSrc;
      }
      audio.playbackRate = speed;
      audio.play().catch(() => {
        fallbackTimerRef.current = window.setTimeout(advanceBullet, Math.max(2500, 4000 / speed));
      });
    } else {
      const waitMs = Math.max(2200, ((currentBullet?.duration_s || 3) * 1000) / speed);
      fallbackTimerRef.current = window.setTimeout(advanceBullet, waitMs);
    }

    return () => clearTimers();
  }, [playing, slideIdx, bulletIdx, deck?.lesson_id, handOpen]);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = speed;
    }
  }, [speed]);

  function handleReplay() {
    clearTimers();
    if (audioRef.current) {
      audioRef.current.currentTime = 0;
    }
    setPlaying(true);
  }

  function handlePrevSlide() {
    clearTimers();
    if (slideIdx > 0) {
      setSlideIdx((s) => s - 1);
      setBulletIdx(0);
      setShowChecks(false);
    }
  }

  function handleNextSlide() {
    clearTimers();
    if (!deck) return;
    setCompletedSlides((prev) => new Set(prev).add(slideIdx));
    if (slideIdx + 1 < deck.slides.length) {
      setSlideIdx((s) => s + 1);
      setBulletIdx(0);
    } else {
      setPlaying(false);
      setShowChecks(true);
    }
  }

  function openRaiseHand() {
    setPlaying(false);
    if (audioRef.current) audioRef.current.pause();
    setHandOpen(true);
  }

  function resumeFromTutor() {
    if (tutorAudioRef.current) tutorAudioRef.current.pause();
    setHandOpen(false);
    setPlaying(true);
  }

  async function toggleRecord() {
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
        void askTutor(blob);
      };
      rec.start();
      recorderRef.current = rec;
      setRecording(true);
    } catch {
      setError("Microphone unavailable. Type your question in the Ask the tutor box.");
    }
  }

  async function askTutor(audioBlob?: Blob) {
    setTutorLoading(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("lesson_id", deck?.lesson_id || "");
      fd.append("bullet_id", currentBullet?.id || "");
      fd.append("force_offline", String(forceOffline));
      if (audioBlob) {
        fd.append("file", audioBlob, "question.webm");
      } else {
        fd.append("question_text", tutorQuestion);
      }
      const env = await apiFetch<
        ResponseEnvelope<{
          transcript: string;
          answer: string;
          audio_url?: string | null;
          suggestion?: string | null;
        }>
      >(`/courses/${course.id}/raise-hand`, { method: "POST", body: fd });
      setTutorReply({
        transcript: env.result.transcript,
        answer: env.result.answer,
        sources: env.sources || [],
        audio_url: env.result.audio_url,
        suggestion: env.result.suggestion,
      });
      if (env.result.audio_url && tutorAudioRef.current) {
        tutorAudioRef.current.src = withTokenUrl(env.result.audio_url);
        tutorAudioRef.current.play().catch(() => undefined);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not answer right now.");
    } finally {
      setTutorLoading(false);
    }
  }

  async function openCitation(src: SourceRef) {
    if (src.excerpt) {
      setActiveSource({ file: src.file, page: src.page, text: src.excerpt });
    }
    if (src.chunk_id) {
      try {
        const chunk = await apiFetch<{ file: string; page: number; text: string }>(
          `/courses/${course.id}/chunks/${src.chunk_id}`
        );
        setActiveSource(chunk);
      } catch {
        // Keep excerpt preview
      }
    }
  }

  async function submitCheckAnswers() {
    if (!deck) return;
    setSubmittingCheck(true);
    try {
      const answers = deck.check_questions.slice(0, 3).map((q, idx) => ({
        question: q.question,
        expected: q.expected_points.join("; "),
        answer: checkAnswers[idx] || "",
      }));
      const env = await apiFetch<
        ResponseEnvelope<{ score: number; feedback: string; missing_points: string[] }>
      >(`/courses/${course.id}/practice/check`, {
        method: "POST",
        body: JSON.stringify({
          lesson_id: deck.lesson_id,
          topic: deck.topic,
          answers,
          force_offline: forceOffline,
        }),
      });
      setCheckResult(env.result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not score check questions.");
    } finally {
      setSubmittingCheck(false);
    }
  }

  const captionText = currentBullet
    ? currentBullet.narration
    : currentSlide?.speaker_notes || currentSlide?.title || "Select or build a lesson to start.";

  return (
    <div className="stack">
      {course.notice && (
        <div className="notice-bar" role="note">
          <strong>Notice:</strong>
          <span>{course.notice}</span>
        </div>
      )}

      {/* Lesson Builder Bar */}
      <section className="panel">
        <div className="row" style={{ alignItems: "flex-end", justifyContent: "space-between" }}>
          <div className="row" style={{ alignItems: "flex-end", flex: 1 }}>
            <div className="field" style={{ marginBottom: 0, minWidth: 220, flex: 1 }}>
              <label htmlFor="topic-input">Lesson topic</label>
              <input
                id="topic-input"
                list="course-topics"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Enter a topic from this course"
              />
              <datalist id="course-topics">
                {course.topics.map((t) => (
                  <option key={t} value={t} />
                ))}
              </datalist>
            </div>

            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="level-select">Level</label>
              <select
                id="level-select"
                value={level}
                onChange={(e) => setLevel(e.target.value as "beginner" | "intermediate" | "exam")}
              >
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="exam">Exam</option>
              </select>
            </div>

            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="length-select">Length</label>
              <select
                id="length-select"
                value={lengthMin}
                onChange={(e) => setLengthMin(Number(e.target.value) as 5 | 10)}
              >
                <option value={5}>5 min</option>
                <option value={10}>10 min</option>
              </select>
            </div>

            <button className="btn btn-primary" disabled={building} onClick={startBuild}>
              {building ? `Building (${jobProgress}%)` : "Build lesson"}
            </button>
          </div>

          {lessons.length > 0 && (
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="saved-lesson">Saved lessons</label>
              <select
                id="saved-lesson"
                value={deck?.lesson_id || ""}
                onChange={(e) => {
                  const found = lessons.find((l) => l.lesson_id === e.target.value);
                  if (found) {
                    setDeck(found);
                    setSlideIdx(0);
                    setBulletIdx(0);
                    setPlaying(false);
                    setCompletedSlides(new Set());
                    setShowChecks(false);
                    setCheckResult(null);
                  }
                }}
              >
                {lessons.map((l) => (
                  <option key={l.lesson_id} value={l.lesson_id}>
                    {l.topic} ({l.level}, {l.status})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {building && (
          <div style={{ marginTop: 12 }}>
            <div className="muted">{jobMessage}</div>
            <div className="bar-track" style={{ marginTop: 4 }}>
              <div className="bar-fill" style={{ width: `${jobProgress}%` }} />
            </div>
          </div>
        )}

        {error && (
          <div className="error-text" role="alert" style={{ marginTop: 12 }}>
            {error}
          </div>
        )}
      </section>

      {/* Main 10-part lecture room */}
      {deck && currentSlide ? (
        <div className="lecture-grid">
          {/* Centre (~65%): Slide + Highlight + Robot + Captions + Controls */}
          <div className="stack">
            <div className="slide-stage">
              <SlideCanvas
                courseTitle={deck.course_title}
                level={deck.level}
                lengthMin={deck.length_min}
                slide={currentSlide}
                activeBulletIdx={bulletIdx}
                notice={deck.notice}
                onSelectBullet={(idx) => {
                  setBulletIdx(idx);
                  setPlaying(true);
                }}
              />
              <Robot speaking={playing && !handOpen} />
            </div>

            <div className="caption-box" aria-live="polite">
              {captionText}
            </div>

            <audio
              ref={audioRef}
              onTimeUpdate={(e) => setElapsedS((e.target as HTMLAudioElement).currentTime)}
              onEnded={advanceBullet}
              style={{ display: "none" }}
            />
            <audio ref={tutorAudioRef} style={{ display: "none" }} />

            <div className="controls-bar">
              <button className="btn" onClick={handlePrevSlide} disabled={slideIdx === 0}>
                <ChevronLeft size={16} />
                Back
              </button>
              <button className="btn btn-primary" onClick={() => setPlaying((p) => !p)}>
                {playing ? <Pause size={16} /> : <Play size={16} />}
                {playing ? "Pause" : "Play"}
              </button>
              <button className="btn" onClick={handleReplay}>
                <RotateCcw size={16} />
                Replay
              </button>
              <button className="btn" onClick={handleNextSlide}>
                Next
                <ChevronRight size={16} />
              </button>

              <label className="muted" htmlFor="speed-select" style={{ marginLeft: 4 }}>
                Speed
              </label>
              <select
                id="speed-select"
                value={speed}
                onChange={(e) => setSpeed(Number(e.target.value))}
                style={{ padding: "6px 8px", borderRadius: 4, border: "1px solid #36382E", background: "#EDE6E3" }}
              >
                <option value={0.75}>0.75x</option>
                <option value={1}>1.0x</option>
                <option value={1.25}>1.25x</option>
                <option value={1.5}>1.5x</option>
              </select>

              <span className="muted" style={{ marginLeft: 4 }}>
                {fmtTime(elapsedS)} / {fmtTime(deck.total_duration_s)}
              </span>

              <button className="btn btn-raise" onClick={openRaiseHand} style={{ marginLeft: "auto" }}>
                <Hand size={18} />
                Raise hand
              </button>

              <a
                className="btn"
                href={withTokenUrl(deck.pptx_url || `/lessons/${deck.lesson_id}/pptx`)}
                download
              >
                <Download size={16} />
                Download .pptx
              </a>
            </div>

            {showChecks && deck.check_questions.length > 0 && (
              <section className="panel">
                <h2>Check questions</h2>
                <p className="muted" style={{ marginTop: 0 }}>
                  Answer these 3 questions based on the slides to save your score to your progress report.
                </p>
                {deck.check_questions.slice(0, 3).map((q, idx) => (
                  <div className="field" key={q.id}>
                    <label htmlFor={`check-${idx}`}>
                      {idx + 1}. {q.question}
                    </label>
                    <input
                      id={`check-${idx}`}
                      value={checkAnswers[idx] || ""}
                      onChange={(e) =>
                        setCheckAnswers((prev) => ({ ...prev, [idx]: e.target.value }))
                      }
                      placeholder="Write your short answer"
                    />
                  </div>
                ))}
                <button
                  className="btn btn-primary"
                  disabled={submittingCheck}
                  onClick={submitCheckAnswers}
                >
                  {submittingCheck ? "Scoring" : "Submit check answers"}
                </button>
                {checkResult && (
                  <div className="panel-light" style={{ marginTop: 12 }}>
                    <strong>Score: {checkResult.score}/10</strong>
                    <div>{checkResult.feedback}</div>
                    {checkResult.missing_points.length > 0 && (
                      <div className="muted">
                        Missing: {checkResult.missing_points.join(", ")}
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}
          </div>

          {/* Right column: Outline (7) + Ask the tutor (8) */}
          <aside className="stack">
            <section className="panel">
              <h2>Lesson outline</h2>
              <div className="outline-list">
                {deck.slides.map((s, idx) => {
                  const status =
                    idx === slideIdx ? "Current" : completedSlides.has(idx) ? "Done" : "Next";
                  return (
                    <button
                      key={s.slide_no}
                      className={`outline-item ${idx === slideIdx ? "current" : completedSlides.has(idx) ? "done" : ""}`}
                      onClick={() => {
                        setSlideIdx(idx);
                        setBulletIdx(0);
                        setShowChecks(false);
                      }}
                    >
                      <span>
                        {s.slide_no}. {s.title}
                      </span>
                      <span>{status}</span>
                    </button>
                  );
                })}
              </div>
              <div style={{ marginTop: 8 }} className="muted">
                Model: {deck.model.provider || "local"} ({deck.model.mode})
              </div>
            </section>

            <section className="panel">
              <h2>Ask the tutor</h2>
              {handOpen && (
                <div className="panel-light" style={{ marginBottom: 12 }}>
                  Paused on slide {currentSlide.slide_no}
                  {currentBullet ? `, bullet ${bulletIdx + 1}` : ""}.
                </div>
              )}

              <div className="field">
                <label htmlFor="tutor-q">Your question</label>
                <textarea
                  id="tutor-q"
                  rows={2}
                  value={tutorQuestion}
                  onChange={(e) => setTutorQuestion(e.target.value)}
                  placeholder="Ask about the current slide or course"
                />
              </div>

              <div className="row">
                <button
                  className="btn btn-primary"
                  disabled={tutorLoading || !tutorQuestion.trim()}
                  onClick={() => askTutor()}
                >
                  {tutorLoading ? "Answering" : "Ask tutor"}
                </button>
                <button className="btn" disabled={tutorLoading} onClick={toggleRecord}>
                  {recording ? <Square size={16} /> : <Mic size={16} />}
                  {recording ? "Stop recording" : "Speak question"}
                </button>
                {handOpen && (
                  <button className="btn btn-aqua" onClick={resumeFromTutor}>
                    Resume
                  </button>
                )}
              </div>

              {tutorReply && (
                <div className="panel-light" style={{ marginTop: 12 }}>
                  <div className="muted">Asked: {tutorReply.transcript}</div>
                  <p style={{ margin: "8px 0" }}>{tutorReply.answer}</p>
                  {tutorReply.suggestion && <div className="muted">{tutorReply.suggestion}</div>}
                  {tutorReply.sources.length > 0 && (
                    <div className="row" style={{ marginTop: 8 }}>
                      {tutorReply.sources.map((s, idx) => (
                        <button
                          key={`${s.chunk_id}-${idx}`}
                          className="source-chip"
                          onClick={() => openCitation(s)}
                        >
                          <FileText size={12} />
                          {s.file}, p.{s.page}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>
          </aside>
        </div>
      ) : (
        <section className="panel-light">
          <h2>No lesson open</h2>
          <p className="muted" style={{ marginBottom: 0 }}>
            Choose a topic above and click Build lesson to generate cited slides, speaker notes, audio clips, and a downloadable .pptx deck.
          </p>
        </section>
      )}

      {activeSource && (
        <div className="modal-backdrop" onClick={() => setActiveSource(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()}>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <h2 style={{ margin: 0 }}>
                {activeSource.file}, page {activeSource.page}
              </h2>
              <button className="btn" onClick={() => setActiveSource(null)}>
                <X size={16} />
                Close
              </button>
            </div>
            <p style={{ whiteSpace: "pre-wrap", margin: 0 }}>{activeSource.text}</p>
          </div>
        </div>
      )}
    </div>
  );
}
