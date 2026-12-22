"use client";
import * as React from "react";
import Link from "next/link";
import { toast } from "sonner";
import { Download, Loader2 } from "lucide-react";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Segmented } from "@/components/ui/segmented";
import { PresetEditor } from "@/components/preset-editor";
import { loadLastPreset } from "@/components/studio/studio";
import { api, type Asset, type Preset, type Project, type SystemInfo } from "@/lib/api";

export function BatchExportDialog({ project, children }: { project: Project; children: React.ReactNode }) {
  const [open, setOpen] = React.useState(false);
  const [sys, setSys] = React.useState<SystemInfo | null>(null);
  const [assets, setAssets] = React.useState<Asset[]>([]);
  const [preset, setPreset] = React.useState<Preset | null>(null);
  const [n, setN] = React.useState(5);
  const [source, setSource] = React.useState<"highlights" | "clips" | "favorites">("highlights");
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (!open || sys) return;
    api.system().then((s) => { setSys(s); setPreset((p) => p ?? loadLastPreset(s.default_preset)); });
    api.assets().then(setAssets).catch(() => {});
  }, [open, sys]);

  const available = source === "highlights" ? (project.highlights ?? []).filter((h) => h.status !== "rejected").length
    : source === "clips" ? (project.clips ?? []).length : (project.clips ?? []).filter((c) => c.favorite).length;

  const go = async () => {
    if (!preset) return;
    setBusy(true);
    try {
      const r = await api.post<{ exports: unknown[] }>("/api/exports/batch", { project_id: project.id, top_n: n, source, preset });
      toast.success(`${r.exports.length} clips queued for export`, {
        description: "You'll get a zip when they're done.",
        action: { label: "Open queue", onClick: () => (window.location.href = "/exports") },
      });
      setOpen(false);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent title="Batch export" description="Render the best moments in one go and download them as a zip." className="max-w-lg">
        {!preset || !sys ? (
          <div className="grid h-40 place-items-center"><Loader2 className="size-5 animate-spin" /></div>
        ) : (
          <div className="space-y-5">
            <div className="space-y-1.5">
              <Label>Source</Label>
              <Segmented id="batch-src" className="w-full" value={source} onChange={setSource}
                options={[{ value: "highlights", label: "Top AI picks" }, { value: "clips", label: "My clips" }, { value: "favorites", label: "Favorites" }]} />
            </div>
            <div className="space-y-2">
              <div className="flex justify-between text-xs"><span className="text-muted-foreground">How many</span><span className="font-mono">{Math.min(n, available)} of {available}</span></div>
              <Slider min={1} max={Math.max(1, Math.min(30, available))} step={1} value={[Math.min(n, Math.max(1, available))]} onValueChange={([v]) => setN(v)} />
            </div>
            <PresetEditor preset={preset} onChange={setPreset} styles={sys.caption_styles} assets={assets} compact />
            <div className="text-[11px] text-muted-foreground">Logo, music and intro/outro come from your last <Link className="text-primary hover:underline" href={`/projects/${project.id}/studio`}>Clip Studio</Link> export.</div>
            <Button className="w-full" variant="glow" disabled={busy || !available} onClick={go}>
              {busy ? <Loader2 className="animate-spin" /> : <Download />} Export {Math.min(n, available)} clips
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
