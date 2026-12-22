"use client";
import * as React from "react";
import Link from "next/link";
import { RectangleVertical, RectangleHorizontal, Square, ScanFace, LayoutPanelTop, Columns2, Droplets, Maximize, Crop, Music, Image as ImageIcon, Film } from "lucide-react";
import { Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Segmented } from "@/components/ui/segmented";
import type { Asset, CaptionStyle, Preset } from "@/lib/api";
import { cn } from "@/lib/utils";

export const LAYOUT_META: Record<Preset["layout"], { label: string; icon: React.ComponentType<{ className?: string }>; hint: string }> = {
  auto_reframe: { label: "Auto reframe", icon: ScanFace, hint: "Face-tracked crop that follows the streamer" },
  facecam_top: { label: "Facecam + game", icon: LayoutPanelTop, hint: "Facecam on top, gameplay below" },
  split: { label: "Split screen", icon: Columns2, hint: "Two halves of the frame stacked" },
  blur_fill: { label: "Blurred fill", icon: Droplets, hint: "Full frame over a blurred background" },
  fit: { label: "Fit", icon: Maximize, hint: "Letterboxed, nothing cropped" },
  center_crop: { label: "Center crop", icon: Crop, hint: "Static center crop" },
};

export function deepMerge<T>(base: T, patch: Partial<T>): T {
  const out = { ...base } as Record<string, unknown>;
  for (const [k, v] of Object.entries(patch as object)) {
    const b = (base as Record<string, unknown>)[k];
    out[k] = v && typeof v === "object" && !Array.isArray(v) && b && typeof b === "object" ? { ...(b as object), ...(v as object) } : v;
  }
  return out as T;
}

function Row({ label, children, className }: { label: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <Label>{label}</Label>
      {children}
    </div>
  );
}

export function AspectPicker({ value, onChange }: { value: Preset["aspect"]; onChange: (v: Preset["aspect"]) => void }) {
  return (
    <Segmented
      id="aspect"
      className="w-full"
      value={value}
      onChange={onChange}
      options={[
        { value: "9:16", label: "9:16", icon: <RectangleVertical /> },
        { value: "1:1", label: "1:1", icon: <Square /> },
        { value: "16:9", label: "16:9", icon: <RectangleHorizontal /> },
      ]}
    />
  );
}

export function LayoutPicker({ value, onChange, aspect }: { value: Preset["layout"]; onChange: (v: Preset["layout"]) => void; aspect: Preset["aspect"] }) {
  const options = (Object.keys(LAYOUT_META) as Preset["layout"][]).filter((l) => aspect !== "16:9" || ["fit", "blur_fill", "center_crop", "auto_reframe"].includes(l));
  return (
    <div className="grid grid-cols-3 gap-1.5">
      {options.map((l) => {
        const m = LAYOUT_META[l];
        return (
          <button
            key={l}
            type="button"
            title={m.hint}
            onClick={() => onChange(l)}
            className={cn(
              "flex flex-col items-center gap-1 rounded-lg border px-1 py-2 text-[11px] transition-colors",
              value === l ? "border-primary bg-primary/10 text-foreground" : "text-muted-foreground hover:border-primary/40 hover:text-foreground",
            )}
          >
            <m.icon className="size-4" />
            {m.label}
          </button>
        );
      })}
    </div>
  );
}

export function CaptionStylePicker({ styles, value, onChange }: { styles: CaptionStyle[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="grid grid-cols-3 gap-1.5">
      {styles.map((s) => {
        const accent = `#${s.accent ?? s.primary}`;
        return (
          <button
            key={s.id}
            type="button"
            onClick={() => onChange(s.id)}
            className={cn(
              "flex h-14 flex-col items-center justify-center gap-0.5 rounded-lg border bg-zinc-900 px-1 transition-all",
              value === s.id ? "border-primary ring-2 ring-primary/30" : "hover:border-primary/40",
            )}
          >
            <span
              className="text-[13px] font-black leading-none"
              style={{
                color: `#${s.primary}`,
                textTransform: s.upper ? "uppercase" : "none",
                WebkitTextStroke: s.outline > 0.004 ? `1px #${s.outline_c}` : undefined,
                textShadow: s.blur ? `0 0 8px #${s.outline_c}` : "0 1px 2px rgba(0,0,0,.6)",
                background: s.box ? `#${s.outline_c}` : undefined,
                padding: s.box ? "1px 4px" : undefined,
              }}
            >
              wow <span style={{ color: accent }}>{s.upper ? "NOW" : "now"}</span>
            </span>
            <span className="text-[10px] text-zinc-400">{s.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function AssetSelect({ assets, kind, value, onChange, none = "None" }: { assets: Asset[]; kind: Asset["kind"]; value: string | null; onChange: (v: string | null) => void; none?: string }) {
  const list = assets.filter((a) => a.kind === kind);
  return (
    <Select
      value={value ?? "none"}
      onValueChange={(v) => onChange(v === "none" ? null : v)}
      options={[{ value: "none", label: list.length ? none : `${none} — upload in Brand kit` }, ...list.map((a) => ({ value: a.id, label: a.name }))]}
    />
  );
}

/** Full export settings: format, layout, captions, branding, audio. */
export function PresetEditor({ preset, onChange, styles, assets, compact }: {
  preset: Preset; onChange: (p: Preset) => void; styles: CaptionStyle[]; assets: Asset[]; compact?: boolean;
}) {
  const set = (patch: Partial<Preset>) => onChange(deepMerge(preset, patch));
  return (
    <div className="space-y-5">
      <section className="space-y-3">
        <Row label="Format"><AspectPicker value={preset.aspect} onChange={(aspect) => set({ aspect, layout: aspect === "16:9" && !["fit", "blur_fill", "center_crop", "auto_reframe"].includes(preset.layout) ? "fit" : preset.layout })} /></Row>
        <Row label="Layout"><LayoutPicker value={preset.layout} aspect={preset.aspect} onChange={(layout) => set({ layout })} /></Row>
        <Row label="Quality">
          <Segmented id={`q-${compact ? "c" : "f"}`} className="w-full" value={preset.quality} onChange={(quality) => set({ quality })}
            options={[{ value: "high", label: "1080p · final" }, { value: "draft", label: "720p · fast draft" }]} />
        </Row>
      </section>

      <section className="space-y-3 border-t pt-4">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold">Animated captions</span>
          <Switch checked={preset.captions.enabled} onCheckedChange={(enabled) => set({ captions: { ...preset.captions, enabled } })} />
        </div>
        {preset.captions.enabled && (
          <>
            <CaptionStylePicker styles={styles} value={preset.captions.style} onChange={(style) => set({ captions: { ...preset.captions, style } })} />
            <div className="grid grid-cols-2 gap-3">
              <Row label="Position">
                <Select value={preset.captions.position} onValueChange={(v) => set({ captions: { ...preset.captions, position: v as Preset["captions"]["position"] } })}
                  options={[{ value: "bottom", label: "Bottom" }, { value: "middle", label: "Middle" }, { value: "top", label: "Top" }]} />
              </Row>
              <Row label="Highlight colour">
                <div className="flex h-9 items-center gap-2 rounded-md border px-2">
                  <input type="color" value={`#${(preset.captions.accent ?? styles.find((s) => s.id === preset.captions.style)?.accent ?? "FFE600").replace("#", "")}`}
                    onChange={(e) => set({ captions: { ...preset.captions, accent: e.target.value.replace("#", "").toUpperCase() } })}
                    className="size-6 cursor-pointer rounded border-0 bg-transparent" />
                  <button className="text-[11px] text-muted-foreground hover:text-foreground" onClick={() => set({ captions: { ...preset.captions, accent: null as unknown as string } })}>reset</button>
                </div>
              </Row>
            </div>
          </>
        )}
      </section>

      {!compact && (
        <>
          <section className="space-y-3 border-t pt-4">
            <div className="flex items-center gap-2 text-sm font-semibold"><ImageIcon className="size-4 text-primary" /> Branding</div>
            <Row label="Watermark / logo"><AssetSelect assets={assets} kind="logo" value={preset.watermark.asset_id} onChange={(asset_id) => set({ watermark: { ...preset.watermark, asset_id } })} /></Row>
            {preset.watermark.asset_id && (
              <div className="grid grid-cols-2 gap-3">
                <Row label="Corner">
                  <Select value={preset.watermark.position} onValueChange={(position) => set({ watermark: { ...preset.watermark, position } })}
                    options={["top-right", "top-left", "bottom-right", "bottom-left"].map((v) => ({ value: v, label: v.replace("-", " ") }))} />
                </Row>
                <Row label={`Size · opacity ${Math.round(preset.watermark.opacity * 100)}%`}>
                  <div className="space-y-2 pt-1">
                    <Slider min={0.06} max={0.35} step={0.01} value={[preset.watermark.scale]} onValueChange={([scale]) => set({ watermark: { ...preset.watermark, scale } })} />
                    <Slider min={0.2} max={1} step={0.05} value={[preset.watermark.opacity]} onValueChange={([opacity]) => set({ watermark: { ...preset.watermark, opacity } })} />
                  </div>
                </Row>
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <Row label={<span className="flex items-center gap-1"><Film className="size-3" /> Intro</span>}><AssetSelect assets={assets} kind="intro" value={preset.intro_asset_id} onChange={(intro_asset_id) => set({ intro_asset_id })} /></Row>
              <Row label={<span className="flex items-center gap-1"><Film className="size-3" /> Outro</span>}><AssetSelect assets={assets} kind="outro" value={preset.outro_asset_id} onChange={(outro_asset_id) => set({ outro_asset_id })} /></Row>
            </div>
          </section>

          <section className="space-y-3 border-t pt-4">
            <div className="flex items-center gap-2 text-sm font-semibold"><Music className="size-4 text-primary" /> Audio</div>
            <Row label="Background music"><AssetSelect assets={assets} kind="music" value={preset.music.asset_id} onChange={(asset_id) => set({ music: { ...preset.music, asset_id } })} /></Row>
            {preset.music.asset_id && (
              <>
                <Row label={`Music volume ${Math.round(preset.music.volume * 100)}%`}>
                  <Slider min={0.02} max={0.8} step={0.01} value={[preset.music.volume]} onValueChange={([volume]) => set({ music: { ...preset.music, volume } })} />
                </Row>
                <label className="flex items-center justify-between text-sm">
                  <span>Auto-duck under speech</span>
                  <Switch checked={preset.music.duck} onCheckedChange={(duck) => set({ music: { ...preset.music, duck } })} />
                </label>
              </>
            )}
            <label className="flex items-center justify-between text-sm">
              <span>Normalize loudness <span className="text-muted-foreground">({preset.loudness.target} LUFS)</span></span>
              <Switch checked={preset.loudness.enabled} onCheckedChange={(enabled) => set({ loudness: { ...preset.loudness, enabled } })} />
            </label>
            {!assets.length && <div className="text-[11px] text-muted-foreground">Upload logos, intros and music in the <Link href="/assets" className="text-primary hover:underline">Brand kit</Link>.</div>}
          </section>
        </>
      )}
    </div>
  );
}
