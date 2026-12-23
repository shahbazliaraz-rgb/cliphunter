"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import {
  ArrowLeft, Captions, Check, ChevronLeft, ChevronRight, Copy, Download, Image as ImageIcon, Loader2, Palette, RefreshCw, RotateCcw, Sparkles, Wand2,
  Hash, Type, AlertTriangle, Clapperboard,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { CategoryBadge, EmptyState } from "@/components/common";
import { PresetEditor, deepMerge } from "@/components/preset-editor";
import { StudioPreview, type CapWord, type Framing } from "./preview";
import { api, type Asset, type Clip, type ExportItem, type Preset, type Project, type SystemInfo } from "@/lib/api";
import { useLiveEvents } from "@/lib/events";
import { cn, formatBytes, formatTime } from "@/lib/utils";

const PRESET_KEY = "ch-last-preset";

export function loadLastPreset(def: Preset): Preset {
  try {
    const raw = localStorage.getItem(PRESET_KEY);
    return raw ? deepMerge(def, JSON.parse(raw)) : def;
  } catch {
    return def;
  }
}

function CopyButton({ text }: { text: string }) {
  const [ok, setOk] = React.useState(false);
  return (
    <Button size="icon-xs" variant="ghost" onClick={() => { navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1200); }}>
      {ok ? <Check className="text-success" /> : <Copy />}
    </Button>
  );
}

/* ---------------------------------------------------------------- caption word editor */

function CaptionEditor({ clip, words, onChange }: { clip: Clip; words: CapWord[]; onChange: (overrides: Record<string, string>) => void }) {
  const [editing, setEditing] = React.useState<number | null>(null);
  const [draft, setDraft] = React.useState("");
  const ov = clip.caption_overrides ?? {};
  if (!words.length) return <EmptyState icon={Captions} title="No words in this clip" description="Captions need a transcript. Transcribe the stream or pick a range with speech." className="m-1" />;
  const commit = (i: number) => {
    const w = words.find((x) => x.i === i)!;
    const next = { ...ov };
    if (draft === w.text) delete next[String(i)];
    else next[String(i)] = draft.trim();
    onChange(next);
    setEditing(null);
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">Click a word to fix it. Clear it to hide the word. Timing stays word-accurate.</p>
        {Object.keys(ov).length > 0 && <Button size="xs" variant="ghost" onClick={() => onChange({})}><RotateCcw /> Reset {Object.keys(ov).length}</Button>}
      </div>
      <div className="flex flex-wrap gap-1 rounded-lg border bg-muted/20 p-2 leading-relaxed">
        {words.map((w) => {
          const o = ov[String(w.i)];
          const removed = o === "";
          if (editing === w.i)
            return (
              <input
                key={w.i}
                autoFocus
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onBlur={() => commit(w.i)}
                onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") commit(w.i); if (e.key === "Escape") setEditing(null); }}
                className="rounded border border-primary bg-background px-1 text-sm outline-none"
                style={{ width: Math.max(3, draft.length + 1) + "ch" }}
              />
            );
          return (
            <button
              key={w.i}
              title={`${formatTime(w.start, { ms: true })}`}
              onClick={() => { setEditing(w.i); setDraft(o ?? w.text); }}
              className={cn(
                "rounded px-1 text-sm transition-colors hover:bg-primary/15",
                o !== undefined && !removed && "bg-primary/15 text-primary",
                removed && "text-muted-foreground line-through opacity-50",
              )}
            >
              {removed ? w.text : o ?? w.text}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- AI copy */

function AiCopy({ clip, busy, onGenerate, onEdit }: { clip: Clip; busy: boolean; onGenerate: (lang: string) => void; onEdit: (c: Clip["ai_content"]) => void }) {
  const c = clip.ai_content ?? {};
  const [lang, setLang] = React.useState(c.language ?? "en");
  const has = !!c.titles?.length;
  return (
    <div className="space-y-4">
      <div className="flex items-end gap-2">
        <div className="flex-1 space-y-1.5">
          <Label>Language</Label>
          <Select value={lang} onValueChange={setLang} options={[{ value: "en", label: "English" }, { value: "ru", label: "Русский" }, { value: "az", label: "Azərbaycanca" }]} />
        </div>
        <Button variant="glow" disabled={busy} onClick={() => onGenerate(lang)}>
          {busy ? <Loader2 className="animate-spin" /> : has ? <RefreshCw /> : <Sparkles />} {has ? "Regenerate" : "Generate"}
        </Button>
      </div>
      {busy && !has && <div className="space-y-2"><Skeleton className="h-9" /><Skeleton className="h-9" /><Skeleton className="h-9" /><Skeleton className="h-20" /></div>}
      {has && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-4">
          {c.source === "template" && (
            <div className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 p-2.5 text-xs">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />
              Template copy — add ANTHROPIC_API_KEY to .env for Claude-written titles that reference what was actually said.
            </div>
          )}
          <div className="space-y-1.5">
            <Label className="flex items-center gap-1"><Type className="size-3" /> Titles</Label>
            {c.titles!.map((t, i) => (
              <div key={i} className="flex items-center gap-1 rounded-lg border bg-card pl-3">
                <input value={t} onChange={(e) => onEdit({ ...c, titles: c.titles!.map((x, j) => (j === i ? e.target.value : x)) })} onKeyDown={(e) => e.stopPropagation()}
                  className="min-w-0 flex-1 bg-transparent py-2 text-sm outline-none" />
                <span className={cn("text-[10px] tabular-nums", t.length > 70 ? "text-warning" : "text-muted-foreground")}>{t.length}</span>
                <CopyButton text={t} />
              </div>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label className="flex items-center justify-between">Hook (first second on screen) <CopyButton text={c.hook ?? ""} /></Label>
            <Input value={c.hook ?? ""} onChange={(e) => onEdit({ ...c, hook: e.target.value })} onKeyDown={(e) => e.stopPropagation()} className="font-semibold" />
          </div>
          <div className="space-y-1.5">
            <Label className="flex items-center justify-between">Description <CopyButton text={c.description ?? ""} /></Label>
            <Textarea rows={3} value={c.description ?? ""} onChange={(e) => onEdit({ ...c, description: e.target.value })} onKeyDown={(e) => e.stopPropagation()} />
          </div>
          <div className="space-y-1.5">
            <Label className="flex items-center justify-between"><span className="flex items-center gap-1"><Hash className="size-3" /> Hashtags</span><CopyButton text={(c.hashtags ?? []).map((h) => `#${h}`).join(" ")} /></Label>
            <div className="flex flex-wrap gap-1">
              {(c.hashtags ?? []).map((h) => (
                <button key={h} onClick={() => onEdit({ ...c, hashtags: c.hashtags!.filter((x) => x !== h) })} className="rounded-full bg-primary/10 px-2 py-0.5 text-xs text-primary hover:bg-destructive/15 hover:text-destructive">#{h}</button>
              ))}
            </div>
          </div>
        </motion.div>
      )}
      {!has && !busy && <EmptyState icon={Wand2} title="Titles, hook, description & hashtags" description="Written from what was said in the clip, in English, Russian or Azerbaijani." className="py-8" />}
    </div>
  );
}

/* ---------------------------------------------------------------- thumbnails */

function Thumbnails({ clip, busy, onGenerate }: { clip: Clip; busy: boolean; onGenerate: (text: string) => void }) {
  const [text, setText] = React.useState(clip.ai_content?.hook || clip.ai_content?.titles?.[0] || clip.name.split(" — ").pop() || "");
  const [v, setV] = React.useState<"h" | "v">("h");
  return (
    <div className="space-y-4">
      <div className="flex items-end gap-2">
        <div className="flex-1 space-y-1.5">
          <Label>Overlay text</Label>
          <Input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Leave empty for a clean frame" />
        </div>
        <Button variant="glow" disabled={busy} onClick={() => onGenerate(text)}>{busy ? <Loader2 className="animate-spin" /> : <ImageIcon />} Generate</Button>
      </div>
      <p className="text-xs text-muted-foreground">Frames are ranked by face size, expression (open mouth, smile, wide eyes), sharpness and colour.</p>
      {clip.thumbnails?.length > 0 && (
        <>
          <div className="flex gap-1">
            <Button size="xs" variant={v === "h" ? "secondary" : "ghost"} onClick={() => setV("h")}>16:9</Button>
            <Button size="xs" variant={v === "v" ? "secondary" : "ghost"} onClick={() => setV("v")}>9:16</Button>
          </div>
          <div className={cn("grid gap-2", v === "h" ? "grid-cols-1" : "grid-cols-3")}>
            {clip.thumbnails.map((th, i) => {
              const url = v === "h" ? th.horizontal_url : th.vertical_url;
              return (
                <motion.a key={url} href={url} download target="_blank" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
                  className="group relative overflow-hidden rounded-lg border">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={url} alt="" className="w-full transition-transform group-hover:scale-[1.02]" />
                  <div className="absolute bottom-1.5 right-1.5 flex gap-1">
                    <Badge variant="secondary" className="bg-black/60 text-white">score {Math.round(th.score * 100)}</Badge>
                    <Badge variant="secondary" className="bg-black/60 text-white"><Download /> </Badge>
                  </div>
                </motion.a>
              );
            })}
          </div>
        </>
      )}
      {busy && !clip.thumbnails?.length && <div className="grid gap-2"><Skeleton className="aspect-video" /><Skeleton className="aspect-video" /></div>}
    </div>
  );
}

/* ---------------------------------------------------------------- export list */

function ClipExports({ exports }: { exports: ExportItem[] }) {
  if (!exports.length) return null;
  return (
    <div className="space-y-2">
      <div className="text-xs font-medium text-muted-foreground">Exports of this clip</div>
      <AnimatePresence initial={false}>
        {exports.map((e) => (
          <motion.div key={e.id} layout initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex items-center gap-3 rounded-lg border bg-card p-2">
            <div className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-md bg-muted">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {e.thumb_url ? <img src={e.thumb_url} alt="" className="size-full object-cover" /> : e.status === "failed" ? <AlertTriangle className="size-4 text-destructive" /> : <Loader2 className="size-4 animate-spin text-primary" />}
            </div>
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center gap-2 text-xs">
                <span className="font-medium">{e.preset.aspect} · {e.preset.layout.replace("_", " ")}</span>
                <span className="text-muted-foreground">{e.status === "done" ? `${formatBytes(e.size_bytes)} · ${e.encoder}` : e.status === "failed" ? "failed" : e.stage ?? "queued"}</span>
              </div>
              {e.status !== "done" && e.status !== "failed" && <Progress value={e.progress} />}
              {e.status === "failed" && <div className="truncate text-[11px] text-destructive">{e.error}</div>}
            </div>
            {e.status === "done" && e.url && <Button asChild size="xs"><a href={e.url} download={e.filename ?? undefined}><Download /> MP4</a></Button>}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

/* ---------------------------------------------------------------- studio */

export function Studio({ projectId, clipId }: { projectId: string; clipId: string | null }) {
  const router = useRouter();
  const [project, setProject] = React.useState<Project | null>(null);
  const [sys, setSys] = React.useState<SystemInfo | null>(null);
  const [assets, setAssets] = React.useState<Asset[]>([]);
  const [preset, setPreset] = React.useState<Preset | null>(null);
  const [words, setWords] = React.useState<CapWord[]>([]);
  const [framing, setFraming] = React.useState<Framing | null>(null);
  const [exports, setExports] = React.useState<ExportItem[]>([]);
  const [busy, setBusy] = React.useState<{ content?: boolean; thumbs?: boolean; export?: boolean }>({});
  const [tab, setTab] = React.useState("style");
  const stage = React.useRef<HTMLDivElement>(null);
  const [previewH, setPreviewH] = React.useState(560);
  React.useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPreviewH(
      // Stacked layout: the stage grows with the preview, so size it from the window instead.
      window.innerWidth < 1024 ? Math.max(280, Math.min(560, window.innerHeight * 0.55)) : Math.max(320, Math.min(720, el.clientHeight - 190)),
    ));
    ro.observe(el);
    return () => ro.disconnect();
  }, [project?.id, sys?.encoder, clipId]);

  React.useEffect(() => {
    api.project(projectId).then(setProject).catch(() => toast.error("Project not found"));
    api.system().then(setSys);
    api.assets().then(setAssets).catch(() => {});
  }, [projectId]);

  const clips = React.useMemo(() => [...(project?.clips ?? [])].sort((a, b) => a.start - b.start), [project]);
  const clip = clips.find((c) => c.id === clipId) ?? clips[0] ?? null;
  const idx = clip ? clips.indexOf(clip) : -1;

  React.useEffect(() => {
    if (!sys || !clip) return;
    setPreset(deepMerge(loadLastPreset(sys.default_preset), (clip.studio ?? {}) as Partial<Preset>));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sys, clip?.id]);

  const loadWords = React.useCallback(() => {
    if (!clip) return;
    api.get<{ words: CapWord[] }>(`/api/clips/${clip.id}/words`).then((r) => setWords(r.words)).catch(() => setWords([]));
  }, [clip]);
  React.useEffect(() => { loadWords(); }, [clip?.id, clip?.start, clip?.end]); // eslint-disable-line react-hooks/exhaustive-deps

  React.useEffect(() => {
    if (!clip || !preset) return;
    setFraming(null);
    api.get<Framing>(`/api/clips/${clip.id}/framing?aspect=${encodeURIComponent(preset.aspect)}`).then(setFraming).catch(() => {});
  }, [clip?.id, clip?.start, clip?.end, preset?.aspect]); // eslint-disable-line react-hooks/exhaustive-deps

  const loadExports = React.useCallback(() => {
    api.exports(`?project_id=${projectId}`).then((xs) => setExports(xs.filter((x) => x.clip_id === clip?.id))).catch(() => {});
  }, [projectId, clip?.id]);
  React.useEffect(loadExports, [loadExports]);

  useLiveEvents((e) => {
    if (e.event === "export.progress" && e.clip_id === clip?.id) {
      setExports((xs) => {
        const found = xs.some((x) => x.id === e.export_id);
        if (!found || e.status === "done") loadExports();
        return xs.map((x) => (x.id === e.export_id ? { ...x, status: e.status, progress: e.progress ?? x.progress, stage: e.stage ?? x.stage, error: e.error ?? x.error } : x));
      });
      if (e.status === "done") toast.success("Export ready", { description: clip?.name });
      if (e.status === "failed") toast.error("Export failed", { description: e.error });
    }
    if ((e.event === "clip.content" || e.event === "clip.thumbnails") && e.clip_id === clip?.id) {
      setProject((p) => p && { ...p, clips: p.clips!.map((c) => (c.id === e.clip_id ? { ...c, ...(e.event === "clip.content" ? { ai_content: e.content } : { thumbnails: e.thumbnails }) } : c)) });
      setBusy((b) => ({ ...b, [e.event === "clip.content" ? "content" : "thumbs"]: false }));
    }
    if (e.event === "job.failed" && (e.kind === "content" || e.kind === "thumbnails")) {
      setBusy((b) => ({ ...b, content: false, thumbs: false }));
      toast.error(`${e.kind} failed: ${e.error}`);
    }
  });

  const patchClip = async (patch: Partial<Clip>) => {
    if (!clip) return;
    setProject((p) => p && { ...p, clips: p.clips!.map((c) => (c.id === clip.id ? { ...c, ...patch } : c)) });
    try { await api.patch(`/api/clips/${clip.id}`, patch); } catch (e) { toast.error((e as Error).message); }
  };
  const saveCopy = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const doExport = async () => {
    if (!clip || !preset) return;
    setBusy((b) => ({ ...b, export: true }));
    try {
      localStorage.setItem(PRESET_KEY, JSON.stringify(preset));
      const ex = await api.post<ExportItem>("/api/exports", { clip_id: clip.id, preset });
      setExports((xs) => [ex, ...xs]);
      toast.success("Export queued", { description: `${preset.aspect} · ${preset.quality === "high" ? "1080p" : "720p"}` });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy((b) => ({ ...b, export: false })); }
  };

  if (!project || !sys || (clip && !preset))
    return (
      <div className="flex h-full gap-4 p-4">
        <Skeleton className="flex-1" />
        <Skeleton className="w-[420px]" />
      </div>
    );

  if (!clip)
    return (
      <div className="p-8">
        <EmptyState icon={Clapperboard} title="No clips in this project yet" description="Create clips in the editor from AI picks or your own in/out marks, then style and export them here.">
          <Button asChild variant="glow"><Link href={`/projects/${projectId}`}>Open editor</Link></Button>
        </EmptyState>
      </div>
    );

  const style = sys.caption_styles.find((s) => s.id === preset!.captions.style);
  const watermark = assets.find((a) => a.id === preset!.watermark.asset_id)?.url ?? null;
  const go = (c: Clip) => router.replace(`/projects/${projectId}/studio?clip=${c.id}`);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-14 shrink-0 items-center gap-2 border-b bg-panel/60 px-3 backdrop-blur">
        <Button asChild variant="ghost" size="icon-sm"><Link href={`/projects/${projectId}`}><ArrowLeft /></Link></Button>
        <div className="min-w-0 max-md:hidden">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <span className="truncate">{clip.name}</span>
            {clip.category && <CategoryBadge category={clip.category} />}
          </div>
          <div className="text-[11px] text-muted-foreground">{project.title} · {formatTime(clip.start)} – {formatTime(clip.end)} · {(clip.end - clip.start).toFixed(1)}s</div>
        </div>
        <div className="ml-auto flex min-w-0 items-center gap-1 pr-40 max-md:flex-1 max-md:pr-0">
          <Button size="icon-sm" variant="ghost" disabled={idx <= 0} onClick={() => go(clips[idx - 1])}><ChevronLeft /></Button>
          <Select className="h-8 w-56 max-md:w-auto max-md:min-w-0 max-md:flex-1" value={clip.id} onValueChange={(v) => go(clips.find((c) => c.id === v)!)}
            options={clips.map((c, i) => ({ value: c.id, label: `${i + 1}. ${c.name}` }))} />
          <Button size="icon-sm" variant="ghost" disabled={idx >= clips.length - 1} onClick={() => go(clips[idx + 1])}><ChevronRight /></Button>
        </div>
      </div>
      <div className="flex min-h-0 flex-1 max-lg:flex-col max-lg:overflow-y-auto">
        <div ref={stage} className="flex min-w-0 flex-1 flex-col items-center gap-4 overflow-y-auto max-lg:flex-none max-lg:overflow-visible bg-[radial-gradient(ellipse_at_center,color-mix(in_oklch,var(--primary)_10%,transparent),transparent_70%)] p-6 max-md:p-4">
          <div className="my-auto flex w-full flex-col items-center gap-4">
          <StudioPreview
            height={previewH}
            src={project.video_url!}
            start={clip.start}
            end={clip.end}
            preset={preset!}
            style={style}
            words={words.map((w) => ({ ...w, override: clip.caption_overrides?.[String(w.i)] ?? null }))}
            framing={framing}
            watermarkUrl={watermark}
          />
          <div className="w-full max-w-md space-y-3">
            <Button className="w-full" size="lg" variant="glow" disabled={busy.export} onClick={doExport}>
              {busy.export ? <Loader2 className="animate-spin" /> : <Download />} Export {preset!.aspect} · {preset!.quality === "high" ? "1080p" : "720p draft"}
            </Button>
            <div className="text-center text-[11px] text-muted-foreground">
              Rendered on the server with {sys.encoder.replace("h264_", "").toUpperCase()} · captions burned in · {preset!.loudness.enabled ? `${preset!.loudness.target} LUFS` : "original loudness"}
            </div>
            <ClipExports exports={exports} />
          </div>
          </div>
        </div>
        <div className="flex w-full shrink-0 flex-col border-l bg-card max-lg:border-l-0 max-lg:border-t lg:w-[420px]">
          <Tabs value={tab} onValueChange={setTab} className="flex min-h-0 flex-1 flex-col">
            <div className="border-b p-2">
              <TabsList className="w-full">
                <TabsTrigger value="style"><Palette /> Style</TabsTrigger>
                <TabsTrigger value="captions"><Captions /> Captions</TabsTrigger>
                <TabsTrigger value="copy"><Sparkles /> AI copy</TabsTrigger>
                <TabsTrigger value="thumbs"><ImageIcon /> Thumbs</TabsTrigger>
              </TabsList>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              <TabsContent value="style">
                <PresetEditor preset={preset!} onChange={setPreset} styles={sys.caption_styles} assets={assets} />
              </TabsContent>
              <TabsContent value="captions">
                <CaptionEditor clip={clip} words={words} onChange={(caption_overrides) => patchClip({ caption_overrides })} />
              </TabsContent>
              <TabsContent value="copy">
                <AiCopy
                  clip={clip}
                  busy={!!busy.content}
                  onGenerate={async (language) => {
                    setBusy((b) => ({ ...b, content: true }));
                    try { await api.post(`/api/clips/${clip.id}/content`, { language }); } catch (e) { toast.error((e as Error).message); setBusy((b) => ({ ...b, content: false })); }
                  }}
                  onEdit={(ai_content) => {
                    setProject((p) => p && { ...p, clips: p.clips!.map((c) => (c.id === clip.id ? { ...c, ai_content } : c)) });
                    clearTimeout(saveCopy.current);
                    saveCopy.current = setTimeout(() => api.patch(`/api/clips/${clip.id}`, { ai_content }).catch(() => {}), 600);
                  }}
                />
              </TabsContent>
              <TabsContent value="thumbs">
                <Thumbnails
                  clip={clip}
                  busy={!!busy.thumbs}
                  onGenerate={async (text) => {
                    setBusy((b) => ({ ...b, thumbs: true }));
                    try { await api.post(`/api/clips/${clip.id}/thumbnails`, { text, count: 3 }); } catch (e) { toast.error((e as Error).message); setBusy((b) => ({ ...b, thumbs: false })); }
                  }}
                />
              </TabsContent>
            </div>
          </Tabs>
        </div>
      </div>
    </div>
  );
}
