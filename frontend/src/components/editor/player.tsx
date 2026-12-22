"use client";
import * as React from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Pause, Play, SkipBack, SkipForward, Volume2, VolumeX, ChevronsLeft, ChevronsRight, Repeat } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/tooltip";
import type { Highlight } from "@/lib/api";
import { categoryOf } from "@/lib/categories";
import { cn, formatTime } from "@/lib/utils";

export interface PlayerHandle {
  video: HTMLVideoElement | null;
  seek(t: number): void;
  toggle(): void;
  pause(): void;
  play(): void;
  /** J/K/L shuttle: -1 = J, 0 = K, 1 = L */
  shuttle(dir: -1 | 0 | 1): void;
  step(frames: number): void;
  playRange(start: number, end: number): void;
}

interface Props {
  src: string | null;
  poster?: string | null;
  fps: number;
  duration: number;
  highlight?: Highlight | null;
  onTime: (t: number) => void;
  loopRange?: { start: number; end: number } | null;
}

export const Player = React.forwardRef<PlayerHandle, Props>(function Player({ src, poster, fps, duration, highlight, onTime, loopRange }, ref) {
  const v = React.useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = React.useState(false);
  const [rate, setRate] = React.useState(1); // negative = reverse shuttle
  const [muted, setMuted] = React.useState(false);
  const [t, setT] = React.useState(0);
  const [loop, setLoop] = React.useState(false);
  const range = React.useRef<{ start: number; end: number } | null>(null);
  const reverseTimer = React.useRef<ReturnType<typeof setInterval> | undefined>(undefined);
  const [flash, setFlash] = React.useState<string | null>(null);

  const say = (s: string) => {
    setFlash(s);
    setTimeout(() => setFlash((f) => (f === s ? null : f)), 600);
  };

  const stopReverse = () => {
    clearInterval(reverseTimer.current);
    reverseTimer.current = undefined;
  };

  // smooth time updates while playing
  React.useEffect(() => {
    let raf = 0;
    const tick = () => {
      const el = v.current;
      if (el) {
        const now = el.currentTime;
        setT(now);
        onTime(now);
        const r = range.current ?? (loop ? loopRange ?? null : null);
        if (r && !el.paused && now >= r.end) {
          if (loop && loopRange) el.currentTime = loopRange.start;
          else {
            el.pause();
            range.current = null;
          }
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [onTime, loop, loopRange]);

  const api: PlayerHandle = {
    get video() { return v.current; },
    seek(time) {
      if (v.current) v.current.currentTime = Math.max(0, Math.min(duration || Infinity, time));
    },
    toggle() {
      const el = v.current;
      if (!el) return;
      stopReverse();
      if (el.paused) { el.playbackRate = 1; setRate(1); el.play().catch(() => {}); }
      else el.pause();
    },
    pause() { stopReverse(); v.current?.pause(); setRate(1); },
    play() { stopReverse(); v.current?.play().catch(() => {}); },
    shuttle(dir) {
      const el = v.current;
      if (!el) return;
      if (dir === 0) { api.pause(); say("❚❚"); return; }
      const next = dir === 1 ? (rate > 0 && !el.paused ? Math.min(8, rate * 2) : 1) : rate < 0 ? Math.max(-8, rate * 2) : -1;
      setRate(next);
      if (next > 0) {
        stopReverse();
        el.playbackRate = next;
        el.play().catch(() => {});
        say(`▶ ${next}×`);
      } else {
        el.pause();
        stopReverse();
        const stepS = 1 / 15;
        reverseTimer.current = setInterval(() => {
          if (!v.current) return;
          v.current.currentTime = Math.max(0, v.current.currentTime + next * stepS);
          if (v.current.currentTime <= 0) stopReverse();
        }, stepS * 1000);
        say(`◀ ${-next}×`);
      }
    },
    step(frames) {
      const el = v.current;
      if (!el) return;
      api.pause();
      el.currentTime = Math.max(0, Math.round((el.currentTime + frames / fps) * fps) / fps);
    },
    playRange(start, end) {
      const el = v.current;
      if (!el) return;
      stopReverse();
      range.current = { start, end };
      el.currentTime = start;
      el.playbackRate = 1;
      setRate(1);
      el.play().catch(() => {});
    },
  };
  React.useImperativeHandle(ref, () => api);
  React.useEffect(() => stopReverse, []);

  const inHl = highlight && t >= highlight.start && t <= highlight.end ? highlight : null;

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl border bg-black">
      <div className="group relative min-h-0 flex-1" onClick={() => api.toggle()}>
        {src ? (
          <video
            ref={v}
            src={src}
            poster={poster ?? undefined}
            className="absolute inset-0 size-full object-contain"
            preload="auto"
            playsInline
            muted={muted}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
          />
        ) : (
          <div className="absolute inset-0 grid place-items-center text-sm text-white/50">No preview available yet</div>
        )}
        <AnimatePresence>
          {inHl && (
            <motion.div
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className="pointer-events-none absolute left-3 top-3 max-w-[70%] rounded-lg bg-black/60 px-2.5 py-1.5 text-xs text-white backdrop-blur"
            >
              <span className="font-semibold" style={{ color: categoryOf(inHl.category).color }}>
                {categoryOf(inHl.category).emoji} {inHl.category} · {Math.round(inHl.score)}
              </span>
              <span className="ml-1.5 text-white/80">{inHl.reason}</span>
            </motion.div>
          )}
          {flash && (
            <motion.div
              key={flash}
              initial={{ opacity: 0, scale: 0.8 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0 }}
              className="pointer-events-none absolute inset-0 m-auto grid size-20 place-items-center rounded-full bg-black/50 font-mono text-lg font-bold text-white backdrop-blur"
            >
              {flash}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <div className="flex items-center gap-1 border-t border-white/10 bg-zinc-950 px-2 py-1.5 text-white">
        <Tip content="Back 5s" kbd="⇧←"><Button size="icon-xs" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => api.seek(t - 5)}><SkipBack /></Button></Tip>
        <Tip content="Previous frame" kbd="←"><Button size="icon-xs" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => api.step(-1)}><ChevronsLeft /></Button></Tip>
        <Tip content={playing ? "Pause" : "Play"} kbd="Space">
          <Button size="icon-sm" className="rounded-full bg-white text-black hover:bg-white/90" onClick={() => api.toggle()}>
            {playing ? <Pause className="fill-current" /> : <Play className="ml-0.5 fill-current" />}
          </Button>
        </Tip>
        <Tip content="Next frame" kbd="→"><Button size="icon-xs" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => api.step(1)}><ChevronsRight /></Button></Tip>
        <Tip content="Forward 5s" kbd="⇧→"><Button size="icon-xs" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => api.seek(t + 5)}><SkipForward /></Button></Tip>
        <div className="ml-2 font-mono text-xs tabular-nums">
          <span>{formatTime(t, { ms: true })}</span>
          <span className="text-white/40"> / {formatTime(duration)}</span>
        </div>
        {rate !== 1 && <span className="ml-2 rounded bg-white/10 px-1.5 font-mono text-[10px]">{rate}×</span>}
        <div className="ml-auto flex items-center gap-1">
          {loopRange && (
            <Tip content="Loop selected clip">
              <Button size="icon-xs" variant="ghost" className={cn("text-white hover:bg-white/10 hover:text-white", loop && "text-primary")} onClick={() => setLoop(!loop)}><Repeat /></Button>
            </Tip>
          )}
          <Button size="icon-xs" variant="ghost" className="text-white hover:bg-white/10 hover:text-white" onClick={() => setMuted(!muted)}>{muted ? <VolumeX /> : <Volume2 />}</Button>
        </div>
      </div>
    </div>
  );
});
