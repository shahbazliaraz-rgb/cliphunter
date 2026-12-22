/**
 * Chunked, resumable uploader for huge stream recordings.
 *  - files are sent in server-sized chunks (default 16 MB) with 3 in flight
 *  - each chunk retries with backoff; network loss pauses instead of failing
 *  - a resume key (name + size + mtime) lets a reload / new tab continue where it stopped
 */
import { API_URL, api, type Asset, type Project } from "./api";

export interface UploadProgress {
  sent: number;
  total: number;
  speed: number; // bytes/s
  eta: number; // s
  state: "init" | "uploading" | "paused" | "finalizing" | "done" | "error";
  message?: string;
}

interface InitResp { id: string; chunk_size: number; total_chunks: number; received: number[] }

export interface UploadOptions {
  kind?: "video" | "logo" | "music" | "intro" | "outro";
  title?: string;
  language?: string | null;
  concurrency?: number;
  onProgress?: (p: UploadProgress) => void;
  signal?: AbortSignal;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function uploadFile(file: File, opts: UploadOptions = {}): Promise<{ project?: Project; asset?: Asset; job_id?: string }> {
  const key = `${file.name}:${file.size}:${file.lastModified}`;
  const init = await api.post<InitResp>("/api/uploads", {
    filename: file.name, size: file.size, kind: opts.kind ?? "video", key, title: opts.title, language: opts.language || null,
  });
  const done = new Set(init.received);
  const queue = Array.from({ length: init.total_chunks }, (_, i) => i).filter((i) => !done.has(i));
  let sent = done.size * init.chunk_size;
  const total = file.size;
  const t0 = performance.now();
  const sent0 = sent;
  const report = (state: UploadProgress["state"], message?: string) => {
    const el = (performance.now() - t0) / 1000;
    const speed = el > 0.3 ? (sent - sent0) / el : 0;
    opts.onProgress?.({ sent: Math.min(sent, total), total, speed, eta: speed > 0 ? (total - sent) / speed : 0, state, message });
  };
  report("uploading");

  const putChunk = async (i: number) => {
    const blob = file.slice(i * init.chunk_size, Math.min(file.size, (i + 1) * init.chunk_size));
    for (let attempt = 0; ; attempt++) {
      if (opts.signal?.aborted) throw new DOMException("aborted", "AbortError");
      try {
        const res = await fetch(`${API_URL}/api/uploads/${init.id}/chunks/${i}`, { method: "PUT", body: blob, signal: opts.signal });
        if (res.ok) {
          sent += blob.size;
          report("uploading");
          return;
        }
        if (res.status === 404) throw new Error("upload expired on the server");
        if (res.status < 500 && res.status !== 408 && res.status !== 429) throw new Error(`chunk ${i} rejected (${res.status})`);
      } catch (e) {
        if ((e as Error).name === "AbortError" || (e as Error).message.includes("rejected") || (e as Error).message.includes("expired")) throw e;
      }
      if (!navigator.onLine) {
        report("paused", "offline — will resume automatically");
        while (!navigator.onLine) await sleep(1000);
        report("uploading");
      }
      await sleep(Math.min(15000, 500 * 2 ** attempt));
    }
  };

  const workers = Array.from({ length: Math.min(opts.concurrency ?? 3, queue.length || 1) }, async () => {
    while (queue.length) {
      const i = queue.shift()!;
      await putChunk(i);
    }
  });
  await Promise.all(workers);
  report("finalizing");
  const res = await api.post<{ project?: Project; asset?: Asset; job_id?: string }>(`/api/uploads/${init.id}/complete`);
  report("done");
  return res;
}
