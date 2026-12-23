export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export type Category = "Funny" | "Hype" | "Rage" | "Wholesome" | "Clutch" | "Fail" | "Story";

export interface Highlight {
  id: string; project_id: string; rank: number; start: number; end: number; peak: number; score: number;
  category: Category; reason: string | null; quote: string | null; signals: Record<string, number>;
  status: "suggested" | "accepted" | "rejected"; favorite: boolean; tags: string[];
}

export interface AIContent {
  titles?: string[]; description?: string; hashtags?: string[]; hook?: string; source?: "claude" | "template"; language?: string;
}

export interface Thumb { t: number; score: number; face: number; expression: number; horizontal_url: string; vertical_url: string }

export interface Clip {
  id: string; project_id: string; highlight_id: string | null; name: string; start: number; end: number; position: number;
  category: Category | null; score: number | null; reason: string | null; favorite: boolean; tags: string[];
  caption_overrides: Record<string, string>; ai_content: AIContent; thumbnails: Thumb[]; studio: Partial<Preset>;
  created_at: string; updated_at: string;
}

export interface Job {
  id: string; kind: string; project_id: string | null; clip_id: string | null; status: string; stage: string | null;
  progress: number; attempts: number; error: string | null; payload: Record<string, unknown>; result: Record<string, unknown>;
  created_at: string; started_at: string | null; finished_at: string | null;
}

export interface Project {
  id: string; title: string; source_type: "upload" | "url" | "demo"; source_url: string | null;
  status: "importing" | "processing" | "ready" | "failed"; stage: string | null; progress: number; message: string | null; error: string | null;
  duration: number; width: number; height: number; fps: number; size_bytes: number; video_codec: string | null; language: string | null;
  has_chat: boolean; chat_messages: number; favorite: boolean; tags: string[]; weights: Record<string, unknown>;
  detection: Record<string, any>; processing_seconds: number; created_at: string; updated_at: string;
  thumbnail_url: string | null; video_url: string | null; highlight_count: number; clip_count: number; top_score: number;
  sprite?: { url: string; interval: number; cols: number; rows: number; tile_w: number; count: number };
  highlights?: Highlight[]; clips?: Clip[]; jobs?: Job[];
}

export interface Timeline {
  duration: number; hype: number[]; signals: Record<string, number[]>; chat_rate?: number[]; laughter?: number[];
  scene_cuts?: number[]; waveform?: number[]; waveform_rate?: number;
}

export interface Word { start: number; end: number; word: string; prob?: number }
export interface Segment { start: number; end: number; text: string; words: Word[] }

export interface ExportItem {
  id: string; project_id: string; clip_id: string; batch_id: string | null; job_id: string | null; preset: Preset;
  status: "queued" | "running" | "done" | "failed"; progress: number; stage: string | null; error: string | null;
  url: string | null; thumb_url: string | null; size_bytes: number; encoder: string | null; duration: number;
  created_at: string; updated_at: string; filename: string | null; clip_name: string | null; project_title: string | null;
}

export interface Batch { id: string; project_id: string; name: string; status: string; zip_url: string | null; created_at: string }

export interface Asset { id: string; kind: "logo" | "music" | "intro" | "outro"; name: string; url: string; meta: Record<string, unknown>; created_at: string }

export interface Preset {
  aspect: "9:16" | "16:9" | "1:1";
  layout: "auto_reframe" | "facecam_top" | "split" | "blur_fill" | "fit" | "center_crop";
  quality: "draft" | "high";
  fps: number;
  facecam: { mode: "auto" | "manual"; region: [number, number, number, number] | null };
  captions: { enabled: boolean; style: string; position: "bottom" | "middle" | "top"; accent: string; font: string };
  watermark: { asset_id: string | null; position: string; opacity: number; scale: number };
  intro_asset_id: string | null;
  outro_asset_id: string | null;
  music: { asset_id: string | null; volume: number; duck: boolean };
  loudness: { enabled: boolean; target: number };
}

export interface CaptionStyle {
  id: string; label: string; words: number; upper: boolean; size: number; outline: number; shadow: number;
  primary: string; outline_c: string; accent: string | null; pop?: boolean; karaoke?: boolean; box: boolean; blur: number;
}

export interface SystemInfo {
  claude: { enabled: boolean; model: string; effort: string };
  whisper: { model: string; device: string; cuda_devices: number };
  encoder: string;
  detectors: { name: string; label: string; description: string; default_weight: number; version: string }[];
  default_weights: Record<string, number>;
  caption_styles: CaptionStyle[];
  layouts: string[];
  default_preset: Preset;
  languages: { code: string; name: string }[];
  disk: { free_gb: number; total_gb: number };
  upload_chunk_size: number;
  import_cookies: boolean;
}

export interface Stats {
  streams_processed: number; streams_total: number; hours_processed: number; clips_found: number; clips_created: number;
  clips_exported: number; hours_saved: number; categories: Record<string, number>; active_jobs: number;
  density: { id: string; title: string; hours: number; highlights: number; strong: number; per_hour: number; created_at: string }[];
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown, init?: RequestInit): Promise<T> {
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  const res = await fetch(`${API_URL}${path}`, {
    method,
    headers: body && !isForm ? { "content-type": "application/json" } : undefined,
    body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    cache: "no-store",
    ...init,
  });
  if (!res.ok) {
    let detail: unknown = undefined;
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      detail = j.detail;
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d: { msg?: string }) => d.msg).join("; ");
    } catch {}
    throw new ApiError(res.status, msg, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  get: <T,>(p: string) => request<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  patch: <T,>(p: string, b: unknown) => request<T>("PATCH", p, b),
  put: <T,>(p: string, b: unknown) => request<T>("PUT", p, b),
  del: <T,>(p: string) => request<T>("DELETE", p),

  projects: (q = "") => request<Project[]>("GET", `/api/projects${q}`),
  project: (id: string) => request<Project>("GET", `/api/projects/${id}`),
  timeline: (id: string) => request<Timeline>("GET", `/api/projects/${id}/timeline`),
  transcript: (id: string) => request<{ language: string | null; segments: Segment[]; meta: Record<string, unknown>; error?: string }>("GET", `/api/projects/${id}/transcript`),
  system: () => request<SystemInfo>("GET", "/api/system"),
  stats: () => request<Stats>("GET", "/api/stats"),
  exports: (q = "") => request<ExportItem[]>("GET", `/api/exports${q}`),
  batches: (q = "") => request<Batch[]>("GET", `/api/batches${q}`),
  assets: () => request<Asset[]>("GET", "/api/assets"),
};

export function wsUrl() {
  return API_URL.replace(/^http/, "ws") + "/ws";
}
