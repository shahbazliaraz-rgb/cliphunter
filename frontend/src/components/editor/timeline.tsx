"use client";
/**
 * Full-stream timeline on a single canvas.
 * Lanes: ruler · hype heatmap · waveform · chat activity · AI highlights · clips (with trim handles).
 * Zoom with Ctrl/⌘+wheel or the slider, scroll with wheel/trackpad, scrub anywhere, drag clip edges
 * (frame-snapped, magnetic to the playhead and I/O marks) or the clip body to move it.
 */
import * as React from "react";
import { useTheme } from "next-themes";
import { Minus, Plus, Maximize2, Magnet } from "lucide-react";
import type { Clip, Highlight, Project, Timeline as TL } from "@/lib/api";
import { categoryOf, heat } from "@/lib/categories";
import { clamp, cn, formatTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/tooltip";

const LANES = [
  { id: "ruler", label: "", h: 22 },
  { id: "hype", label: "Hype", h: 30 },
  { id: "wave", label: "Audio", h: 40 },
  { id: "chat", label: "Chat", h: 28 },
  { id: "hl", label: "AI picks", h: 26 },
  { id: "clips", label: "Clips", h: 40 },
] as const;
type LaneId = (typeof LANES)[number]["id"];
const GAP = 4;
const TOTAL_H = LANES.reduce((a, l) => a + l.h + GAP, 0) + 6;
const EDGE_PX = 7;

function laneY(id: LaneId) {
  let y = 0;
  for (const l of LANES) {
    if (l.id === id) return { y, h: l.h };
    y += l.h + GAP;
  }
  return { y: 0, h: 0 };
}

export interface TimelineHandle {
  fit(): void;
  reveal(t: number): void;
}

interface Props {
  project: Project;
  data: TL | null;
  highlights: Highlight[];
  clips: Clip[];
  time: number;
  inPoint: number | null;
  outPoint: number | null;
  selectedClips: string[];
  selectedHighlight: string | null;
  onSeek: (t: number) => void;
  onSelectClip: (id: string, additive: boolean) => void;
  onSelectHighlight: (h: Highlight) => void;
  onClipChange: (id: string, start: number, end: number) => void;
}

type Drag =
  | { kind: "scrub" }
  | { kind: "trim"; id: string; edge: "start" | "end"; start: number; end: number }
  | { kind: "move"; id: string; grab: number; start: number; end: number; moved: boolean }
  | { kind: "pan"; x0: number; off0: number };

export const Timeline = React.forwardRef<TimelineHandle, Props>(function Timeline(props, ref) {
  const { project, data, highlights, clips, time, inPoint, outPoint, selectedClips, selectedHighlight } = props;
  const duration = Math.max(1, project.duration || data?.duration || 1);
  const fps = project.fps || 30;
  const wrap = React.useRef<HTMLDivElement>(null);
  const canvas = React.useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = React.useState(800);
  const [view, setView] = React.useState({ start: 0, span: duration }); // seconds visible
  const [hover, setHover] = React.useState<{ x: number; t: number } | null>(null);
  const [draft, setDraft] = React.useState<{ id: string; start: number; end: number } | null>(null);
  const [magnet, setMagnet] = React.useState(true);
  const drag = React.useRef<Drag | null>(null);
  const { resolvedTheme } = useTheme();
  const propsRef = React.useRef(props);
  propsRef.current = props;

  React.useEffect(() => setView({ start: 0, span: duration }), [duration]);
  React.useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const minSpan = Math.min(duration, 4);
  const setViewClamped = React.useCallback(
    (start: number, span: number) => {
      span = clamp(span, minSpan, duration);
      start = clamp(start, 0, duration - span);
      setView({ start, span });
    },
    [duration, minSpan],
  );

  React.useImperativeHandle(ref, () => ({
    fit: () => setViewClamped(0, duration),
    reveal: (t: number) =>
      setView((v) => (t < v.start || t > v.start + v.span ? { start: clamp(t - v.span * 0.2, 0, duration - v.span), span: v.span } : v)),
  }), [duration, setViewClamped]);

  // follow the playhead while playing past the right edge
  React.useEffect(() => {
    setView((v) => {
      if (v.span >= duration) return v;
      if (time > v.start + v.span * 0.97 || time < v.start) return { start: clamp(time - v.span * 0.1, 0, duration - v.span), span: v.span };
      return v;
    });
  }, [time, duration]);

  const x2t = React.useCallback((x: number) => view.start + (x / width) * view.span, [view, width]);
  const t2x = React.useCallback((t: number) => ((t - view.start) / view.span) * width, [view, width]);

  // ---------------------------------------------------------------- drawing
  React.useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(width * dpr);
    c.height = Math.round(TOTAL_H * dpr);
    const ctx = c.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const css = getComputedStyle(c);
    const col = (v: string) => css.getPropertyValue(v).trim() || "#888";
    const fg = col("--foreground"), muted = col("--muted-foreground"), border = col("--border"), primary = col("--primary"), lane = col("--muted");
    ctx.clearRect(0, 0, width, TOTAL_H);
    ctx.font = "10px ui-sans-serif, system-ui";
    const pxPerSec = width / view.span;

    // lane backgrounds
    for (const l of LANES) {
      if (l.id === "ruler") continue;
      const { y, h } = laneY(l.id);
      ctx.fillStyle = lane;
      ctx.globalAlpha = 0.45;
      ctx.fillRect(0, y, width, h);
      ctx.globalAlpha = 1;
    }

    // ruler
    const steps = [0.1, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
    const major = steps.find((s) => s * pxPerSec >= 90) ?? 3600;
    const minor = major / 5;
    ctx.strokeStyle = border;
    ctx.fillStyle = muted;
    ctx.beginPath();
    for (let i = Math.floor(view.start / minor); i * minor <= view.start + view.span; i++) {
      const t = Math.round(i * minor * 1000) / 1000;
      const x = Math.round(t2x(t)) + 0.5;
      const isMajor = i % 5 === 0;
      ctx.moveTo(x, isMajor ? 10 : 16);
      ctx.lineTo(x, 22);
      if (isMajor) ctx.fillText(formatTime(t, { ms: major < 1 }), x + 3, 10);
    }
    ctx.stroke();

    // frame ticks when deeply zoomed
    if (pxPerSec / fps > 6) {
      ctx.globalAlpha = 0.35;
      ctx.beginPath();
      for (let f = Math.floor(view.start * fps); f / fps <= view.start + view.span; f++) {
        const x = Math.round(t2x(f / fps)) + 0.5;
        ctx.moveTo(x, 18);
        ctx.lineTo(x, 22);
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    const series = (arr: number[] | undefined, rate: number, id: LaneId, draw: (x: number, v: number, y: number, h: number, w: number) => void) => {
      if (!arr?.length) return;
      const { y, h } = laneY(id);
      const cols = Math.ceil(width);
      const step = 1; // px
      for (let px = 0; px < cols; px += step) {
        const t0 = x2t(px), t1 = x2t(px + step);
        const i0 = Math.max(0, Math.floor(t0 * rate)), i1 = Math.min(arr.length, Math.max(i0 + 1, Math.ceil(t1 * rate)));
        let v = 0;
        for (let i = i0; i < i1; i++) v = Math.max(v, arr[i] ?? 0);
        draw(px, v, y, h, step);
      }
    };

    if (data) {
      // hype heatmap
      series(data.hype, 1, "hype", (x, v, y, h, w) => {
        ctx.fillStyle = heat(v);
        ctx.fillRect(x, y, w + 0.5, h);
      });
      // waveform (mirrored)
      ctx.fillStyle = col("--primary");
      ctx.globalAlpha = 0.75;
      series(data.waveform, data.waveform_rate ?? 10, "wave", (x, v, y, h, w) => {
        const a = Math.max(0.5, v * (h / 2 - 2));
        ctx.fillRect(x, y + h / 2 - a, w, a * 2);
      });
      ctx.globalAlpha = 1;
      // chat activity (area)
      const chat = data.chat_rate;
      if (chat?.length) {
        const mx = Math.max(1, ...chat);
        const { y, h } = laneY("chat");
        ctx.beginPath();
        ctx.moveTo(0, y + h);
        series(chat, 1, "chat", (x, v) => ctx.lineTo(x, y + h - (v / mx) * (h - 3)));
        ctx.lineTo(width, y + h);
        ctx.closePath();
        const g = ctx.createLinearGradient(0, y, 0, y + h);
        g.addColorStop(0, "rgba(167,139,250,0.9)");
        g.addColorStop(1, "rgba(167,139,250,0.15)");
        ctx.fillStyle = g;
        ctx.fill();
      } else {
        const { y, h } = laneY("chat");
        ctx.fillStyle = muted;
        ctx.fillText("no chat log — attach one for better detection", 8, y + h / 2 + 3);
      }
      // scene cuts as tiny ticks on the hype lane
      if (data.scene_cuts?.length && pxPerSec > 3) {
        const { y } = laneY("hype");
        ctx.fillStyle = "rgba(255,255,255,0.6)";
        for (const t of data.scene_cuts) if (t >= view.start && t <= view.start + view.span) ctx.fillRect(t2x(t), y, 1, 4);
      }
    }

    // highlights
    {
      const { y, h } = laneY("hl");
      for (const hl of highlights) {
        if (hl.end < view.start || hl.start > view.start + view.span) continue;
        const x0 = t2x(hl.start), x1 = t2x(hl.end);
        const c = categoryOf(hl.category).color;
        const sel = hl.id === selectedHighlight;
        ctx.globalAlpha = hl.status === "rejected" ? 0.25 : sel ? 1 : 0.8;
        ctx.fillStyle = c + (sel ? "" : "55");
        roundRect(ctx, x0, y + 2, Math.max(3, x1 - x0), h - 4, 4);
        ctx.fill();
        ctx.strokeStyle = c;
        ctx.lineWidth = sel ? 2 : 1;
        ctx.stroke();
        ctx.lineWidth = 1;
        if (x1 - x0 > 26) {
          ctx.fillStyle = sel ? "#000" : fg;
          ctx.font = "bold 10px ui-sans-serif, system-ui";
          ctx.fillText(`${Math.round(hl.score)}`, x0 + 5, y + h / 2 + 3.5);
          if (x1 - x0 > 80) {
            ctx.font = "10px ui-sans-serif, system-ui";
            ctx.fillText(hl.category, x0 + 24, y + h / 2 + 3.5);
          }
        }
        // peak tick
        ctx.fillStyle = c;
        ctx.fillRect(t2x(hl.peak) - 0.5, y, 1, 3);
        ctx.globalAlpha = 1;
      }
    }

    // clips (overlapping clips are stacked into sub-rows)
    {
      const { y: laneTop, h: laneH } = laneY("clips");
      const rowsOf = clipRows(clips.map((c) => (draft && draft.id === c.id ? { ...c, ...draft } : c)));
      const nRows = Math.max(1, ...Object.values(rowsOf).map((r) => r + 1));
      const h = laneH / nRows;
      for (const cl of clips) {
        const d = draft && draft.id === cl.id ? draft : cl;
        if (d.end < view.start || d.start > view.start + view.span) continue;
        const y = laneTop + rowsOf[cl.id] * h;
        const x0 = t2x(d.start), x1 = t2x(d.end);
        const sel = selectedClips.includes(cl.id);
        const c = categoryOf(cl.category).color;
        if (sel) ctx.fillStyle = primary;
        else {
          const g = ctx.createLinearGradient(0, y, 0, y + h);
          g.addColorStop(0, c + "cc");
          g.addColorStop(1, c + "77");
          ctx.fillStyle = g;
        }
        roundRect(ctx, x0, y + 1, Math.max(4, x1 - x0), h - 2, 5);
        ctx.fill();
        if (sel) {
          ctx.strokeStyle = fg;
          ctx.lineWidth = 1.5;
          ctx.stroke();
          ctx.lineWidth = 1;
        }
        // handles
        if (x1 - x0 > 14) {
          const hh = Math.min(14, h - 6);
          ctx.fillStyle = "rgba(0,0,0,0.45)";
          ctx.fillRect(x0 + 2, y + h / 2 - hh / 2, 3, hh);
          ctx.fillRect(x1 - 5, y + h / 2 - hh / 2, 3, hh);
        }
        if (x1 - x0 > 50) {
          ctx.save();
          ctx.beginPath();
          ctx.rect(x0 + 8, y, x1 - x0 - 16, h);
          ctx.clip();
          ctx.fillStyle = "#fff";
          ctx.font = `600 ${h < 20 ? 9 : 11}px ui-sans-serif, system-ui`;
          ctx.fillText(cl.name, x0 + 9, y + h / 2 + (h < 20 ? 3 : 4));
          ctx.restore();
        }
      }
    }

    // in/out selection
    if (inPoint !== null || outPoint !== null) {
      const a = inPoint ?? view.start, b = outPoint ?? view.start + view.span;
      ctx.fillStyle = primary;
      ctx.globalAlpha = 0.12;
      ctx.fillRect(t2x(Math.min(a, b)), 22, Math.abs(t2x(b) - t2x(a)), TOTAL_H - 22);
      ctx.globalAlpha = 1;
      ctx.fillStyle = primary;
      for (const [t, label] of [[inPoint, "I"], [outPoint, "O"]] as const) {
        if (t === null) continue;
        const x = t2x(t);
        ctx.fillRect(x - 0.5, 22, 1.5, TOTAL_H - 22);
        ctx.beginPath();
        ctx.moveTo(x, 22);
        ctx.lineTo(x + (label === "I" ? 8 : -8), 22);
        ctx.lineTo(x, 30);
        ctx.fill();
      }
    }

    // hover line
    if (hover) {
      ctx.fillStyle = fg;
      ctx.globalAlpha = 0.35;
      ctx.fillRect(hover.x, 0, 1, TOTAL_H);
      ctx.globalAlpha = 1;
    }

    // playhead
    const px = t2x(time);
    if (px >= -2 && px <= width + 2) {
      ctx.fillStyle = "#f43f5e";
      ctx.fillRect(px - 0.75, 0, 1.5, TOTAL_H);
      ctx.beginPath();
      ctx.moveTo(px - 6, 0);
      ctx.lineTo(px + 6, 0);
      ctx.lineTo(px + 6, 8);
      ctx.lineTo(px, 14);
      ctx.lineTo(px - 6, 8);
      ctx.closePath();
      ctx.fill();
    }
  }, [width, view, data, highlights, clips, draft, time, inPoint, outPoint, selectedClips, selectedHighlight, hover, resolvedTheme, fps, t2x, x2t]);

  // ---------------------------------------------------------------- interaction
  const laneAt = (y: number): LaneId => {
    for (const l of LANES) {
      const { y: ly, h } = laneY(l.id);
      if (y >= ly && y < ly + h + GAP) return l.id;
    }
    return "clips";
  };

  const snapT = React.useCallback(
    (t: number, exclude?: string) => {
      t = Math.round(t * fps) / fps; // frame-accurate
      if (!magnet) return clamp(t, 0, duration);
      const p = propsRef.current;
      const targets = [p.time, p.inPoint, p.outPoint, ...p.clips.filter((c) => c.id !== exclude).flatMap((c) => [c.start, c.end])].filter(
        (v): v is number => v !== null && v !== undefined,
      );
      const tol = (8 / width) * view.span;
      let best = t, bd = tol;
      for (const s of targets) {
        const d = Math.abs(s - t);
        if (d < bd) { bd = d; best = s; }
      }
      return clamp(best, 0, duration);
    },
    [fps, magnet, width, view.span, duration],
  );

  const pos = (e: { clientX: number; clientY: number }) => {
    const r = canvas.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  const hitClip = (x: number, y?: number) => {
    const t = x2t(x);
    let pool = clips;
    if (y !== undefined) {
      const rows = clipRows(clips);
      const n = Math.max(1, ...Object.values(rows).map((r) => r + 1));
      const { y: top, h } = laneY("clips");
      const row = Math.min(n - 1, Math.max(0, Math.floor(((y - top) / h) * n)));
      pool = clips.filter((c) => rows[c.id] === row);
    }
    const tol = (EDGE_PX / width) * view.span;
    // prefer selected clip edges
    const ordered = [...pool].sort((a, b) => Number(selectedClips.includes(b.id)) - Number(selectedClips.includes(a.id)));
    for (const c of ordered) {
      if (Math.abs(t - c.start) <= tol) return { clip: c, edge: "start" as const };
      if (Math.abs(t - c.end) <= tol) return { clip: c, edge: "end" as const };
    }
    const inside = pool.find((c) => t > c.start && t < c.end);
    return inside ? { clip: inside, edge: null } : null;
  };

  const onPointerDown = (e: React.PointerEvent) => {
    const { x, y } = pos(e);
    const lane = laneAt(y);
    const t = x2t(x);
    (e.target as Element).setPointerCapture(e.pointerId);
    if (e.button === 1 || (e.button === 0 && e.altKey)) {
      drag.current = { kind: "pan", x0: x, off0: view.start };
      return;
    }
    if (lane === "clips") {
      const hit = hitClip(x, y);
      if (hit?.edge) {
        props.onSelectClip(hit.clip.id, false);
        drag.current = { kind: "trim", id: hit.clip.id, edge: hit.edge, start: hit.clip.start, end: hit.clip.end };
        setDraft({ id: hit.clip.id, start: hit.clip.start, end: hit.clip.end });
        return;
      }
      if (hit) {
        props.onSelectClip(hit.clip.id, e.shiftKey || e.metaKey || e.ctrlKey);
        drag.current = { kind: "move", id: hit.clip.id, grab: t - hit.clip.start, start: hit.clip.start, end: hit.clip.end, moved: false };
        return;
      }
    }
    if (lane === "hl") {
      const h = highlights.find((h) => t >= h.start && t <= h.end);
      if (h) {
        props.onSelectHighlight(h);
        return;
      }
    }
    drag.current = { kind: "scrub" };
    props.onSeek(clamp(t, 0, duration));
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const { x, y } = pos(e);
    const t = clamp(x2t(x), 0, duration);
    setHover({ x, t });
    const d = drag.current;
    const cv = canvas.current!;
    if (!d) {
      const lane = laneAt(y);
      const hit = lane === "clips" ? hitClip(x, y) : null;
      cv.style.cursor = hit?.edge ? "ew-resize" : hit ? "grab" : lane === "hl" && highlights.some((h) => t >= h.start && t <= h.end) ? "pointer" : "text";
      return;
    }
    if (d.kind === "scrub") props.onSeek(t);
    else if (d.kind === "pan") setViewClamped(d.off0 - ((x - d.x0) / width) * view.span, view.span);
    else if (d.kind === "trim") {
      const st = snapT(t, d.id);
      const minLen = 1 / fps * 6;
      if (d.edge === "start") setDraft({ id: d.id, start: Math.min(st, d.end - minLen), end: d.end });
      else setDraft({ id: d.id, start: d.start, end: Math.max(st, d.start + minLen) });
      props.onSeek(d.edge === "start" ? Math.min(st, d.end - minLen) : Math.max(st, d.start + minLen));
    } else if (d.kind === "move") {
      const len = d.end - d.start;
      let s = snapT(t - d.grab, d.id);
      // also allow the clip's end to magnet-snap
      const se = snapT(s + len, d.id);
      if (Math.abs(se - (s + len)) > 1e-6) s = se - len;
      s = clamp(s, 0, duration - len);
      d.moved = true;
      cv.style.cursor = "grabbing";
      setDraft({ id: d.id, start: s, end: s + len });
    }
  };

  const onPointerUp = () => {
    const d = drag.current;
    drag.current = null;
    if ((d?.kind === "trim" || (d?.kind === "move" && d.moved)) && draft) {
      props.onClipChange(draft.id, round3(draft.start), round3(draft.end));
    } else if (d?.kind === "move" && !d.moved) {
      const c = clips.find((c) => c.id === d.id);
      if (c) props.onSeek(c.start);
    }
    // keep the draft until fresh props arrive to avoid a flicker back to the old position
    setTimeout(() => setDraft(null), 400);
  };

  const onWheel = React.useCallback(
    (e: WheelEvent) => {
      const r = canvas.current!.getBoundingClientRect();
      const x = e.clientX - r.left;
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        const k = Math.exp(e.deltaY * 0.0025);
        const anchor = view.start + (x / width) * view.span;
        const span = clamp(view.span * k, minSpan, duration);
        setViewClamped(anchor - (x / width) * span, span);
      } else if (view.span < duration) {
        const dx = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        if (dx) {
          e.preventDefault();
          setViewClamped(view.start + (dx / width) * view.span, view.span);
        }
      }
    },
    [view, width, duration, minSpan, setViewClamped],
  );
  React.useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    c.addEventListener("wheel", onWheel, { passive: false });
    return () => c.removeEventListener("wheel", onWheel);
  }, [onWheel]);

  const zoom = (k: number) => {
    const anchor = clamp(time, view.start, view.start + view.span);
    const rel = (anchor - view.start) / view.span;
    const span = clamp(view.span * k, minSpan, duration);
    setViewClamped(anchor - rel * span, span);
  };

  // sprite preview
  const sprite = project.sprite;
  const tileH = sprite ? Math.round((sprite.tile_w * (project.height || 9)) / (project.width || 16)) : 0;
  const preview = hover && sprite && hover.t <= duration ? (() => {
    const i = Math.min(sprite.count - 1, Math.floor(hover.t / sprite.interval));
    return { col: i % sprite.cols, row: Math.floor(i / sprite.cols) };
  })() : null;

  const zoomPct = Math.round((duration / view.span) * 100);
  const hoveredHl = hover ? highlights.find((h) => hover.t >= h.start && hover.t <= h.end) : undefined;

  return (
    <div className="flex select-none flex-col gap-1">
      <div className="flex items-center gap-2 px-1">
        <div className="text-[11px] text-muted-foreground">
          {formatTime(view.start)} – {formatTime(view.start + view.span)}
        </div>
        <div className="ml-auto flex items-center gap-1">
          <Tip content="Magnetic snapping (playhead, marks, clip edges)">
            <Button variant={magnet ? "secondary" : "ghost"} size="icon-xs" onClick={() => setMagnet(!magnet)}><Magnet className={cn(magnet && "text-primary")} /></Button>
          </Tip>
          <Tip content="Zoom out" kbd="−"><Button variant="ghost" size="icon-xs" onClick={() => zoom(1.6)}><Minus /></Button></Tip>
          <input
            type="range"
            min={0}
            max={1000}
            value={Math.round((Math.log(duration / view.span) / Math.log(Math.max(1.0001, duration / minSpan))) * 1000)}
            onChange={(e) => {
              const k = Number(e.target.value) / 1000;
              const span = duration / Math.pow(duration / minSpan, k);
              const anchor = clamp(time, view.start, view.start + view.span);
              const rel = (anchor - view.start) / view.span;
              setViewClamped(anchor - rel * span, span);
            }}
            className="h-1 w-28 cursor-pointer accent-[var(--primary)]"
          />
          <Tip content="Zoom in" kbd="+"><Button variant="ghost" size="icon-xs" onClick={() => zoom(1 / 1.6)}><Plus /></Button></Tip>
          <Tip content="Fit whole stream" kbd="\\"><Button variant="ghost" size="icon-xs" onClick={() => setViewClamped(0, duration)}><Maximize2 /></Button></Tip>
          <span className="w-12 text-right font-mono text-[10px] text-muted-foreground tabular-nums">{zoomPct}%</span>
        </div>
      </div>
      <div className="flex">
        <div className="w-16 shrink-0 select-none pr-2 text-right text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
          {LANES.map((l) => (
            <div key={l.id} style={{ height: l.h, marginBottom: GAP }} className="flex items-center justify-end">{l.label}</div>
          ))}
        </div>
        <div ref={wrap} className="relative min-w-0 flex-1">
          <canvas
            ref={canvas}
            style={{ width: "100%", height: TOTAL_H, touchAction: "none" }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerLeave={() => setHover(null)}
            onDoubleClick={(e) => {
              const { x, y } = pos(e);
              const hit = hitClip(x, y);
              if (hit) setViewClamped(hit.clip.start - (hit.clip.end - hit.clip.start) * 0.3, (hit.clip.end - hit.clip.start) * 1.6);
            }}
          />
          {hover && (
            <div
              className="pointer-events-none absolute bottom-full z-20 mb-2 -translate-x-1/2 overflow-hidden rounded-lg border bg-popover shadow-2xl"
              style={{ left: clamp(hover.x, 90, width - 90) }}
            >
              {preview && sprite && (
                <div
                  style={{
                    width: sprite.tile_w,
                    height: tileH,
                    backgroundImage: `url(${sprite.url})`,
                    backgroundPosition: `-${preview.col * sprite.tile_w}px -${preview.row * tileH}px`,
                    backgroundSize: `${sprite.cols * sprite.tile_w}px ${sprite.rows * tileH}px`,
                  }}
                />
              )}
              <div className="px-2 py-1 text-center font-mono text-[10px] tabular-nums">
                {formatTime(hover.t, { ms: view.span < 60 })}
                {hoveredHl && <span className="ml-1 font-sans font-semibold" style={{ color: categoryOf(hoveredHl.category).color }}>· {hoveredHl.category} {Math.round(hoveredHl.score)}</span>}
              </div>
            </div>
          )}
        </div>
      </div>
      {/* overview / scroll bar */}
      {view.span < duration && (
        <div className="ml-16 h-1.5 rounded-full bg-muted">
          <div
            className="h-full cursor-grab rounded-full bg-muted-foreground/40 hover:bg-muted-foreground/60"
            style={{ marginLeft: `${(view.start / duration) * 100}%`, width: `${(view.span / duration) * 100}%` }}
            onPointerDown={(e) => {
              const x0 = e.clientX, s0 = view.start;
              const w = (e.currentTarget.parentElement as HTMLElement).clientWidth;
              const mv = (ev: PointerEvent) => setViewClamped(s0 + ((ev.clientX - x0) / w) * duration, view.span);
              const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
              window.addEventListener("pointermove", mv);
              window.addEventListener("pointerup", up);
            }}
          />
        </div>
      )}
    </div>
  );
});

/** Greedy interval packing: clip id → row index (max 3 rows). */
function clipRows(clips: { id: string; start: number; end: number }[]) {
  const ends: number[] = [];
  const out: Record<string, number> = {};
  for (const c of [...clips].sort((a, b) => a.start - b.start)) {
    let r = ends.findIndex((e) => e <= c.start + 1e-3);
    if (r === -1) r = ends.length < 3 ? ends.length : ends.indexOf(Math.min(...ends));
    ends[r] = c.end;
    out[c.id] = r;
  }
  return out;
}

function round3(v: number) {
  return Math.round(v * 1000) / 1000;
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  r = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
