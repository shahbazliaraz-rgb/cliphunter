"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { motion } from "framer-motion";
import { toast } from "sonner";
import {
  ArrowLeft, Clapperboard, Download, Keyboard, Loader2, MessageSquarePlus, MoreHorizontal, RefreshCw, Star, Trash2, Wand2, CheckCircle2,
  Circle, AlertTriangle, ListVideo, Captions, SlidersHorizontal, Sparkles, Languages,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger, DropdownMenuLabel } from "@/components/ui/dropdown";
import { Tip } from "@/components/ui/tooltip";
import { StatusBadge, stageLabel } from "@/components/common";
import { attachChat } from "@/components/import-dialog";
import { BatchExportDialog } from "@/components/batch-export";
import { Player, type PlayerHandle } from "./player";
import { Timeline, type TimelineHandle } from "./timeline";
import { ClipsPanel, HighlightsPanel, TranscriptPanel, TuningPanel } from "./panels";
import { api, type Clip, type Highlight, type Project, type Segment, type Timeline as TL } from "@/lib/api";
import { PROJECT_RELOAD_EVENTS, projectPatch, useLiveEvents } from "@/lib/events";
import { cn, formatDuration, formatTime } from "@/lib/utils";

const SHORTCUTS: [string, string][] = [
  ["Space / K", "Play · pause"], ["J / L", "Shuttle back / forward (press again to speed up)"], ["← / →", "Step one frame"],
  ["⇧ ← / ⇧ →", "Jump 5 seconds"], ["I / O", "Mark in / out"], ["C or Enter", "Create clip from marks (or selected AI pick)"],
  ["X", "Clear marks"], ["S", "Split selected clip at playhead"], ["M", "Merge selected clips"], ["D", "Duplicate clip"],
  ["Del / ⌫", "Delete clip"], ["[ / ]", "Previous / next AI pick"], ["P", "Preview selected clip"], ["+ / − / \\", "Zoom in / out / fit"],
  ["⇧ click", "Multi-select clips"], ["Alt drag", "Pan timeline"], ["Ctrl/⌘ wheel", "Zoom timeline"], ["?", "This help"],
];

const STAGES = ["import", "prepare", "transcribe", "signals", "score"];

function ProcessingView({ project, onRetry }: { project: Project; onRetry: () => void }) {
  const idx = STAGES.indexOf(project.stage ?? "import");
  const failed = project.status === "failed";
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center gap-6 px-6 py-16 text-center">
      <div className="relative">
        <div className={cn("absolute inset-0 rounded-3xl blur-2xl", failed ? "bg-destructive/30" : "animate-pulse bg-primary/40")} />
        <div className="relative grid size-20 place-items-center rounded-3xl border bg-card">
          {failed ? <AlertTriangle className="size-9 text-destructive" /> : <Wand2 className="size-9 text-primary" />}
        </div>
      </div>
      <div className="space-y-1">
        <h2 className="text-xl font-semibold">{failed ? "Processing failed" : "Hunting for highlights…"}</h2>
        <p className="text-sm text-muted-foreground">
          {failed ? project.error : project.message || "Your stream is being analyzed. You can leave this page — progress is saved and resumes after a restart."}
        </p>
      </div>
      {!failed && (
        <div className="w-full space-y-2">
          <Progress value={project.progress} className="h-2" />
          <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
            <span>{stageLabel(project.stage)}</span>
            <span>{Math.round(project.progress * 100)}%</span>
          </div>
        </div>
      )}
      <div className="grid w-full gap-2 text-left">
        {STAGES.map((s, i) => {
          const done = i < idx || project.status === "ready";
          const active = i === idx && !failed;
          return (
            <motion.div key={s} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.05 }}
              className={cn("flex items-center gap-3 rounded-lg border px-3 py-2 text-sm", active && "border-primary/50 bg-primary/5")}>
              {done ? <CheckCircle2 className="size-4 text-success" /> : active ? <Loader2 className="size-4 animate-spin text-primary" /> : failed && i === idx ? <AlertTriangle className="size-4 text-destructive" /> : <Circle className="size-4 text-muted-foreground/40" />}
              <span className={cn(!done && !active && "text-muted-foreground")}>{stageLabel(s)}</span>
              <span className="ml-auto text-xs text-muted-foreground">
                {{ import: "download / receive", prepare: "probe, audio, thumbnails, proxy", transcribe: "Whisper, word timestamps", signals: "audio · chat · transcript · visual", score: "fuse, rank, smart boundaries" }[s]}
              </span>
            </motion.div>
          );
        })}
      </div>
      {failed && <Button variant="glow" onClick={onRetry}><RefreshCw /> Resume processing</Button>}
    </div>
  );
}

export function Editor({ id }: { id: string }) {
  const router = useRouter();
  const search = useSearchParams();
  const [project, setProject] = React.useState<Project | null>(null);
  const [timeline, setTimeline] = React.useState<TL | null>(null);
  const [segments, setSegments] = React.useState<Segment[] | null>(null);
  const [trError, setTrError] = React.useState<string | null>(null);
  const [time, setTime] = React.useState(0);
  const [inPt, setIn] = React.useState<number | null>(null);
  const [outPt, setOut] = React.useState<number | null>(null);
  const [selClips, setSelClips] = React.useState<string[]>([]);
  const [selHl, setSelHl] = React.useState<string | null>(null);
  const [tab, setTab] = React.useState("highlights");
  const [help, setHelp] = React.useState(false);
  const [notFound, setNotFound] = React.useState(false);
  const player = React.useRef<PlayerHandle>(null);
  const tl = React.useRef<TimelineHandle>(null);
  const chatInput = React.useRef<HTMLInputElement>(null);

  const load = React.useCallback(async () => {
    try {
      const p = await api.project(id);
      setProject(p);
      if (p.status === "ready") {
        api.timeline(id).then(setTimeline).catch(() => {});
        api.transcript(id).then((r) => { setSegments(r.segments); setTrError(r.error ?? null); }).catch(() => setSegments([]));
      }
    } catch (e) {
      if ((e as { status?: number }).status === 404) setNotFound(true);
    }
  }, [id]);
  React.useEffect(() => { load(); }, [load]);

  // jump to ?t= from search / dashboard links
  const jumped = React.useRef(false);
  React.useEffect(() => {
    const t = Number(search.get("t"));
    if (!jumped.current && project?.status === "ready" && t > 0) {
      jumped.current = true;
      setTimeout(() => { player.current?.seek(t); tl.current?.reveal(t); }, 300);
    }
  }, [project?.status, search]);

  useLiveEvents((e) => {
    if (e.project_id !== id) return;
    const patch = projectPatch(e);
    if (patch) setProject((p) => (p ? { ...p, ...patch } as Project : p));
    if (PROJECT_RELOAD_EVENTS.includes(e.event) || e.event === "clip.created" || e.event === "clip.deleted") load();
  });

  const highlights = project?.highlights ?? [];
  const clips = project?.clips ?? [];
  const fps = project?.fps || 30;
  const selHighlight = highlights.find((h) => h.id === selHl) ?? null;
  const selClip = clips.find((c) => c.id === selClips[selClips.length - 1]) ?? null;

  const setClips = (fn: (c: Clip[]) => Clip[]) => setProject((p) => (p ? { ...p, clips: fn(p.clips ?? []) } : p));
  const setHighlights = (fn: (h: Highlight[]) => Highlight[]) => setProject((p) => (p ? { ...p, highlights: fn(p.highlights ?? []) } : p));

  // ------------------------------------------------------------ actions
  const seek = React.useCallback((t: number) => { player.current?.seek(t); setTime(t); }, []);

  const selectHighlight = (h: Highlight) => {
    setSelHl(h.id);
    seek(h.start);
    tl.current?.reveal(h.start);
  };

  const makeClipFromHighlight = async (h: Highlight) => {
    try {
      const c = await api.post<Clip>(`/api/highlights/${h.id}/clip`);
      setClips((cs) => (cs.some((x) => x.id === c.id) ? cs : [...cs, c]));
      setHighlights((hs) => hs.map((x) => (x.id === h.id ? { ...x, status: "accepted" } : x)));
      setSelClips([c.id]);
      setTab("clips");
      if (h.status !== "accepted") toast.success("Clip created", { description: c.name });
    } catch (e) { toast.error((e as Error).message); }
  };

  const createClip = async (start: number, end: number, snap = true) => {
    if (end - start < 0.5) return toast.error("Mark a range of at least half a second");
    try {
      const c = await api.post<Clip>(`/api/projects/${id}/clips`, { start, end, snap });
      setClips((cs) => [...cs, c]);
      setSelClips([c.id]);
      setTab("clips");
      setIn(null); setOut(null);
      toast.success(`Clip created · ${(c.end - c.start).toFixed(1)}s`, { description: snap ? "Edges snapped to sentence boundaries" : undefined });
    } catch (e) { toast.error((e as Error).message); }
  };

  const updateClip = async (cid: string, patch: Partial<Clip>) => {
    setClips((cs) => cs.map((c) => (c.id === cid ? { ...c, ...patch } : c)));
    try {
      const c = await api.patch<Clip>(`/api/clips/${cid}`, patch);
      setClips((cs) => cs.map((x) => (x.id === cid ? c : x)));
    } catch (e) { toast.error((e as Error).message); load(); }
  };

  const clipAction = async (a: "split" | "duplicate" | "delete" | "merge" | "snap", cid?: string) => {
    const target = cid ?? selClip?.id;
    try {
      if (a === "split" && target) {
        const [first, second] = await api.post<Clip[]>(`/api/clips/${target}/split`, { at: Math.round(time * fps) / fps });
        setClips((cs) => [...cs.map((c) => (c.id === first.id ? first : c)), second]);
        setSelClips([second.id]);
        toast.success("Split at playhead");
      } else if (a === "duplicate" && target) {
        const c = await api.post<Clip>(`/api/clips/${target}/duplicate`);
        setClips((cs) => [...cs, c]);
        setSelClips([c.id]);
      } else if (a === "delete" && target) {
        const ids = selClips.length > 1 && !cid ? selClips : [target];
        await Promise.all(ids.map((x) => api.del(`/api/clips/${x}`)));
        setClips((cs) => cs.filter((c) => !ids.includes(c.id)));
        setSelClips([]);
        load();
        toast.success(ids.length > 1 ? `${ids.length} clips deleted` : "Clip deleted");
      } else if (a === "merge") {
        if (selClips.length < 2) return toast.message("Shift-click two or more clips to merge them");
        const c = await api.post<Clip>(`/api/clips/merge`, { ids: selClips });
        setClips((cs) => [...cs.filter((x) => !selClips.includes(x.id)), c]);
        setSelClips([c.id]);
        toast.success("Clips merged");
      } else if (a === "snap" && target) {
        const c = await api.post<Clip>(`/api/clips/${target}/snap`);
        setClips((cs) => cs.map((x) => (x.id === c.id ? c : x)));
        toast.success("Snapped to sentence boundaries");
      }
    } catch (e) { toast.error((e as Error).message); }
  };

  const updateHighlight = async (h: Highlight, patch: Partial<Highlight>) => {
    setHighlights((hs) => hs.map((x) => (x.id === h.id ? { ...x, ...patch } : x)));
    try { await api.patch(`/api/highlights/${h.id}`, patch); } catch (e) { toast.error((e as Error).message); }
  };

  const selectClip = (cid: string, additive: boolean) => {
    setSelClips((s) => (additive ? (s.includes(cid) ? s.filter((x) => x !== cid) : [...s, cid]) : [cid]));
    if (!additive) setTab("clips");
  };

  const reprocess = async (force = false, language?: string) => {
    try {
      await api.post(`/api/projects/${id}/process`, { force, language });
      setProject((p) => (p ? { ...p, status: "processing", progress: 0, error: null } : p));
      setTimeline(null); setSegments(null);
      toast.success("Processing started");
    } catch (e) { toast.error((e as Error).message); }
  };

  // ------------------------------------------------------------ keyboard
  const keyState = React.useRef({ time, inPt, outPt, selHighlight, selClip, highlights, selClips });
  keyState.current = { time, inPt, outPt, selHighlight, selClip, highlights, selClips };
  // handlers change every render (they close over state) — the key listener always calls the latest
  const actions = React.useRef({ clipAction, createClip, makeClipFromHighlight, selectHighlight });
  actions.current = { clipAction, createClip, makeClipFromHighlight, selectHighlight };
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.closest("input, textarea, [contenteditable], [role=dialog], [role=slider]") || e.metaKey || e.ctrlKey) return;
      const s = keyState.current;
      const { clipAction, createClip, makeClipFromHighlight, selectHighlight } = actions.current;
      const p = player.current;
      if (!p) return;
      const k = e.key;
      const handled = (() => {
        switch (k) {
          case " ": p.toggle(); return true;
          case "k": case "K": p.shuttle(0); return true;
          case "j": case "J": p.shuttle(-1); return true;
          case "l": case "L": p.shuttle(1); return true;
          case "ArrowLeft": if (e.shiftKey) seek(s.time - 5); else p.step(-1); return true;
          case "ArrowRight": if (e.shiftKey) seek(s.time + 5); else p.step(1); return true;
          case "i": case "I": setIn(Math.round(s.time * fps) / fps); if (s.outPt !== null && s.outPt <= s.time) setOut(null); return true;
          case "o": case "O": setOut(Math.round(s.time * fps) / fps); if (s.inPt !== null && s.inPt >= s.time) setIn(null); return true;
          case "x": case "X": setIn(null); setOut(null); return true;
          case "c": case "C": case "Enter":
            if (s.inPt !== null && s.outPt !== null) createClip(Math.min(s.inPt, s.outPt), Math.max(s.inPt, s.outPt), !e.shiftKey);
            else if (s.selHighlight) makeClipFromHighlight(s.selHighlight);
            else toast.message("Mark in (I) and out (O) first, or select an AI pick");
            return true;
          case "s": case "S": if (s.selClip) clipAction("split", s.selClip.id); return true;
          case "m": case "M": clipAction("merge"); return true;
          case "d": case "D": if (s.selClip) clipAction("duplicate", s.selClip.id); return true;
          case "Delete": case "Backspace": if (s.selClips.length) clipAction("delete"); return true;
          case "p": case "P": { const r = s.selClip ?? s.selHighlight; if (r) p.playRange(r.start, r.end); return true; }
          case "[": case "]": {
            const sorted = [...s.highlights].filter((h) => h.status !== "rejected").sort((a, b) => a.start - b.start);
            const next = k === "]" ? sorted.find((h) => h.start > s.time + 0.5) : [...sorted].reverse().find((h) => h.start < s.time - 0.5);
            if (next) selectHighlight(next);
            return true;
          }
          case "?": setHelp(true); return true;
          case "\\": tl.current?.fit(); return true;
        }
        return false;
      })();
      if (handled) e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fps, seek]);

  // ------------------------------------------------------------ render
  if (notFound)
    return (
      <div className="grid h-full place-items-center p-8 text-center">
        <div className="space-y-3"><div className="text-lg font-semibold">Project not found</div><Button asChild variant="outline"><Link href="/library">Back to library</Link></Button></div>
      </div>
    );

  if (!project)
    return (
      <div className="flex h-full flex-col gap-3 p-4">
        <Skeleton className="h-10 w-80" />
        <div className="flex min-h-0 flex-1 gap-3"><Skeleton className="flex-1" /><Skeleton className="w-[380px]" /></div>
        <Skeleton className="h-52" />
      </div>
    );

  const ready = project.status === "ready";

  return (
    <div className="flex h-full min-h-0 flex-col">
      <input ref={chatInput} type="file" hidden accept=".json,.jsonl,.csv,.txt,.log" onChange={async (e) => {
        const f = e.target.files?.[0];
        if (!f) return;
        try { const r = await attachChat(id, f); toast.success(`Chat attached · ${r.messages.toLocaleString()} messages — re-analyzing`); load(); }
        catch (err) { toast.error((err as Error).message); }
        e.target.value = "";
      }} />
      {/* header */}
      <div className="flex h-14 shrink-0 items-center gap-3 border-b bg-panel/60 px-3 backdrop-blur">
        <Button asChild variant="ghost" size="icon-sm"><Link href="/library"><ArrowLeft /></Link></Button>
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-sm font-semibold">{project.title}</h1>
            <StatusBadge project={project} />
          </div>
          <div className="flex gap-2 truncate text-[11px] whitespace-nowrap text-muted-foreground max-md:hidden">
            <span>{formatDuration(project.duration)}</span>
            {project.width > 0 && <span>{project.width}×{project.height} · {Math.round(project.fps)} fps</span>}
            {project.language && <span className="uppercase">{project.language}</span>}
            {project.has_chat && <span>{project.chat_messages.toLocaleString()} chat msgs</span>}
            {ready && <span>{highlights.length} moments · analyzed in {Math.round(project.processing_seconds)}s</span>}
          </div>
        </div>
        <div className="ml-auto flex items-center gap-1.5 pr-40 max-md:pr-0">
          {ready && (
            <>
              <Tip content="Keyboard shortcuts" kbd="?"><Button variant="ghost" size="icon-sm" className="max-lg:hidden" onClick={() => setHelp(true)}><Keyboard /></Button></Tip>
              <BatchExportDialog project={project}>
                <Button size="sm" variant="outline" aria-label="Export top N"><Download /> <span className="max-md:hidden">Export top N</span></Button>
              </BatchExportDialog>
              <Button asChild size="sm" variant="glow">
                <Link href={`/projects/${id}/studio${selClip ? `?clip=${selClip.id}` : clips[0] ? `?clip=${clips[0].id}` : ""}`}><Clapperboard /> <span className="max-md:hidden">Clip </span>Studio</Link>
              </Button>
            </>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button variant="ghost" size="icon-sm"><MoreHorizontal /></Button></DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem onSelect={() => api.patch(`/api/projects/${id}`, { favorite: !project.favorite }).then(load)}>
                <Star className={cn(project.favorite && "fill-yellow-400 !text-yellow-400")} /> {project.favorite ? "Unfavorite" : "Favorite"}
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => chatInput.current?.click()}><MessageSquarePlus /> {project.has_chat ? "Replace chat log" : "Attach chat log"}</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => reprocess(false)}><RefreshCw /> Re-run analysis (cached)</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => reprocess(true)}><Sparkles /> Full re-analysis</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuLabel>Spoken language</DropdownMenuLabel>
              {[["en", "English"], ["ru", "Русский"], ["az", "Azərbaycanca"]].map(([code, name]) => (
                <DropdownMenuItem key={code} onSelect={() => reprocess(false, code)}><Languages /> {name}{project.language === code && " ✓"}</DropdownMenuItem>
              ))}
              <DropdownMenuSeparator />
              <DropdownMenuItem destructive onSelect={async () => {
                if (!confirm(`Delete “${project.title}” and all its clips and exports?`)) return;
                await api.del(`/api/projects/${id}`);
                toast.success("Project deleted");
                router.push("/library");
              }}><Trash2 /> Delete project</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {!ready ? (
        <div className="min-h-0 flex-1 overflow-y-auto"><ProcessingView project={project} onRetry={() => reprocess(false)} /></div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col max-lg:gap-3 max-lg:overflow-y-auto max-lg:py-3">
          {/* stacked on small screens: player, timeline, then the panel */}
          <div className="flex min-h-0 flex-1 gap-3 p-3 max-lg:contents">
            <div className="flex min-w-0 flex-1 flex-col gap-2 max-lg:mx-3 max-lg:flex-none lg:min-h-[240px]">
              <div className="min-h-0 flex-1 max-lg:h-[calc((100vw-1.5rem)*0.5625+3rem)] max-lg:max-h-[60dvh] max-lg:flex-none">
                <Player
                  ref={player}
                  src={project.video_url}
                  poster={project.thumbnail_url}
                  fps={fps}
                  duration={project.duration}
                  highlight={selHighlight}
                  onTime={setTime}
                  loopRange={selClip ? { start: selClip.start, end: selClip.end } : null}
                />
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-muted-foreground">Marks</span>
                <button onClick={() => inPt !== null && seek(inPt)} className={cn("kbd !min-w-20", inPt !== null && "!text-primary")}>I {inPt !== null ? formatTime(inPt, { ms: true }) : "—"}</button>
                <button onClick={() => outPt !== null && seek(outPt)} className={cn("kbd !min-w-20", outPt !== null && "!text-primary")}>O {outPt !== null ? formatTime(outPt, { ms: true }) : "—"}</button>
                {inPt !== null && outPt !== null && (
                  <>
                    <span className="font-mono text-muted-foreground tabular-nums">{Math.abs(outPt - inPt).toFixed(2)}s</span>
                    <Button size="xs" variant="default" onClick={() => createClip(Math.min(inPt, outPt), Math.max(inPt, outPt))}><Clapperboard /> Create clip</Button>
                    <Button size="xs" variant="ghost" onClick={() => { setIn(null); setOut(null); }}>Clear</Button>
                  </>
                )}
                <span className="ml-auto hidden text-muted-foreground lg:block">
                  <span className="kbd">J</span> <span className="kbd">K</span> <span className="kbd">L</span> shuttle · <span className="kbd">I</span> <span className="kbd">O</span> mark · <span className="kbd">C</span> clip · <span className="kbd">?</span> all shortcuts
                </span>
              </div>
            </div>
            <div className="flex shrink-0 flex-col overflow-hidden rounded-xl border bg-card max-lg:order-3 max-lg:mx-3 max-lg:h-[62dvh] lg:min-h-[320px] lg:w-[400px]">
              <Tabs value={tab} onValueChange={setTab} className="flex min-h-0 flex-1 flex-col">
                <div className="border-b p-2">
                  <TabsList className="w-full">
                    <TabsTrigger value="highlights"><Wand2 /> AI picks <span className="text-[10px] opacity-60">{highlights.filter((h) => h.status !== "rejected").length}</span></TabsTrigger>
                    <TabsTrigger value="clips"><ListVideo /> Clips <span className="text-[10px] opacity-60">{clips.length}</span></TabsTrigger>
                    <TabsTrigger value="transcript"><Captions /> Transcript</TabsTrigger>
                    <TabsTrigger value="tuning"><SlidersHorizontal /></TabsTrigger>
                  </TabsList>
                </div>
                <TabsContent value="highlights" className="min-h-0 flex-1">
                  <HighlightsPanel highlights={highlights} selected={selHl} time={time} onSelect={selectHighlight}
                    onPlay={(h) => { setSelHl(h.id); player.current?.playRange(h.start, h.end); }}
                    onClip={makeClipFromHighlight} onUpdate={updateHighlight} />
                </TabsContent>
                <TabsContent value="clips" className="min-h-0 flex-1">
                  <ClipsPanel project={project} clips={clips} selected={selClips} time={time} fps={fps} onSelect={selectClip} onChange={updateClip} onAction={clipAction}
                    onPlay={(c) => player.current?.playRange(c.start, c.end)} />
                </TabsContent>
                <TabsContent value="transcript" className="min-h-0 flex-1">
                  <TranscriptPanel segments={segments} time={time} onSeek={seek} error={trError} onRange={(a, b) => { setIn(a); setOut(b); seek(a); }} />
                </TabsContent>
                <TabsContent value="tuning" className="min-h-0 flex-1">
                  <TuningPanel project={project} onRescored={(hs) => { setHighlights(() => hs); toast.success(`${hs.length} moments re-ranked`); }} />
                </TabsContent>
              </Tabs>
            </div>
          </div>
          <div className="shrink-0 border-t bg-panel/70 px-3 pb-2 pt-1.5 max-lg:order-2 max-lg:border-b">
            <Timeline
              ref={tl}
              project={project}
              data={timeline}
              highlights={highlights}
              clips={clips}
              time={time}
              inPoint={inPt}
              outPoint={outPt}
              selectedClips={selClips}
              selectedHighlight={selHl}
              onSeek={seek}
              onSelectClip={selectClip}
              onSelectHighlight={selectHighlight}
              onClipChange={(cid, start, end) => updateClip(cid, { start, end })}
            />
          </div>
        </div>
      )}

      <Dialog open={help} onOpenChange={setHelp}>
        <DialogContent title="Keyboard shortcuts" description="Editor shortcuts work whenever you're not typing in a field.">
          <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
            {SHORTCUTS.map(([k, d]) => (
              <div key={k} className="flex items-center justify-between gap-3 text-sm">
                <span className="text-muted-foreground">{d}</span>
                <span className="shrink-0 font-mono text-xs">{k}</span>
              </div>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
