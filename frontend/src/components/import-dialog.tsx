"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { CloudUpload, Link2, Sparkles, FileVideo, MessageSquareText, X, Loader2, ShieldCheck, Pause } from "lucide-react";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Select } from "@/components/ui/select";
import { Progress } from "@/components/ui/progress";
import { api, API_URL, type Project } from "@/lib/api";
import { uploadFile, type UploadProgress } from "@/lib/upload";
import { cn, formatBytes, formatDuration } from "@/lib/utils";

const LANGS = [
  { value: "auto", label: "Auto-detect" },
  { value: "en", label: "English" },
  { value: "ru", label: "Русский" },
  { value: "az", label: "Azərbaycanca" },
];

export async function attachChat(projectId: string, file: File) {
  const fd = new FormData();
  fd.append("file", file);
  return api.post<{ messages: number }>(`/api/projects/${projectId}/chat`, fd);
}

/** Drag a video anywhere on the window → opens the import dialog with it. */
export function useWindowDrop(onFile: (f: File) => void, enabled = true) {
  React.useEffect(() => {
    if (!enabled) return;
    const over = (e: DragEvent) => {
      if (e.dataTransfer?.types.includes("Files")) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      const f = e.dataTransfer?.files?.[0];
      if (f && /video|audio/.test(f.type)) {
        e.preventDefault();
        onFile(f);
      }
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [onFile, enabled]);
}

export function ImportDialog({ children, defaultTab = "upload", listenDrop = false }: { children: React.ReactNode; defaultTab?: string; listenDrop?: boolean }) {
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [tab, setTab] = React.useState(defaultTab);
  const [file, setFile] = React.useState<File | null>(null);
  const [chat, setChat] = React.useState<File | null>(null);
  const [title, setTitle] = React.useState("");
  const [lang, setLang] = React.useState("auto");
  const [url, setUrl] = React.useState("");
  const [rights, setRights] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [progress, setProgress] = React.useState<UploadProgress | null>(null);
  const [drag, setDrag] = React.useState(false);
  const abort = React.useRef<AbortController | null>(null);
  const fileInput = React.useRef<HTMLInputElement>(null);
  const chatInput = React.useRef<HTMLInputElement>(null);

  const pick = React.useCallback((f: File) => {
    setFile(f);
    setTitle((t) => t || f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
    setTab("upload");
    setOpen(true);
  }, []);
  useWindowDrop(pick, listenDrop);

  const reset = () => {
    setFile(null); setChat(null); setTitle(""); setUrl(""); setRights(false); setProgress(null); setBusy(false);
  };

  const finish = async (p: Project) => {
    if (chat) {
      try {
        const r = await attachChat(p.id, chat);
        toast.success(`Chat log attached · ${r.messages.toLocaleString()} messages`);
      } catch (e) {
        toast.error(`Chat log: ${(e as Error).message}`);
      }
    }
    setOpen(false);
    reset();
    router.push(`/projects/${p.id}`);
  };

  const doUpload = async () => {
    if (!file) return;
    setBusy(true);
    abort.current = new AbortController();
    try {
      const res = await uploadFile(file, { title, language: lang === "auto" ? null : lang, onProgress: setProgress, signal: abort.current.signal });
      toast.success("Upload complete — analysis started");
      await finish(res.project!);
    } catch (e) {
      if ((e as Error).name !== "AbortError") toast.error(`Upload failed: ${(e as Error).message}. Start it again to resume.`);
      setBusy(false);
    }
  };

  const doUrl = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ project: Project }>("/api/projects/url", { url, title: title || null, language: lang === "auto" ? null : lang, rights_confirmed: rights });
      toast.success("Import queued — downloading in the background");
      await finish(r.project);
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(false);
    }
  };

  const doDemo = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ project: Project }>("/api/projects/demo", {});
      toast.success("Demo stream is being generated and analyzed");
      setOpen(false);
      reset();
      router.push(`/projects/${r.project.id}`);
    } catch (e) {
      toast.error(`Could not reach the API at ${API_URL}: ${(e as Error).message}`);
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o && busy && tab === "upload") {
          abort.current?.abort();
          toast.message("Upload paused — pick the same file again to resume");
        }
        setOpen(o);
        if (!o) reset();
      }}
    >
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent title="New project" description="Bring in a stream recording. Analysis starts automatically." className="max-w-xl">
        <Tabs value={tab} onValueChange={setTab} className="space-y-4">
          <TabsList className="w-full">
            <TabsTrigger value="upload"><CloudUpload /> Upload</TabsTrigger>
            <TabsTrigger value="url"><Link2 /> From URL</TabsTrigger>
            <TabsTrigger value="demo"><Sparkles /> Demo</TabsTrigger>
          </TabsList>

          <TabsContent value="upload" className="space-y-4">
            <input ref={fileInput} type="file" accept="video/*,audio/*,.mkv,.flv,.ts" hidden onChange={(e) => e.target.files?.[0] && pick(e.target.files[0])} />
            <AnimatePresence mode="wait">
              {!file ? (
                <motion.button
                  key="drop"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  type="button"
                  onClick={() => fileInput.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                  onDragLeave={() => setDrag(false)}
                  onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) pick(f); }}
                  className={cn(
                    "group flex w-full flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-all",
                    drag ? "border-primary bg-primary/10 scale-[1.01]" : "hover:border-primary/60 hover:bg-accent/40",
                  )}
                >
                  <div className="grid size-14 place-items-center rounded-2xl bg-primary/10 text-primary transition-transform group-hover:scale-110">
                    <CloudUpload className="size-7" />
                  </div>
                  <div>
                    <div className="font-medium">Drop a stream recording or click to browse</div>
                    <div className="mt-1 text-xs text-muted-foreground">MP4, MKV, MOV, FLV, TS, WEBM · 10+ hour files OK · uploads resume after a disconnect</div>
                  </div>
                </motion.button>
              ) : (
                <motion.div key="file" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="space-y-4">
                  <div className="flex items-center gap-3 rounded-xl border bg-muted/40 p-3">
                    <div className="grid size-10 place-items-center rounded-lg bg-primary/15 text-primary"><FileVideo className="size-5" /></div>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{file.name}</div>
                      <div className="text-xs text-muted-foreground">{formatBytes(file.size)}</div>
                    </div>
                    {!busy && <Button variant="ghost" size="icon-sm" onClick={() => setFile(null)}><X /></Button>}
                  </div>
                  {progress && (
                    <div className="space-y-1.5">
                      <Progress value={progress.sent / progress.total} />
                      <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
                        <span className="flex items-center gap-1">
                          {progress.state === "paused" ? <Pause className="size-3" /> : <Loader2 className="size-3 animate-spin" />}
                          {progress.state === "finalizing" ? "Finalizing…" : progress.message ?? `${formatBytes(progress.sent)} of ${formatBytes(progress.total)}`}
                        </span>
                        <span>{progress.speed ? `${formatBytes(progress.speed)}/s · ${formatDuration(progress.eta)} left` : ""}</span>
                      </div>
                    </div>
                  )}
                </motion.div>
              )}
            </AnimatePresence>
            <Fields title={title} setTitle={setTitle} lang={lang} setLang={setLang} />
            <input ref={chatInput} type="file" accept=".json,.jsonl,.csv,.txt,.log" hidden onChange={(e) => setChat(e.target.files?.[0] ?? null)} />
            <button type="button" onClick={() => chatInput.current?.click()} className="flex w-full items-center gap-2 rounded-lg border border-dashed px-3 py-2 text-left text-xs text-muted-foreground hover:bg-accent/40">
              <MessageSquareText className="size-4 text-primary" />
              {chat ? <span className="text-foreground">{chat.name}</span> : "Optional: attach a chat log (TwitchDownloader / chat-downloader JSON, yt-dlp live_chat, CSV, text)"}
              {chat && <X className="ml-auto size-3.5" onClick={(e) => { e.stopPropagation(); setChat(null); }} />}
            </button>
            <Button className="w-full" variant="glow" disabled={!file || busy} onClick={doUpload}>
              {busy ? <Loader2 className="animate-spin" /> : <CloudUpload />} {busy ? "Uploading…" : "Upload & analyze"}
            </Button>
          </TabsContent>

          <TabsContent value="url" className="space-y-4">
            <div className="space-y-1.5">
              <Label>Twitch VOD, YouTube or Kick URL</Label>
              <Input placeholder="https://www.twitch.tv/videos/…" value={url} onChange={(e) => setUrl(e.target.value)} autoFocus />
            </div>
            <Fields title={title} setTitle={setTitle} lang={lang} setLang={setLang} />
            <label className="flex cursor-pointer items-start gap-3 rounded-lg border bg-muted/30 p-3 text-sm">
              <Checkbox checked={rights} onCheckedChange={(v) => setRights(v === true)} className="mt-0.5" />
              <span>
                <span className="flex items-center gap-1.5 font-medium"><ShieldCheck className="size-4 text-success" /> I own this content or have permission to use it</span>
                <span className="text-xs text-muted-foreground">URL import is only for your own streams or content you are licensed to edit and repost.</span>
              </span>
            </label>
            <Button className="w-full" variant="glow" disabled={!url || !rights || busy} onClick={doUrl}>
              {busy ? <Loader2 className="animate-spin" /> : <Link2 />} Import & analyze
            </Button>
          </TabsContent>

          <TabsContent value="demo" className="space-y-4">
            <div className="rounded-xl border bg-gradient-to-br from-primary/10 via-transparent to-fuchsia-500/10 p-5">
              <div className="mb-2 flex items-center gap-2 font-medium"><Sparkles className="size-4 text-primary" /> 3-minute sample stream</div>
              <p className="text-sm text-muted-foreground">
                Generates a short synthetic stream with speech, laughter, a clutch moment with a music drop, a rage moment and a
                matching chat replay, then runs the full detection pipeline on it. Takes about a minute.
              </p>
            </div>
            <Button className="w-full" variant="glow" disabled={busy} onClick={doDemo}>
              {busy ? <Loader2 className="animate-spin" /> : <Sparkles />} Create demo project
            </Button>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}

function Fields({ title, setTitle, lang, setLang }: { title: string; setTitle: (s: string) => void; lang: string; setLang: (s: string) => void }) {
  return (
    <div className="grid grid-cols-[1fr_160px] gap-3">
      <div className="space-y-1.5">
        <Label>Title</Label>
        <Input placeholder="Friday night ranked grind" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label>Spoken language</Label>
        <Select value={lang} onValueChange={setLang} options={LANGS} />
      </div>
    </div>
  );
}
