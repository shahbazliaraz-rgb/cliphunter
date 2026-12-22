import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** 3725.4 → "1:02:05", 65.25 → "1:05" (with ms: "1:05.25") */
export function formatTime(t: number, opts: { ms?: boolean; hours?: boolean } = {}) {
  if (!Number.isFinite(t)) t = 0;
  t = Math.round(t * 1000) / 1000;
  const sign = t < 0 ? "-" : "";
  t = Math.abs(t);
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const s = Math.floor(t % 60);
  const frac = opts.ms ? "." + String(Math.floor((t % 1) * 100)).padStart(2, "0") : "";
  const mm = h > 0 || opts.hours ? String(m).padStart(2, "0") : String(m);
  return `${sign}${h > 0 || opts.hours ? h + ":" : ""}${mm}:${String(s).padStart(2, "0")}${frac}`;
}

export function formatDuration(t: number) {
  if (!t) return "—";
  const h = Math.floor(t / 3600);
  const m = Math.round((t % 3600) / 60);
  if (h) return `${h}h ${m}m`;
  if (t < 60) return `${Math.round(t)}s`;
  return `${m}m`;
}

export function formatBytes(n: number) {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(u.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i > 1 ? 1 : 0)} ${u[i]}`;
}

export function timeAgo(iso: string) {
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 60) return "just now";
  if (d < 3600) return `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
  if (d < 86400 * 7) return `${Math.floor(d / 86400)}d ago`;
  return new Date(iso).toLocaleDateString();
}

export function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}

export function debounce<A extends unknown[]>(fn: (...a: A) => void, ms: number) {
  let t: ReturnType<typeof setTimeout> | undefined;
  return (...a: A) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...a), ms);
  };
}
