"use client";
import * as React from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowRight, Clapperboard, Clock, Download, Film, Hourglass, Plus, Sparkles, Star, Tag, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CategoryBadge, EmptyState, ProjectCard, ScoreBadge } from "@/components/common";
import { ImportDialog } from "@/components/import-dialog";
import { api, type Project, type Stats } from "@/lib/api";
import { categoryOf } from "@/lib/categories";
import { PROJECT_RELOAD_EVENTS, projectPatch, useLiveEvents } from "@/lib/events";
import type { Overview } from "@/lib/db";
import { formatTime } from "@/lib/utils";

function useCountUp(value: number, duration = 900) {
  const [v, setV] = React.useState(0);
  React.useEffect(() => {
    let raf = 0;
    const t0 = performance.now();
    const from = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / duration);
      setV(from + (value - from) * (1 - Math.pow(1 - k, 3)));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return v;
}

function StatCard({ icon: Icon, label, value, suffix, decimals = 0, hint, accent, i }: {
  icon: React.ComponentType<{ className?: string }>; label: string; value: number; suffix?: string; decimals?: number; hint?: string; accent: string; i: number;
}) {
  const v = useCountUp(value);
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}>
      <Card className="relative overflow-hidden">
        <div className="absolute -right-6 -top-6 size-24 rounded-full opacity-20 blur-2xl" style={{ background: accent }} />
        <CardContent className="flex items-start justify-between p-5">
          <div className="space-y-1">
            <div className="text-xs font-medium text-muted-foreground">{label}</div>
            <div className="text-3xl font-bold tracking-tight tabular-nums">
              {v.toFixed(decimals)}
              {suffix && <span className="ml-1 text-base font-medium text-muted-foreground">{suffix}</span>}
            </div>
            {hint && <div className="text-xs text-muted-foreground">{hint}</div>}
          </div>
          <div className="grid size-9 place-items-center rounded-lg" style={{ background: `${accent}22`, color: accent }}>
            <Icon className="size-4.5" />
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}

function DensityChart({ data }: { data: Stats["density"] }) {
  const [hover, setHover] = React.useState<number | null>(null);
  if (!data.length) return <div className="grid h-48 place-items-center text-sm text-muted-foreground">Process a stream to see its highlight density.</div>;
  const max = Math.max(...data.map((d) => d.per_hour), 1);
  return (
    <div className="relative">
      <div className="flex h-48 items-end gap-2">
        {data.map((d, i) => (
          <Link
            href={`/projects/${d.id}`}
            key={d.id}
            className="group relative flex h-full max-w-24 flex-1 flex-col justify-end"
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
          >
            <motion.div
              initial={{ height: 0 }}
              animate={{ height: `${(d.per_hour / max) * 100}%` }}
              transition={{ delay: i * 0.03, type: "spring", bounce: 0.2 }}
              className="relative w-full min-h-1 overflow-hidden rounded-t-md bg-gradient-to-t from-primary/50 to-primary transition-opacity group-hover:opacity-90"
            >
              <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-orange-500 to-amber-400" style={{ height: `${d.highlights ? (d.strong / d.highlights) * 100 : 0}%` }} />
            </motion.div>
          </Link>
        ))}
      </div>
      <div className="mt-2 flex gap-2">
        {data.map((d) => (
          <div key={d.id} className="max-w-24 flex-1 truncate text-center text-[10px] text-muted-foreground">{d.title}</div>
        ))}
      </div>
      {hover !== null && (
        <div className="pointer-events-none absolute -top-2 left-1/2 -translate-x-1/2 rounded-lg border bg-popover px-3 py-2 text-xs shadow-xl">
          <div className="font-semibold">{data[hover].title}</div>
          <div className="text-muted-foreground tabular-nums">
            {data[hover].per_hour} moments/h · {data[hover].highlights} total · {data[hover].strong} strong (70+)
          </div>
        </div>
      )}
      <div className="mt-3 flex gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-primary" /> moments per hour</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-orange-500" /> share scoring 70+</span>
      </div>
    </div>
  );
}

export function Dashboard({ overview }: { overview: Overview | null }) {
  const [stats, setStats] = React.useState<Stats | null>(null);
  const [projects, setProjects] = React.useState<Project[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const load = React.useCallback(() => {
    api.stats().then(setStats).catch((e) => setError(e.message));
    api.projects().then(setProjects).catch((e) => setError(e.message));
  }, []);
  React.useEffect(load, [load]);
  useLiveEvents(() => load(), (e) => PROJECT_RELOAD_EVENTS.includes(e.event) || (e.event === "job.done" && e.kind === "export"));
  useLiveEvents((e) => {
    const patch = projectPatch(e);
    if (patch) setProjects((ps) => ps?.map((p) => (p.id === e.project_id ? { ...p, ...patch } : p)) ?? ps);
  }, "project.");

  const cats = stats ? Object.entries(stats.categories).sort((a, b) => b[1] - a[1]) : [];
  const totalCats = cats.reduce((a, [, n]) => a + n, 0);

  return (
    <div className="mx-auto max-w-7xl space-y-8 p-6 lg:p-8">
      <div className="relative overflow-hidden rounded-2xl border bg-card p-6 lg:p-8">
        <div className="absolute inset-0 bg-grid opacity-40 [mask-image:radial-gradient(ellipse_at_top_right,black,transparent_70%)]" />
        <div className="absolute -right-20 -top-20 size-72 rounded-full bg-primary/25 blur-3xl" />
        <div className="absolute -bottom-24 right-40 size-56 rounded-full bg-fuchsia-500/20 blur-3xl" />
        <div className="relative flex flex-wrap items-center justify-between gap-6">
          <div className="max-w-xl space-y-2">
            <h1 className="text-3xl font-bold tracking-tight lg:text-4xl">
              <span className="text-gradient">Hours of stream in. Viral clips out.</span>
            </h1>
            <p className="text-muted-foreground">
              ClipHunter listens to your audio, reads your chat and transcript, watches the action, and ranks every moment worth posting.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <ImportDialog>
              <Button variant="glow" size="lg"><Plus /> New project</Button>
            </ImportDialog>
            <ImportDialog defaultTab="demo">
              <Button variant="outline" size="lg"><Sparkles /> Try the demo</Button>
            </ImportDialog>
          </div>
        </div>
      </div>

      {error && !stats && (
        <EmptyState icon={Zap} title="Can't reach the ClipHunter API" description={`${error}. Make sure the backend is running (docker compose up).`} />
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {stats ? (
          <>
            <StatCard i={0} icon={Film} label="Streams processed" value={stats.streams_processed} hint={`${stats.hours_processed.toFixed(1)} hours analyzed`} accent="#8b5cf6" />
            <StatCard i={1} icon={Clapperboard} label="Clips found" value={stats.clips_found} hint={`${stats.clips_created} turned into clips`} accent="#f97316" />
            <StatCard i={2} icon={Download} label="Clips exported" value={stats.clips_exported} hint={stats.active_jobs ? `${stats.active_jobs} jobs running` : "ready to post"} accent="#22c55e" />
            <StatCard i={3} icon={Hourglass} label="Hours saved" value={stats.hours_saved} decimals={1} suffix="h" hint="vs. scrubbing & editing by hand" accent="#ec4899" />
          </>
        ) : (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[110px] rounded-xl" />)
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Highlight density</CardTitle>
            <CardDescription>Moments per hour for your latest streams</CardDescription>
          </CardHeader>
          <CardContent>{stats ? <DensityChart data={stats.density} /> : <Skeleton className="h-48" />}</CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Moment mix</CardTitle>
            <CardDescription>What your streams are best at</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {!stats && <Skeleton className="h-40" />}
            {stats && !cats.length && <div className="py-10 text-center text-sm text-muted-foreground">No moments yet.</div>}
            {cats.map(([c, n], i) => {
              const meta = categoryOf(c);
              return (
                <div key={c} className="space-y-1">
                  <div className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2"><meta.icon className="size-3.5" style={{ color: meta.color }} /> {c}</span>
                    <span className="tabular-nums text-muted-foreground">{n}</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                    <motion.div initial={{ width: 0 }} animate={{ width: `${(n / totalCats) * 100}%` }} transition={{ delay: 0.1 + i * 0.05 }} className="h-full rounded-full" style={{ background: meta.color }} />
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>

      {overview && overview.topMoments.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Zap className="size-4 text-orange-400" /> Best moments across all streams</CardTitle>
            </CardHeader>
            <CardContent className="divide-y">
              {overview.topMoments.map((m) => (
                <Link key={m.id} href={`/projects/${m.projectId}?t=${m.start}`} className="flex items-center gap-3 py-2.5 text-sm hover:text-primary">
                  <ScoreBadge score={m.score} />
                  <CategoryBadge category={m.category} />
                  <span className="min-w-0 flex-1 truncate">{m.reason}</span>
                  {m.favorite && <Star className="size-3.5 fill-yellow-400 text-yellow-400" />}
                  <span className="hidden max-w-40 truncate text-xs text-muted-foreground sm:block">{m.projectTitle}</span>
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">{formatTime(m.start)}</span>
                </Link>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Tag className="size-4 text-primary" /> Favorites & tags</CardTitle>
              <CardDescription>{overview.favorites} favorited moments</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-1.5">
              {overview.tags.length === 0 && <div className="text-sm text-muted-foreground">Tag clips in the editor to organize them here.</div>}
              {overview.tags.map((t) => (
                <Link key={t.tag} href={`/search?q=${encodeURIComponent(t.tag)}`} className="rounded-full border bg-muted/40 px-2.5 py-1 text-xs hover:border-primary/50 hover:text-primary">
                  #{t.tag} <span className="text-muted-foreground">{t.count}</span>
                </Link>
              ))}
              <Link href="/search?favorites=1" className="flex w-full items-center gap-1 pt-2 text-xs text-primary hover:underline">
                All favorites <ArrowRight className="size-3" />
              </Link>
            </CardContent>
          </Card>
        </div>
      )}

      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold tracking-tight">Recent streams</h2>
          <Button asChild variant="ghost" size="sm"><Link href="/library">View library <ArrowRight /></Link></Button>
        </div>
        {!projects && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="aspect-[4/3] rounded-xl" />)}
          </div>
        )}
        {projects && projects.length === 0 && (
          <EmptyState icon={Clock} title="No streams yet" description="Upload a recording, import a VOD you own, or spin up the demo stream to see ClipHunter in action.">
            <ImportDialog><Button variant="glow"><Plus /> New project</Button></ImportDialog>
            <ImportDialog defaultTab="demo"><Button variant="outline"><Sparkles /> Demo</Button></ImportDialog>
          </EmptyState>
        )}
        {projects && projects.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {projects.slice(0, 8).map((p, i) => <ProjectCard key={p.id} p={p} index={i} />)}
          </div>
        )}
      </section>
    </div>
  );
}
