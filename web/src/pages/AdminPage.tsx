import { useEffect, useState, type FormEvent } from "react";
import { Power, Upload } from "lucide-react";
import { ApiError, apiFetch } from "../api";
import type { HealthReport, UserInfo } from "../types";

interface TraceRow {
  created_at: string;
  method: string;
  path: string;
  status_code: number;
  latency_ms: number;
  user_email: string;
  course_id: string;
  mode: string;
  model_name: string;
  tokens_in: number;
  tokens_out: number;
  audio_seconds: number;
  cost_usd: number;
}

interface CourseSummary {
  course_id: string;
  requests: number;
  tokens_in: number;
  tokens_out: number;
  audio_seconds: number;
  cost_usd: number;
  avg_latency_ms: number;
}

export function AdminPage({ onHealthChanged }: { onHealthChanged: () => void }) {
  const [health, setHealth] = useState<HealthReport | null>(null);
  const [killSwitch, setKillSwitch] = useState(false);
  const [traces, setTraces] = useState<TraceRow[]>([]);
  const [byCourse, setByCourse] = useState<CourseSummary[]>([]);
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  // Surprise course upload
  const [courseYaml, setCourseYaml] = useState("");
  const [evalJsonl, setEvalJsonl] = useState("");
  const [courseFiles, setCourseFiles] = useState<FileList | null>(null);

  // Add user
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"student" | "faculty" | "admin">("student");
  const [newCourses, setNewCourses] = useState("");

  useEffect(() => {
    void refreshAll();
  }, []);

  async function refreshAll() {
    setError("");
    try {
      const [h, ks, tr, us] = await Promise.all([
        apiFetch<HealthReport>("/health"),
        apiFetch<{ enabled: boolean }>("/admin/killswitch"),
        apiFetch<{ traces: TraceRow[]; by_course: CourseSummary[] }>("/admin/traces"),
        apiFetch<{ users: UserInfo[] }>("/auth/users"),
      ]);
      setHealth(h);
      setKillSwitch(ks.enabled);
      setTraces(tr.traces || []);
      setByCourse(tr.by_course || []);
      setUsers(us.users || []);
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError("Access denied (403). Admin role required.");
      } else {
        setError(err instanceof Error ? err.message : "Could not load admin panel.");
      }
    }
  }

  async function toggleKill() {
    setMessage("");
    try {
      const res = await apiFetch<{ enabled: boolean }>("/admin/killswitch", {
        method: "POST",
        body: JSON.stringify({ enabled: !killSwitch }),
      });
      setKillSwitch(res.enabled);
      setMessage(res.enabled ? "Kill switch turned on. Routing all LLM and TTS traffic offline." : "Kill switch turned off. Online mode restored.");
      onHealthChanged();
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not toggle kill switch.");
    }
  }

  async function uploadCourse(e: FormEvent) {
    e.preventDefault();
    setMessage("");
    setError("");
    try {
      const fd = new FormData();
      fd.append("course_yaml", courseYaml);
      fd.append("eval_jsonl", evalJsonl);
      if (courseFiles) {
        Array.from(courseFiles).forEach((f) => fd.append("files", f));
      }
      const res = await apiFetch<{
        course_id: string;
        saved_files: string[];
        enrolled_users?: string[];
        ingest?: { chunks_upserted?: number; files_processed?: number };
        ingest_error?: string | null;
      }>("/admin/courses", {
        method: "POST",
        body: fd,
      });
      const ingestNote = res.ingest
        ? `Ingested ${res.ingest.files_processed ?? res.saved_files.length} files (${res.ingest.chunks_upserted ?? 0} chunks).`
        : res.ingest_error
          ? `Ingest warning: ${res.ingest_error}`
          : "Add source files and ingest from Faculty workspace.";
      const enrollNote = res.enrolled_users?.length
        ? ` Enrolled: ${res.enrolled_users.join(", ")}.`
        : "";
      setMessage(`Course pack '${res.course_id}' saved. ${ingestNote}${enrollNote}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Course upload failed.");
    }
  }

  async function createUser(e: FormEvent) {
    e.preventDefault();
    setMessage("");
    setError("");
    try {
      await apiFetch("/auth/users", {
        method: "POST",
        body: JSON.stringify({
          email: newEmail.trim(),
          name: newName.trim(),
          password: newPassword,
          role: newRole,
          courses: newCourses.split(",").map((s) => s.trim()).filter(Boolean),
        }),
      });
      setNewEmail("");
      setNewName("");
      setNewPassword("");
      setNewCourses("");
      setMessage("User created.");
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "User creation failed.");
    }
  }

  return (
    <div className="stack">
      <section className="panel">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h1>Admin operations</h1>
          <button className={killSwitch ? "btn btn-aqua" : "btn btn-primary"} onClick={toggleKill}>
            <Power size={16} />
            {killSwitch ? "Disable kill switch (go online)" : "Enable kill switch (force offline)"}
          </button>
        </div>
        {error && <div className="error-text" role="alert" style={{ marginTop: 12 }}>{error}</div>}
        {message && <div className="panel-light" style={{ marginTop: 12 }}>{message}</div>}
      </section>

      {health && (
        <section className="panel">
          <h2>Service health</h2>
          <p className="muted" style={{ marginTop: 0 }}>
            Mode: {health.mode} | Cloud API reachable: {health.cloud_api_reachable ? "Yes" : "No"} ({health.cloud_detail})
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th>Service</th>
                <th>Status</th>
                <th>Latency (ms)</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(health.services).map(([name, st]) => (
                <tr key={name}>
                  <td>{name}</td>
                  <td>{st.ok ? "Healthy" : "Down"}</td>
                  <td>{st.latency_ms ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="panel">
        <h2>Usage per course</h2>
        <table className="data-table">
          <thead>
            <tr>
              <th>Course</th>
              <th>Requests</th>
              <th>Avg latency (ms)</th>
              <th>Tokens in / out</th>
              <th>Audio (s)</th>
              <th>Cost (USD)</th>
            </tr>
          </thead>
          <tbody>
            {byCourse.length === 0 ? (
              <tr><td colSpan={6}>No traces recorded yet.</td></tr>
            ) : (
              byCourse.map((c) => (
                <tr key={c.course_id}>
                  <td>{c.course_id}</td>
                  <td>{c.requests}</td>
                  <td>{c.avg_latency_ms}</td>
                  <td>{c.tokens_in} / {c.tokens_out}</td>
                  <td>{c.audio_seconds}</td>
                  <td>{c.cost_usd.toFixed(6)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>

      <section className="panel">
        <h2>Last 50 traces</h2>
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Method</th>
                <th>Path</th>
                <th>Status</th>
                <th>Course</th>
                <th>Mode</th>
                <th>Latency</th>
                <th>Tokens</th>
              </tr>
            </thead>
            <tbody>
              {traces.map((t, i) => (
                <tr key={i}>
                  <td>{t.created_at.slice(11, 19)}</td>
                  <td>{t.method}</td>
                  <td>{t.path}</td>
                  <td>{t.status_code}</td>
                  <td>{t.course_id || "system"}</td>
                  <td>{t.mode}</td>
                  <td>{t.latency_ms} ms</td>
                  <td>{t.tokens_in}/{t.tokens_out}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Add course pack</h2>
          <form onSubmit={uploadCourse}>
            <div className="field">
              <label htmlFor="yaml-in">course.yaml content</label>
              <textarea
                id="yaml-in"
                rows={6}
                required
                value={courseYaml}
                onChange={(e) => setCourseYaml(e.target.value)}
                placeholder="Paste course.yaml definition"
              />
            </div>
            <div className="field">
              <label htmlFor="src-files">Source files (PDF, MD, TXT, DOCX)</label>
              <input
                id="src-files"
                type="file"
                multiple
                accept=".pdf,.md,.txt,.docx"
                onChange={(e) => setCourseFiles(e.target.files)}
              />
            </div>
            <div className="field">
              <label htmlFor="eval-in">eval/questions.jsonl (optional)</label>
              <textarea
                id="eval-in"
                rows={3}
                value={evalJsonl}
                onChange={(e) => setEvalJsonl(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary">
              <Upload size={16} />
              Upload course pack
            </button>
          </form>
        </section>

        <section className="panel">
          <h2>Users</h2>
          <table className="data-table" style={{ marginBottom: 16 }}>
            <thead>
              <tr>
                <th>Email</th>
                <th>Role</th>
                <th>Courses</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td>{u.role}</td>
                  <td>{u.courses.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Create user</h3>
          <form onSubmit={createUser}>
            <div className="field">
              <label>Email</label>
              <input required type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
            </div>
            <div className="field">
              <label>Name</label>
              <input required value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="field">
              <label>Password (min 8 chars)</label>
              <input required minLength={8} type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
            </div>
            <div className="row">
              <select value={newRole} onChange={(e) => setNewRole(e.target.value as "student" | "faculty" | "admin")} style={{ padding: 8, borderRadius: 4, border: "1px solid #36382E", background: "#EDE6E3" }}>
                <option value="student">Student</option>
                <option value="faculty">Faculty</option>
                <option value="admin">Admin</option>
              </select>
              <input
                style={{ flex: 1, padding: 8, borderRadius: 4, border: "1px solid #36382E", background: "#EDE6E3" }}
                placeholder="Course ids comma separated"
                value={newCourses}
                onChange={(e) => setNewCourses(e.target.value)}
              />
            </div>
            <button className="btn btn-primary" style={{ marginTop: 12 }} type="submit">
              Add user
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
