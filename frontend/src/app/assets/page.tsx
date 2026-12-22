"use client";
import * as React from "react";
import { motion } from "framer-motion";
import { toast } from "sonner";
import { Film, Image as ImageIcon, Loader2, Music, Trash2, Upload, Clapperboard } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/common";
import { api, type Asset } from "@/lib/api";
import { cn, timeAgo } from "@/lib/utils";

const KINDS: { kind: Asset["kind"]; title: string; hint: string; accept: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { kind: "logo", title: "Logos & watermarks", hint: "PNG with transparency works best", accept: ".png,.jpg,.jpeg,.webp", icon: ImageIcon },
  { kind: "music", title: "Background music", hint: "Auto-ducked under speech on export", accept: ".mp3,.wav,.m4a,.aac,.ogg,.flac", icon: Music },
  { kind: "intro", title: "Intros", hint: "Short video, or an image shown for 2.5s", accept: ".mp4,.mov,.webm,.mkv,.png,.jpg", icon: Clapperboard },
  { kind: "outro", title: "Outros", hint: "End card: subscribe, socials…", accept: ".mp4,.mov,.webm,.mkv,.png,.jpg", icon: Film },
];

function AssetPreview({ a }: { a: Asset }) {
  if (a.kind === "logo" || /\.(png|jpe?g|webp)$/i.test(a.url))
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={a.url} alt="" className="size-full object-contain p-2" />;
  if (a.kind === "music") return <audio src={a.url} controls className="w-full px-2" />;
  return <video src={a.url} muted loop playsInline onMouseEnter={(e) => e.currentTarget.play()} onMouseLeave={(e) => e.currentTarget.pause()} className="size-full object-cover" />;
}

export default function AssetsPage() {
  const [assets, setAssets] = React.useState<Asset[] | null>(null);
  const [uploading, setUploading] = React.useState<string | null>(null);
  const [drag, setDrag] = React.useState<string | null>(null);
  const load = React.useCallback(() => api.assets().then(setAssets).catch(() => setAssets([])), []);
  React.useEffect(() => { load(); }, [load]);

  const upload = async (kind: Asset["kind"], files: FileList | File[]) => {
    for (const f of Array.from(files)) {
      setUploading(kind);
      try {
        const fd = new FormData();
        fd.append("kind", kind);
        fd.append("file", f);
        await api.post("/api/assets", fd);
        toast.success(`${f.name} added`);
      } catch (e) {
        toast.error((e as Error).message);
      }
    }
    setUploading(null);
    load();
  };

  return (
    <div className="mx-auto max-w-6xl space-y-8 p-6 lg:p-8">
      <PageHeader title="Brand kit" description="Logos, music, intros and outros you can drop onto any clip in Clip Studio." />
      {KINDS.map(({ kind, title, hint, accept, icon: Icon }) => {
        const list = (assets ?? []).filter((a) => a.kind === kind);
        return (
          <section key={kind} className="space-y-3">
            <div className="flex items-center gap-2">
              <Icon className="size-4 text-primary" />
              <h2 className="font-semibold">{title}</h2>
              <span className="text-xs text-muted-foreground">{hint}</span>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              <label
                onDragOver={(e) => { e.preventDefault(); setDrag(kind); }}
                onDragLeave={() => setDrag(null)}
                onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setDrag(null); upload(kind, e.dataTransfer.files); }}
                className={cn("flex aspect-video cursor-pointer flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed text-xs text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground",
                  drag === kind && "border-primary bg-primary/10")}
              >
                <input type="file" hidden multiple accept={accept} onChange={(e) => e.target.files && upload(kind, e.target.files)} />
                {uploading === kind ? <Loader2 className="size-5 animate-spin text-primary" /> : <Upload className="size-5" />}
                Drop or click to add
              </label>
              {!assets && <Skeleton className="aspect-video rounded-xl" />}
              {list.map((a, i) => (
                <motion.div key={a.id} initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: i * 0.03 }}
                  className="group relative overflow-hidden rounded-xl border bg-card">
                  <div className="grid aspect-video place-items-center bg-[repeating-conic-gradient(var(--muted)_0%_25%,transparent_0%_50%)] bg-[length:16px_16px]">
                    <AssetPreview a={a} />
                  </div>
                  <div className="flex items-center gap-1 border-t px-2 py-1.5">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-medium">{a.name}</div>
                      <div className="text-[10px] text-muted-foreground">{timeAgo(a.created_at)}</div>
                    </div>
                    <Button size="icon-xs" variant="ghost" className="opacity-0 group-hover:opacity-100" onClick={async () => { await api.del(`/api/assets/${a.id}`); load(); }}><Trash2 /></Button>
                  </div>
                </motion.div>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
