"use client";
import * as React from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, Download, FileArchive, Loader2, RotateCcw, Trash2, Clock, Cpu, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Segmented } from "@/components/ui/segmented";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState, PageHeader } from "@/components/common";
import { api, type Batch, type ExportItem } from "@/lib/api";
import { useLiveEvents } from "@/lib/events";
import { cn, formatBytes, timeAgo } from "@/lib/utils";

type F = "all" | "active" | "done" | "failed";

export default function ExportsPage() {
  const [items, setItems] = React.useState<ExportItem[] | null>(null);
  const [batches, setBatches] = React.useState<Batch[]>([]);
  const [filter, setFilter] = React.useState<F>("all");
  const [playing, setPlaying] = React.useState<ExportItem | null>(null);

  const load = React.useCallback(() => {
    api.exports().then(setItems).catch(() => setItems([]));
    api.batches().then(setBatches).catch(() => {});
  }, []);
  React.useEffect(load, [load]);
  useLiveEvents((e) => {
    if (e.event === "export.progress") {
      setItems((xs) => {
        if (!xs || !xs.some((x) => x.id === e.export_id) || e.status === "done" || e.status === "failed") {
          setTimeout(load, 50);
          return xs;
        }
        return xs.map((x) => (x.id === e.export_id ? { ...x, status: e.status, progress: e.progress ?? x.progress, stage: e.stage ?? x.stage } : x));
      });
    }
    if (e.event.startsWith("batch.")) load();
  });

  const shown = (items ?? []).filter((x) =>
    filter === "all" ? true : filter === "active" ? x.status === "queued" || x.status === "running" : x.status === filter);
  const active = (items ?? []).filter((x) => x.status === "queued" || x.status === "running").length;
  const totalSize = (items ?? []).filter((x) => x.status === "done").reduce((a, x) => a + x.size_bytes, 0);

  const retry = async (x: ExportItem) => {
    try { await api.post(`/api/exports/${x.id}/retry`); load(); } catch (e) { toast.error((e as Error).message); }
  };
  const remove = async (x: ExportItem) => {
    await api.del(`/api/exports/${x.id}`);
    setItems((xs) => xs?.filter((y) => y.id !== x.id) ?? xs);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6 lg:p-8">
      <PageHeader title="Exports" description={items ? `${items.length} renders · ${formatBytes(totalSize)} ready${active ? ` · ${active} in progress` : ""}` : "Loading…"}>
        <Segmented id="ex-filter" value={filter} onChange={setFilter}
          options={[{ value: "all", label: "All" }, { value: "active", label: `Active${active ? ` ${active}` : ""}` }, { value: "done", label: "Done" }, { value: "failed", label: "Failed" }]} />
      </PageHeader>

      {batches.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {batches.slice(0, 6).map((b) => (
            <motion.div key={b.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="flex items-center gap-3 rounded-xl border bg-card p-3">
              <div className={cn("grid size-10 place-items-center rounded-lg", b.status === "running" ? "bg-primary/10 text-primary" : b.status === "failed" ? "bg-destructive/10 text-destructive" : "bg-success/10 text-success")}>
                {b.status === "running" ? <Loader2 className="size-5 animate-spin" /> : <FileArchive className="size-5" />}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{b.name}</div>
                <div className="text-xs text-muted-foreground">{b.status === "running" ? "rendering…" : b.status} · {timeAgo(b.created_at)}</div>
              </div>
              {b.zip_url && <Button asChild size="sm" variant="outline"><a href={b.zip_url} download><Download /> ZIP</a></Button>}
            </motion.div>
          ))}
        </div>
      )}

      {!items ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20 rounded-xl" />)}</div>
      ) : shown.length === 0 ? (
        <EmptyState icon={Download} title={items.length ? "Nothing here" : "No exports yet"} description={items.length ? "No exports match this filter." : "Open a clip in Clip Studio and hit Export, or batch-export the top moments from the editor."}>
          {!items.length && <Button asChild variant="outline"><Link href="/library">Go to library</Link></Button>}
        </EmptyState>
      ) : (
        <div className="space-y-2">
          <AnimatePresence initial={false}>
            {shown.map((x) => {
              const running = x.status === "running" || x.status === "queued";
              return (
                <motion.div key={x.id} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: -20 }}
                  className="group flex items-center gap-4 rounded-xl border bg-card p-3 max-md:gap-3">
                  <button onClick={() => x.status === "done" && setPlaying(x)} className="relative grid h-16 w-12 shrink-0 place-items-center overflow-hidden rounded-lg bg-muted">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {x.thumb_url ? <img src={x.thumb_url} alt="" className="size-full object-cover" /> : running ? <Loader2 className="size-4 animate-spin text-primary" /> : <AlertTriangle className="size-4 text-destructive" />}
                    {x.status === "done" && <div className="absolute inset-0 grid place-items-center bg-black/40 opacity-0 transition-opacity group-hover:opacity-100"><Play className="size-4 fill-white text-white" /></div>}
                  </button>
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-medium max-md:w-full">{x.clip_name ?? "Clip"}</span>
                      <Badge variant="outline">{x.preset.aspect}</Badge>
                      <Badge variant="outline">{x.preset.layout.replace("_", " ")}</Badge>
                      {x.preset.captions?.enabled && <Badge variant="outline">{x.preset.captions.style} captions</Badge>}
                      {x.status === "done" && <Badge variant="success"><CheckCircle2 /> Ready</Badge>}
                      {x.status === "failed" && <Badge variant="destructive"><AlertTriangle /> Failed</Badge>}
                      {x.status === "queued" && <Badge variant="secondary"><Clock /> Queued</Badge>}
                    </div>
                    <div className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                      <Link href={`/projects/${x.project_id}`} className="hover:text-primary">{x.project_title}</Link>
                      <span>{timeAgo(x.created_at)}</span>
                      {x.status === "done" && <><span>{formatBytes(x.size_bytes)}</span><span>{x.duration.toFixed(1)}s</span><span className="flex items-center gap-0.5"><Cpu className="size-3" />{x.encoder}</span></>}
                    </div>
                    {running && (
                      <div className="flex items-center gap-2">
                        <Progress value={x.progress} className="flex-1" />
                        <span className="w-28 truncate text-right text-[11px] text-muted-foreground tabular-nums">{x.stage ?? "waiting"} · {Math.round(x.progress * 100)}%</span>
                      </div>
                    )}
                    {x.status === "failed" && <div className="truncate text-xs text-destructive">{x.error}</div>}
                  </div>
                  <div className="flex items-center gap-1">
                    {x.status === "done" && x.url && <Button asChild size="sm"><a href={x.url} aria-label="Download" download={x.filename ?? undefined}><Download /> <span className="max-md:hidden">Download</span></a></Button>}
                    {x.status === "failed" && <Button size="sm" variant="outline" onClick={() => retry(x)}><RotateCcw /> Retry</Button>}
                    <Button size="icon-sm" variant="ghost" className="opacity-0 group-hover:opacity-100 max-md:hidden" onClick={() => remove(x)}><Trash2 /></Button>
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>
        </div>
      )}

      <Dialog open={!!playing} onOpenChange={(o) => !o && setPlaying(null)}>
        {playing && (
          <DialogContent title={playing.clip_name ?? "Export"} className="max-w-md">
            <video src={playing.url!} controls autoPlay className="max-h-[70vh] w-full rounded-lg bg-black" />
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}
