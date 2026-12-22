import { useEffect, useState } from "react";
import {
  BookOpen,
  ClipboardCheck,
  GraduationCap,
  LogOut,
  MessageSquare,
  Shield,
  Wifi,
  WifiOff,
} from "lucide-react";
import { apiFetch, clearSession, getAccessToken, getStoredUser } from "./api";
import { AdminPage } from "./pages/AdminPage";
import { FacultyPage } from "./pages/FacultyPage";
import { LessonPage } from "./pages/LessonPage";
import { LoginPage } from "./pages/LoginPage";
import { PracticePage } from "./pages/PracticePage";
import { QaPage } from "./pages/QaPage";
import type { CourseConfig, HealthReport, UserInfo } from "./types";

type RouteKey = "lesson" | "qa" | "practice" | "faculty" | "admin";

function readHashRoute(): RouteKey {
  const h = window.location.hash.replace(/^#\/?/, "").split("?")[0];
  if (h === "qa" || h === "practice" || h === "faculty" || h === "admin") return h;
  return "lesson";
}

export function App() {
  const [user, setUser] = useState<UserInfo | null>(() => (getAccessToken() ? getStoredUser() : null));
  const [route, setRoute] = useState<RouteKey>(readHashRoute);
  const [courses, setCourses] = useState<CourseConfig[]>([]);
  const [courseId, setCourseId] = useState("");
  const [mode, setMode] = useState<"online" | "offline">("online");
  const [loadingCourses, setLoadingCourses] = useState(false);

  useEffect(() => {
    const onHash = () => setRoute(readHashRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  async function refreshHealth() {
    try {
      const h = await apiFetch<HealthReport>("/health");
      setMode(h.mode === "online" ? "online" : "offline");
    } catch {
      setMode("offline");
    }
  }

  async function loadCourses() {
    setLoadingCourses(true);
    try {
      const data = await apiFetch<{ courses: CourseConfig[] }>("/courses");
      setCourses(data.courses || []);
      if (data.courses && data.courses.length > 0) {
        setCourseId((prev) =>
          data.courses.some((c) => c.id === prev) ? prev : data.courses[0].id
        );
      }
    } catch {
      setCourses([]);
    } finally {
      setLoadingCourses(false);
    }
  }

  useEffect(() => {
    if (!user) return;
    void loadCourses();
    void refreshHealth();
    const id = window.setInterval(() => void refreshHealth(), 15000);
    return () => window.clearInterval(id);
  }, [user?.id]);

  function navigate(next: RouteKey) {
    window.location.hash = `#/${next}`;
    setRoute(next);
  }

  function handleLogout() {
    clearSession();
    setUser(null);
    setCourses([]);
    setCourseId("");
  }

  if (!user) {
    return (
      <LoginPage
        onLoggedIn={(u) => {
          setUser(u);
          navigate("lesson");
        }}
      />
    );
  }

  const activeCourse = courses.find((c) => c.id === courseId) || null;
  const forceOffline = mode === "offline";

  return (
    <div className="app-shell">
      <header className="topbar">
        <span className="brand">KLH-AI Tutor</span>

        {courses.length > 0 && (
          <select
            aria-label="Select course"
            value={courseId}
            onChange={(e) => setCourseId(e.target.value)}
          >
            {courses.map((c) => (
              <option key={c.id} value={c.id}>
                SDP {c.sdp_no}: {c.title}
              </option>
            ))}
          </select>
        )}

        <span className="topbar-meta">
          {user.name} ({user.role})
        </span>

        <nav className="nav-links" aria-label="Main navigation">
          <button className={`nav-btn ${route === "lesson" ? "active" : ""}`} onClick={() => navigate("lesson")}>
            <BookOpen size={14} />
            Lesson
          </button>
          <button className={`nav-btn ${route === "qa" ? "active" : ""}`} onClick={() => navigate("qa")}>
            <MessageSquare size={14} />
            Q&amp;A
          </button>
          <button className={`nav-btn ${route === "practice" ? "active" : ""}`} onClick={() => navigate("practice")}>
            <ClipboardCheck size={14} />
            Practice
          </button>
          {(user.role === "faculty" || user.role === "admin") && (
            <button className={`nav-btn ${route === "faculty" ? "active" : ""}`} onClick={() => navigate("faculty")}>
              <GraduationCap size={14} />
              Faculty
            </button>
          )}
          {user.role === "admin" && (
            <button className={`nav-btn ${route === "admin" ? "active" : ""}`} onClick={() => navigate("admin")}>
              <Shield size={14} />
              Admin
            </button>
          )}

          <span className={`status-badge ${mode}`}>
            {mode === "online" ? <Wifi size={14} /> : <WifiOff size={14} />}
            {mode === "online" ? "Online" : "Offline"}
          </span>

          <button className="nav-btn" onClick={handleLogout}>
            <LogOut size={14} />
            Sign out
          </button>
        </nav>
      </header>

      <main className="page-wrap">
        {route === "admin" ? (
          <AdminPage onHealthChanged={() => void refreshHealth()} />
        ) : loadingCourses && !activeCourse ? (
          <div className="panel-light">Loading enrolled courses</div>
        ) : !activeCourse ? (
          <div className="panel-light">
            No enrolled courses found for your account. Ask an admin to enroll you or add a course pack under courses/.
          </div>
        ) : route === "lesson" ? (
          <LessonPage course={activeCourse} forceOffline={forceOffline} />
        ) : route === "qa" ? (
          <QaPage course={activeCourse} forceOffline={forceOffline} />
        ) : route === "practice" ? (
          <PracticePage course={activeCourse} forceOffline={forceOffline} />
        ) : (
          <FacultyPage course={activeCourse} />
        )}
      </main>
    </div>
  );
}
export default App;
