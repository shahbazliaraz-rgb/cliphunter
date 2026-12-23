"use client";
/**
 * Live Clip Studio preview: the source video is drawn into a canvas with the chosen layout
 * (face-tracked reframe, facecam split, blurred fill…) and captions are rendered as an animated
 * DOM overlay using the same pagination rules and style metrics as the server-side renderer.
 */
import * as React from "react";
import { Pause, Play, Repeat, ScanFace } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CaptionStyle, Preset } from "@/lib/api";
import { cn, formatTime } from "@/lib/utils";

export interface CapWord { i: number; start: number; end: number; text: string; override?: string | null }

export interface Framing { facecam: [number, number, number, number] | null; path: [number, number][]; crop_frac: number; faces: number }

const DIMS: Record<Preset["aspect"], [number, number]> = { "9:16": [9, 16], "1:1": [1, 1], "16:9": [16, 9] };

function paginate(words: CapWord[], perPage: number, maxChars = 28) {
  const pages: CapWord[][] = [];
  let cur: CapWord[] = [];
  words.forEach((w, i) => {
    cur.push(w);
    const nxt = words[i + 1];
    const chars = cur.reduce((a, x) => a + x.text.length + 1, 0);
    if (cur.length >= perPage || chars >= maxChars || /[.!?,…]$/.test(w.text) || !nxt || nxt.start - w.end > 0.6) {
      pages.push(cur);
      cur = [];
    }
  });
  return pages;
}

function pathAt(path: [number, number][], t: number) {
  if (!path.length) return 0.5;
  if (t <= path[0][0]) return path[0][1];
  for (let i = 1; i < path.length; i++) {
    if (t <= path[i][0]) {
      const [t0, x0] = path[i - 1], [t1, x1] = path[i];
      return x0 + ((x1 - x0) * (t - t0)) / Math.max(1e-6, t1 - t0);
    }
  }
  return path[path.length - 1][1];
}

export function StudioPreview({ src, start, end, preset, style, words, framing, watermarkUrl, height = 560 }: {
  src: string; start: number; end: number; preset: Preset; style: CaptionStyle | undefined; words: CapWord[];
  framing: Framing | null; watermarkUrl: string | null; height?: number;
}) {
  const video = React.useRef<HTMLVideoElement>(null);
  const canvas = React.useRef<HTMLCanvasElement>(null);
  const [t, setT] = React.useState(0); // relative to clip start
  const [playing, setPlaying] = React.useState(false);
  const [loop, setLoop] = React.useState(true);
  const [aw, ah] = DIMS[preset.aspect];
  const wantH = preset.aspect === "16:9" ? height * 0.56 : height;
  const W = Math.round(Math.min((wantH * aw) / ah, window.innerWidth - 48)); // never wider than a phone screen
  const H = Math.round((W * ah) / aw);
  const dur = end - start;

  React.useEffect(() => {
    const v = video.current;
    if (v) v.currentTime = start;
  }, [start, src]);

  // render loop
  React.useEffect(() => {
    let raf = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const v = video.current, c = canvas.current;
      if (!v || !c || v.readyState < 2) return;
      if (v.currentTime >= end) {
        if (loop) v.currentTime = start;
        else v.pause();
      }
      if (v.currentTime < start - 0.5) v.currentTime = start;
      const rel = Math.max(0, v.currentTime - start);
      setT(rel);
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      if (c.width !== Math.round(W * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
      const ctx = c.getContext("2d")!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const sw = v.videoWidth, sh = v.videoHeight;
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, W, H);
      const cover = (sx: number, sy: number, sW: number, sH: number, dx: number, dy: number, dW: number, dH: number, cxFrac = 0.5, cyFrac = 0.5) => {
        const scale = Math.max(dW / sW, dH / sH);
        const cw = dW / scale, ch = dH / scale;
        const x = Math.min(Math.max(sx + cxFrac * sW - cw / 2, sx), sx + sW - cw);
        const y = Math.min(Math.max(sy + cyFrac * sH - ch / 2, sy), sy + sH - ch);
        ctx.drawImage(v, x, y, cw, ch, dx, dy, dW, dH);
      };
      const contain = (dx: number, dy: number, dW: number, dH: number) => {
        const scale = Math.min(dW / sw, dH / sh);
        const w = sw * scale, h = sh * scale;
        ctx.drawImage(v, 0, 0, sw, sh, dx + (dW - w) / 2, dy + (dH - h) / 2, w, h);
      };
      const layout = preset.layout;
      if (layout === "fit") contain(0, 0, W, H);
      else if (layout === "blur_fill") {
        ctx.filter = "blur(18px) brightness(0.6)";
        cover(0, 0, sw, sh, -20, -20, W + 40, H + 40);
        ctx.filter = "none";
        contain(0, 0, W, H);
      } else if (layout === "center_crop") cover(0, 0, sw, sh, 0, 0, W, H);
      else if (layout === "auto_reframe") cover(0, 0, sw, sh, 0, 0, W, H, framing ? pathAt(framing.path, rel) : 0.5);
      else if (layout === "facecam_top" || layout === "split") {
        const topH = layout === "facecam_top" ? Math.round(H * 0.4) : Math.round(H / 2);
        if (layout === "facecam_top") {
          const r = preset.facecam.region ?? framing?.facecam ?? [0, 0, 0.3, 0.35];
          cover(r[0] * sw, r[1] * sh, r[2] * sw, r[3] * sh, 0, 0, W, topH);
          cover(0, 0, sw, sh, 0, topH, W, H - topH);
        } else {
          cover(0, 0, sw / 2, sh, 0, 0, W, topH);
          cover(sw / 2, 0, sw / 2, sh, 0, topH, W, H - topH);
        }
        ctx.fillStyle = "rgba(0,0,0,0.6)";
        ctx.fillRect(0, topH - 1, W, 2);
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [W, H, preset.layout, preset.facecam.region, framing, start, end, loop]);

  // captions
  const pages = React.useMemo(() => paginate(words.filter((w) => (w.override ?? w.text).trim() !== "").map((w) => ({ ...w, text: w.override ?? w.text })), style?.words ?? 3), [words, style?.words]);
  const page = pages.find((p, i) => t >= p[0].start - 0.05 && t <= Math.min(p[p.length - 1].end + 0.5, pages[i + 1]?.[0].start ?? Infinity));
  const vertical = H > W;
  const base = vertical ? W : H;
  const fontPx = style ? base * style.size * (vertical ? 1.25 : 1) : 0;
  const accent = `#${(preset.captions.accent || style?.accent || style?.primary || "FFFFFF").replace("#", "")}`;
  const posY = preset.captions.position === "top" ? "8%" : preset.captions.position === "middle" ? "50%" : vertical ? "22%" : "8%";

  const toggle = () => {
    const v = video.current;
    if (!v) return;
    if (v.paused) { if (v.currentTime >= end - 0.05) v.currentTime = start; v.play(); } else v.pause();
  };

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative overflow-hidden rounded-2xl bg-black shadow-2xl ring-1 ring-white/10" style={{ width: W, height: H }} onClick={toggle}>
        <video ref={video} src={src} preload="auto" playsInline className="hidden" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} />
        <canvas ref={canvas} style={{ width: W, height: H }} />
        {preset.captions.enabled && style && page && (
          <div
            className="pointer-events-none absolute inset-x-[6%] flex flex-wrap justify-center text-center"
            style={{
              [preset.captions.position === "top" ? "top" : preset.captions.position === "middle" ? "top" : "bottom"]: posY,
              transform: preset.captions.position === "middle" ? "translateY(-50%)" : undefined,
              fontFamily: "var(--font-inter), Inter, sans-serif",
              fontWeight: 900,
              fontSize: fontPx,
              lineHeight: 1.12,
              gap: `0 ${fontPx * 0.28}px`,
            }}
          >
            {page.map((w) => {
              const active = t >= w.start && t < w.end + 0.02;
              const spoken = t >= w.start;
              const color = style.karaoke ? (spoken ? accent : `#${style.primary}`) : active && style.accent ? accent : `#${style.primary}`;
              return (
                <span
                  key={w.i}
                  style={{
                    color,
                    textTransform: style.upper ? "uppercase" : "none",
                    WebkitTextStroke: style.outline && !style.box ? `${Math.max(1, base * style.outline * 1.6)}px #${style.outline_c}` : undefined,
                    paintOrder: "stroke fill",
                    textShadow: style.blur ? `0 0 ${style.blur * 2}px #${style.outline_c}, 0 0 ${style.blur * 4}px #${style.outline_c}` : style.shadow ? `0 ${base * style.shadow}px ${base * style.shadow * 2}px rgba(0,0,0,.8)` : undefined,
                    background: style.box ? `#${style.outline_c}` : undefined,
                    padding: style.box ? `0 ${fontPx * 0.15}px` : undefined,
                    // long words pop less, otherwise they grow over their neighbours
                    transform: style.pop && active ? `scale(${1 + Math.min(0.12, 0.4 / Math.max(1, w.text.length))})` : "scale(1)",
                    transition: "transform 90ms ease-out, color 60ms",
                    display: "inline-block",
                  }}
                >
                  {w.text}
                </span>
              );
            })}
          </div>
        )}
        {watermarkUrl && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={watermarkUrl}
            alt=""
            className="pointer-events-none absolute"
            style={{
              width: W * preset.watermark.scale,
              opacity: preset.watermark.opacity,
              [preset.watermark.position.startsWith("top") ? "top" : "bottom"]: H * 0.03,
              [preset.watermark.position.endsWith("left") ? "left" : "right"]: W * 0.04,
            }}
          />
        )}
        {preset.layout === "auto_reframe" && framing && (
          <div className="pointer-events-none absolute left-2 top-2 flex items-center gap-1 rounded-full bg-black/50 px-2 py-0.5 text-[10px] text-white backdrop-blur">
            <ScanFace className="size-3" /> {framing.faces ? "tracking face" : "no face found · centered"}
          </div>
        )}
        {!playing && (
          <div className="absolute inset-0 grid place-items-center">
            <div className="grid size-14 place-items-center rounded-full bg-black/50 text-white backdrop-blur"><Play className="ml-1 size-6 fill-current" /></div>
          </div>
        )}
      </div>
      <div className="flex w-full max-w-md items-center gap-2">
        <Button size="icon-sm" variant="secondary" onClick={toggle}>{playing ? <Pause /> : <Play />}</Button>
        <input
          type="range"
          min={0}
          max={dur}
          step={0.01}
          value={t}
          onChange={(e) => { const v = video.current; if (v) v.currentTime = start + Number(e.target.value); }}
          className="h-1 flex-1 cursor-pointer accent-[var(--primary)]"
        />
        <span className="font-mono text-xs text-muted-foreground tabular-nums">{formatTime(t)} / {formatTime(dur)}</span>
        <Button size="icon-sm" variant="ghost" onClick={() => setLoop(!loop)}><Repeat className={cn(loop && "text-primary")} /></Button>
      </div>
    </div>
  );
}
