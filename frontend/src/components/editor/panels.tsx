"use client";
import * as React from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check, X, Star, Scissors, Copy, Trash2, Combine, Wand2, Play, Clapperboard, Plus, Search, Tag, RotateCcw, ChevronLeft, ChevronRight, Quote,
  SlidersHorizontal, Loader2, MessageSquare, AudioLines, Eye, Mic,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Tip } from "@/components/ui/tooltip";
import { Badge } from "@/components/ui/badge";
import { CategoryBadge, ScoreBadge, EmptyState } from "@/components/common";
import { api, type Clip, type Highlight, type Project, type Segment } from "@/lib/api";
import { categoryOf, SIGNAL_COLORS } from "@/lib/categories";
import { cn, formatTime } from "@/lib/utils";

/* ------------------------------------------------------------------ highlights */

export function HighlightsPanel({ highlights, selected, time, onSelect, onPlay, onClip, onUpdate }: {
  highlights: Highlight[]; selected: string | null; time: number;
  onSelect: (h: Highlight) => void; onPlay: (h: Highlight) => void; onClip: (h: Highlight) => void; onUpdate: (h: Highlight, patch: Partial<Highlight>) => void;
}) {
  const [cat, setCat] = React.useState<string | null>(null);
  const [showRejected, setShowRejected] = React.useState(false);
  const list = highlights
    .filter((h) => (!cat || h.category === cat) && (showRejected || h.status !== "rejected"))
    .sort((a, b) => b.score - a.score);
  const cats = Array.from(new Set(highlights.map((h) => h.category)));
  const selRef = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => selRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }), [selected]);

  if (!highlights.length)
    return <EmptyState icon={Wand2} title="No moments found" description="Lower the minimum score or adjust signal weights in Tuning, or attach a chat log." className="m-3" />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center gap-1 border-b p-2">
        <button onClick={() => setCat(null)} className={cn("rounded-md px-2 py-1 text-xs", !cat ? "bg-accent font-medium" : "text-muted-foreground hover:bg-accent/50")}>
          All {highlights.length}
        </button>
        {cats.map((c) => (
          <button key={c} onClick={() => setCat(cat === c ? null : c)} className={cn("rounded-md px-1.5 py-1", cat === c ? "bg-accent" : "hover:bg-accent/50")}>
            <CategoryBadge category={c} />
          </button>
        ))}
        <button onClick={() => setShowRejected(!showRejected)} className="ml-auto text-[11px] text-muted-foreground hover:text-foreground">
          {showRejected ? "Hide" : "Show"} rejected
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto p-2">
        <AnimatePresence initial={false}>
          {list.map((h, i) => {
            const active = time >= h.start && time <= h.end;
            const sel = selected === h.id;
            const c = categoryOf(h.category);
            return (
              <motion.div
                layout
                key={h.id}
                ref={sel ? selRef : undefined}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: h.status === "rejected" ? 0.45 : 1, y: 0 }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ delay: Math.min(i, 12) * 0.02 }}
                onClick={() => onSelect(h)}
                className={cn(
                  "group relative cursor-pointer overflow-hidden rounded-lg border bg-card p-2.5 transition-colors hover:border-primary/40",
                  sel && "border-primary/60 bg-primary/5 ring-1 ring-primary/30",
                )}
              >
                <div className="absolute inset-y-0 left-0 w-1" style={{ background: c.color }} />
                <div className="flex items-center gap-2 pl-1.5">
                  <ScoreBadge score={h.score} />
                  <CategoryBadge category={h.category} />
                  <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                    {formatTime(h.start)} · {Math.round(h.end - h.start)}s
                  </span>
                  {active && <span className="size-1.5 animate-pulse rounded-full bg-rose-500" />}
                  {h.status === "accepted" && <Badge variant="success" className="ml-auto"><Check /> Clipped</Badge>}
                </div>
                <p className="mt-1.5 pl-1.5 text-[13px] leading-snug">{h.reason}</p>
                {h.quote && (
                  <p className="mt-1 flex gap-1 pl-1.5 text-xs italic text-muted-foreground">
                    <Quote className="mt-0.5 size-3 shrink-0" /> {h.quote}
                  </p>
                )}
                <SignalBars signals={h.signals} />
                <div className="mt-2 flex items-center gap-1 pl-1.5 opacity-80 transition-opacity group-hover:opacity-100">
                  <Button size="xs" variant="secondary" onClick={(e) => { e.stopPropagation(); onPlay(h); }}><Play className="fill-current" /> Preview</Button>
                  <Button size="xs" variant={h.status === "accepted" ? "outline" : "default"} onClick={(e) => { e.stopPropagation(); onClip(h); }}>
                    <Clapperboard /> {h.status === "accepted" ? "Open clip" : "Make clip"}
                  </Button>
                  <div className="ml-auto flex">
                    <Tip content={h.favorite ? "Unfavorite" : "Favorite"}>
                      <Button size="icon-xs" variant="ghost" onClick={(e) => { e.stopPropagation(); onUpdate(h, { favorite: !h.favorite }); }}>
                        <Star className={cn(h.favorite && "fill-yellow-400 text-yellow-400")} />
                      </Button>
                    </Tip>
                    <Tip content={h.status === "rejected" ? "Restore" : "Reject"}>
                      <Button size="icon-xs" variant="ghost" onClick={(e) => { e.stopPropagation(); onUpdate(h, { status: h.status === "rejected" ? "suggested" : "rejected" }); }}>
                        {h.status === "rejected" ? <RotateCcw /> : <X />}
                      </Button>
                    </Tip>
                  </div>
                </div>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </div>
  );
}

function SignalBars({ signals }: { signals: Record<string, number> }) {
  const entries = Object.entries(signals ?? {}).filter(([k]) => k in SIGNAL_COLORS);
  if (!entries.length) return null;
  return (
    <div className="mt-2 flex gap-1.5 pl-1.5">
      {entries.map(([k, v]) => (
        <Tip key={k} content={`${k}: ${Math.round(v * 100)}%`}>
          <div className="flex flex-1 items-center gap-1">
            <span className="w-3 text-[9px] uppercase text-muted-foreground">{k[0]}</span>
            <div className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full" style={{ width: `${Math.min(100, v * 100)}%`, background: SIGNAL_COLORS[k] }} />
            </div>
          </div>
        </Tip>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ clips */

export function ClipsPanel({ project, clips, selected, time, fps, onSelect, onChange, onAction, onPlay }: {
  project: Project; clips: Clip[]; selected: string[]; time: number; fps: number;
  onSelect: (id: string, additive: boolean) => void;
  onChange: (id: string, patch: Partial<Clip>) => void;
  onAction: (a: "split" | "duplicate" | "delete" | "merge" | "snap", id?: string) => void;
  onPlay: (c: Clip) => void;
}) {
  const sorted = [...clips].sort((a, b) => a.start - b.start);
  const current = clips.find((c) => c.id === selected[selected.length - 1]);
  if (!clips.length)
    return (
      <EmptyState icon={Clapperboard} title="No clips yet" className="m-3" description={<>Turn an AI pick into a clip, or mark a range with <span className="kbd">I</span> / <span className="kbd">O</span> and press <span className="kbd">C</span>.</>} />
    );
  return (
    <div className="flex h-full min-h-0 flex-col">
      {current && <ClipInspector key={current.id} project={project} clip={current} fps={fps} time={time} onChange={onChange} onAction={onAction} multi={selected.length > 1} />}
      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
        {sorted.map((c) => {
          const sel = selected.includes(c.id);
          return (
            <motion.div
              layout
              key={c.id}
              onClick={(e) => onSelect(c.id, e.shiftKey || e.metaKey || e.ctrlKey)}
              className={cn("group flex cursor-pointer items-center gap-2 rounded-lg border bg-card px-2.5 py-2 hover:border-primary/40", sel && "border-primary/60 bg-primary/5")}
            >
              <div className="h-8 w-1 rounded-full" style={{ background: categoryOf(c.category).color }} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-[13px] font-medium">{c.name}</span>
                  {c.favorite && <Star className="size-3 shrink-0 fill-yellow-400 text-yellow-400" />}
                </div>
                <div className="flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground tabular-nums">
                  {formatTime(c.start)} → {formatTime(c.end)} · {(c.end - c.start).toFixed(1)}s
                  {c.tags.map((t) => <span key={t} className="font-sans text-primary">#{t}</span>)}
                </div>
              </div>
              <Button size="icon-xs" variant="ghost" className="opacity-0 group-hover:opacity-100" onClick={(e) => { e.stopPropagation(); onPlay(c); }}><Play /></Button>
              <Button asChild size="xs" variant="outline" className="opacity-70 group-hover:opacity-100">
                <Link href={`/projects/${project.id}/studio?clip=${c.id}`} onClick={(e) => e.stopPropagation()}>Studio</Link>
              </Button>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}

function TimeField({ label, value, fps, onCommit, onSetNow }: { label: string; value: number; fps: number; onCommit: (v: number) => void; onSetNow: () => void }) {
  const [txt, setTxt] = React.useState(formatTime(value, { ms: true }));
  React.useEffect(() => setTxt(formatTime(value, { ms: true })), [value]);
  const parse = (s: string) => {
    const parts = s.split(":").map(Number);
    if (parts.some(isNaN)) return null;
    return parts.reduce((a, p) => a * 60 + p, 0);
  };
  return (
    <div className="space-y-1">
      <Label className="flex items-center justify-between">
        {label}
        <button className="text-[10px] text-primary hover:underline" onClick={onSetNow}>set to playhead</button>
      </Label>
      <div className="flex items-center gap-0.5">
        <Button size="icon-xs" variant="outline" onClick={() => onCommit(Math.round((value - 1 / fps) * fps) / fps)}><ChevronLeft /></Button>
        <Input
          className="h-7 px-1.5 text-center font-mono text-xs tabular-nums"
          value={txt}
          onChange={(e) => setTxt(e.target.value)}
          onBlur={() => { const v = parse(txt); if (v !== null) onCommit(v); else setTxt(formatTime(value, { ms: true })); }}
          onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
        />
        <Button size="icon-xs" variant="outline" onClick={() => onCommit(Math.round((value + 1 / fps) * fps) / fps)}><ChevronRight /></Button>
      </div>
    </div>
  );
}

function ClipInspector({ project, clip, fps, time, onChange, onAction, multi }: {
  project: Project; clip: Clip; fps: number; time: number; multi: boolean;
  onChange: (id: string, patch: Partial<Clip>) => void; onAction: (a: "split" | "duplicate" | "delete" | "merge" | "snap", id?: string) => void;
}) {
  const [name, setName] = React.useState(clip.name);
  const [tag, setTag] = React.useState("");
  const inside = time > clip.start + 0.3 && time < clip.end - 0.3;
  return (
    <div className="space-y-3 border-b bg-panel/50 p-3">
      <div className="flex items-center gap-2">
        <Input
          value={name}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name !== clip.name && onChange(clip.id, { name })}
          onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
          className="h-8 font-medium"
        />
        <Button size="icon-sm" variant="ghost" onClick={() => onChange(clip.id, { favorite: !clip.favorite })}>
          <Star className={cn(clip.favorite && "fill-yellow-400 text-yellow-400")} />
        </Button>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <TimeField label="In" value={clip.start} fps={fps} onCommit={(v) => v < clip.end && onChange(clip.id, { start: Math.max(0, v) })} onSetNow={() => time < clip.end && onChange(clip.id, { start: Math.round(time * fps) / fps })} />
        <TimeField label="Out" value={clip.end} fps={fps} onCommit={(v) => v > clip.start && onChange(clip.id, { end: Math.min(project.duration, v) })} onSetNow={() => time > clip.start && onChange(clip.id, { end: Math.round(time * fps) / fps })} />
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>Duration <span className="font-mono text-foreground tabular-nums">{(clip.end - clip.start).toFixed(2)}s</span></span>
        {clip.end - clip.start > 60 && <span className="text-warning">over 60s — long for Shorts</span>}
      </div>
      <div className="flex flex-wrap gap-1">
        <Tip content="Split at playhead" kbd="S"><Button size="xs" variant="outline" disabled={!inside} onClick={() => onAction("split", clip.id)}><Scissors /> Split</Button></Tip>
        <Tip content="Merge selected clips" kbd="M"><Button size="xs" variant="outline" disabled={!multi} onClick={() => onAction("merge")}><Combine /> Merge</Button></Tip>
        <Tip content="Duplicate" kbd="D"><Button size="xs" variant="outline" onClick={() => onAction("duplicate", clip.id)}><Copy /> Duplicate</Button></Tip>
        <Tip content="Snap edges to sentence boundaries"><Button size="xs" variant="outline" onClick={() => onAction("snap", clip.id)}><Wand2 /> Smart trim</Button></Tip>
        <Tip content="Delete" kbd="Del"><Button size="xs" variant="ghost" className="text-destructive" onClick={() => onAction("delete", clip.id)}><Trash2 /></Button></Tip>
      </div>
      <div className="flex flex-wrap items-center gap-1">
        {clip.tags.map((t) => (
          <button key={t} onClick={() => onChange(clip.id, { tags: clip.tags.filter((x) => x !== t) })} className="group flex items-center gap-0.5 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] text-primary">
            #{t} <X className="size-2.5 opacity-50 group-hover:opacity-100" />
          </button>
        ))}
        <div className="relative">
          <Tag className="absolute left-2 top-1/2 size-3 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={tag}
            onChange={(e) => setTag(e.target.value.replace(/\s/g, ""))}
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === "Enter" && tag) {
                onChange(clip.id, { tags: Array.from(new Set([...clip.tags, tag.replace(/^#/, "")])) });
                setTag("");
              }
            }}
            placeholder="add tag"
            className="h-6 w-24 rounded-full pl-6 text-[11px]"
          />
        </div>
      </div>
      <Button asChild size="sm" variant="glow" className="w-full">
        <Link href={`/projects/${project.id}/studio?clip=${clip.id}`}><Clapperboard /> Open in Clip Studio</Link>
      </Button>
    </div>
  );
}

/* ------------------------------------------------------------------ transcript */

export function TranscriptPanel({ segments, time, onSeek, error, onRange }: {
  segments: Segment[] | null; time: number; onSeek: (t: number) => void; error?: string | null; onRange: (start: number, end: number) => void;
}) {
  const [q, setQ] = React.useState("");
  const activeRef = React.useRef<HTMLDivElement>(null);
  const box = React.useRef<HTMLDivElement>(null);
  const [follow, setFollow] = React.useState(true);
  const activeIdx = segments ? segments.findIndex((s) => time >= s.start && time < s.end + 0.3) : -1;
  React.useEffect(() => {
    if (follow && activeRef.current && box.current) {
      const el = activeRef.current, b = box.current;
      if (el.offsetTop < b.scrollTop + 40 || el.offsetTop > b.scrollTop + b.clientHeight - 80) b.scrollTo({ top: el.offsetTop - 60, behavior: "smooth" });
    }
  }, [activeIdx, follow]);

  if (!segments) return <div className="grid h-40 place-items-center"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>;
  if (!segments.length)
    return (
      <EmptyState icon={Mic} title="No transcript" className="m-3"
        description={error ? `Transcription unavailable: ${error}` : "Speech will appear here after transcription. Detection still uses audio, chat and visual signals."} />
    );
  const ql = q.toLowerCase();
  const shown = q ? segments.filter((s) => s.text.toLowerCase().includes(ql)) : segments;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b p-2">
        <div className="relative flex-1">
          <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Search transcript…" className="h-8 pl-8 text-xs" />
        </div>
        <Button size="xs" variant={follow ? "secondary" : "ghost"} onClick={() => setFollow(!follow)}>Follow</Button>
      </div>
      <div ref={box} className="relative min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2" onWheel={() => setFollow(false)}>
        {q && <div className="px-2 pb-1 text-xs text-muted-foreground">{shown.length} matches</div>}
        {shown.map((s) => {
          const idx = segments.indexOf(s);
          const active = idx === activeIdx;
          return (
            <div key={idx} ref={active ? activeRef : undefined} className={cn("group flex gap-2 rounded-md px-2 py-1.5 text-[13px] leading-relaxed", active ? "bg-primary/10" : "hover:bg-accent/50")}>
              <button onClick={() => onSeek(s.start)} className="mt-0.5 shrink-0 font-mono text-[10px] text-muted-foreground tabular-nums hover:text-primary">{formatTime(s.start)}</button>
              <p className="flex-1">
                {s.words?.length
                  ? s.words.map((w, i) => {
                      const on = time >= w.start && time < w.end;
                      const hit = q && w.word.toLowerCase().includes(ql);
                      return (
                        <span key={i} onClick={() => onSeek(w.start)} className={cn("cursor-pointer rounded-sm transition-colors hover:bg-primary/20", on && "bg-primary text-primary-foreground", hit && "bg-yellow-400/40")}>
                          {w.word}{" "}
                        </span>
                      );
                    })
                  : s.text}
              </p>
              <Tip content="Make clip from this sentence">
                <button onClick={() => onRange(s.start, s.end)} className="h-fit shrink-0 rounded p-0.5 text-muted-foreground opacity-0 hover:text-primary group-hover:opacity-100"><Plus className="size-3.5" /></button>
              </Tip>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ tuning */

const SIGNAL_META: Record<string, { icon: React.ComponentType<{ className?: string }>; label: string; hint: string }> = {
  audio: { icon: AudioLines, label: "Audio", hint: "volume spikes, laughter, screaming, music drops" },
  chat: { icon: MessageSquare, label: "Chat", hint: "message-rate spikes, emote spam, “clip it”" },
  transcript: { icon: Mic, label: "Transcript", hint: "funny / emotional / quotable lines (Claude)" },
  visual: { icon: Eye, label: "Visual", hint: "scene changes, motion, flashes" },
};

export function TuningPanel({ project, onRescored }: { project: Project; onRescored: (h: Highlight[]) => void }) {
  const [params, setParams] = React.useState<Record<string, any> | null>(null);
  const [defaults, setDefaults] = React.useState<Record<string, any> | null>(null);
  const [delay, setDelay] = React.useState(5);
  const [busy, setBusy] = React.useState(false);
  const timer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  React.useEffect(() => {
    api.get<{ params: Record<string, any>; defaults: Record<string, any>; chat_delay: number }>(`/api/projects/${project.id}/params`).then((r) => {
      setParams(r.params);
      setDefaults(r.defaults);
      setDelay(r.chat_delay);
    });
  }, [project.id]);

  const apply = (next: Record<string, any>, extra: Record<string, unknown> = {}) => {
    setParams(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setBusy(true);
      try {
        const r = await api.post<{ highlights: Highlight[] | null; job_id?: string }>(`/api/projects/${project.id}/rescore`, {
          weights: next.weights, min_len: next.min_len, max_len: next.max_len, max_highlights: next.max_highlights, min_score: next.min_score, pre_roll: next.pre_roll, ...extra,
        });
        if (r.highlights) onRescored(r.highlights);
        else toast.message("Re-analyzing chat with the new delay…");
      } catch (e) {
        toast.error((e as Error).message);
      } finally {
        setBusy(false);
      }
    }, 350);
  };

  if (!params || !defaults) return <div className="grid h-40 place-items-center"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>;
  const det = (project.detection?.signals ?? {}) as Record<string, { available?: boolean; mode?: string }>;
  const num = (key: string, label: string, min: number, max: number, step: number, fmt: (v: number) => string) => (
    <div className="space-y-2">
      <div className="flex justify-between text-xs"><span className="text-muted-foreground">{label}</span><span className="font-mono tabular-nums">{fmt(params[key])}</span></div>
      <Slider min={min} max={max} step={step} value={[params[key]]} onValueChange={([v]) => apply({ ...params, [key]: v })} />
    </div>
  );
  return (
    <div className="h-full space-y-5 overflow-y-auto p-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-semibold"><SlidersHorizontal className="size-4 text-primary" /> Signal weights</div>
        {busy ? <Loader2 className="size-4 animate-spin text-primary" /> : (
          <Button size="xs" variant="ghost" onClick={() => apply({ ...params, ...defaults, weights: { ...defaults.weights } })}><RotateCcw /> Reset</Button>
        )}
      </div>
      {Object.entries(SIGNAL_META).map(([k, m]) => {
        const info = det[k];
        const off = !info || info.available === false;
        return (
          <div key={k} className={cn("space-y-2", off && "opacity-50")}>
            <div className="flex items-center gap-2 text-sm">
              <m.icon className="size-3.5" />
              <span className="font-medium" style={{ color: SIGNAL_COLORS[k] }}>{m.label}</span>
              {off && <Badge variant="outline">no data</Badge>}
              {info?.mode && <Badge variant="secondary">{info.mode}</Badge>}
              <span className="ml-auto font-mono text-xs tabular-nums">{(params.weights[k] ?? 0).toFixed(1)}×</span>
            </div>
            <Slider min={0} max={3} step={0.1} value={[params.weights[k] ?? 0]} onValueChange={([v]) => apply({ ...params, weights: { ...params.weights, [k]: v } })} />
            <div className="text-[11px] text-muted-foreground">{m.hint}</div>
          </div>
        );
      })}
      <div className="space-y-4 border-t pt-4">
        <div className="text-sm font-semibold">Clip rules</div>
        {num("min_len", "Minimum length", 5, 60, 1, (v) => `${v}s`)}
        {num("max_len", "Maximum length", 15, 180, 5, (v) => `${v}s`)}
        {num("pre_roll", "Lead-in before the peak", 0, 15, 0.5, (v) => `${v}s`)}
        {num("min_score", "Minimum hype", 0.05, 0.8, 0.01, (v) => `${Math.round(v * 100)}%`)}
        {num("max_highlights", "Max moments", 5, 120, 1, (v) => `${v}`)}
        {project.has_chat && (
          <div className="space-y-2">
            <div className="flex justify-between text-xs"><span className="text-muted-foreground">Chat reaction delay</span><span className="font-mono tabular-nums">{delay}s</span></div>
            <Slider min={0} max={20} step={0.5} value={[delay]} onValueChange={([v]) => setDelay(v)} onValueCommit={([v]) => apply(params, { chat_delay: v })} />
            <div className="text-[11px] text-muted-foreground">Viewers react a few seconds after the moment (stream latency). Changing this re-analyzes chat.</div>
          </div>
        )}
      </div>
      <div className="rounded-lg border bg-muted/30 p-3 text-[11px] leading-relaxed text-muted-foreground">
        Moments are re-ranked instantly — analysis is cached, nothing is reprocessed. Clips you already made and favorited
        moments are kept.
      </div>
    </div>
  );
}
