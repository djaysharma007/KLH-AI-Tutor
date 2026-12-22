export type Role = "student" | "faculty" | "admin";

export interface UserInfo {
  id: string;
  email: string;
  name: string;
  role: Role;
  courses: string[];
}

export interface TaskSpec {
  name: string;
  description: string;
  extra_fields: string[];
  prompt_hint?: string;
}

export interface CourseConfig {
  id: string;
  title: string;
  sdp_no: number;
  cluster: string;
  audience: string;
  persona: string;
  notice: string | null;
  topics: string[];
  tasks: {
    text: TaskSpec;
    image: TaskSpec;
    audio: TaskSpec;
  };
  teach: {
    slides: number;
    voice: string;
    layouts: string[];
  };
  refuse_when: string[];
  source_files: string[];
  chunk_count?: number;
}

export interface SourceRef {
  file: string;
  page: number;
  chunk_id?: string | null;
  excerpt?: string | null;
  score?: number | null;
}

export interface ModelInfo {
  provider: string;
  name: string;
  mode: "online" | "offline";
}

export interface ResponseEnvelope<T = Record<string, unknown>> {
  course_id: string;
  task: string;
  modality: string;
  result: T;
  sources: SourceRef[];
  notice: string | null;
  model: ModelInfo;
  metrics: {
    latency_ms: number;
    tokens_in: number;
    tokens_out: number;
    audio_seconds: number;
    cost_usd: number;
  };
  error: string | null;
}

export interface BulletSource {
  file: string;
  page: number;
  chunk_id: string;
  excerpt: string;
}

export interface SlideBullet {
  id: string;
  text: string;
  narration: string;
  source: BulletSource | null;
  audio_url: string | null;
  duration_s: number;
}

export interface SlideItem {
  slide_no: number;
  layout: "title" | "objectives" | "bullets" | "two_column" | "worked_example" | "summary";
  title: string;
  subtitle: string | null;
  bullets: SlideBullet[];
  left_label: string | null;
  right_label: string | null;
  check_question: string | null;
  citation_footer: string;
  speaker_notes: string;
  notice: string | null;
}

export interface CheckQuestionItem {
  id: string;
  question: string;
  expected_points: string[];
  source: BulletSource | null;
}

export interface DeckJSON {
  lesson_id: string;
  course_id: string;
  course_title: string;
  topic: string;
  level: "beginner" | "intermediate" | "exam";
  length_min: 5 | 10;
  objectives: string[];
  slides: SlideItem[];
  check_questions: CheckQuestionItem[];
  notice: string | null;
  pptx_url: string | null;
  total_duration_s: number;
  status: "draft" | "published";
  model: ModelInfo;
}

export interface HealthReport {
  service: string;
  status: string;
  mode: "online" | "offline";
  kill_switch: boolean;
  cloud_api_reachable: boolean;
  cloud_detail: string;
  provider: string;
  online_model: string;
  offline_model: string;
  services: Record<string, { ok: boolean; latency_ms?: number; detail?: unknown }>;
}
