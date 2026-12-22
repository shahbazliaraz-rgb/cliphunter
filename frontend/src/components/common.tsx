"use client";
import * as React from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Clock, Film, Loader2, MessageSquare, Star, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import type { Category, Project } from "@/lib/api";
import { categoryOf } from "@/lib/categories";
import { cn, formatDuration, timeAgo } from "@/lib/utils";

export function EmptyState({ icon: Icon = Film, title, description, children, className }: {
  icon?: React.ComponentType<{ className?: string }>; title: string; description?: React.ReactNode; children?: React.ReactNode; className?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={cn("flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed bg-card/30 px-6 py-14 text-center", className)}
    >
      <div className="relative">
        <div className="absolute inset-0 rounded-2xl bg-primary/30 blur-xl" />
        <div className="relative grid size-14 place-items-center rounded-2xl border bg-card text-primary">
          <Icon className="size-6" />
        </div>
      </div>
      <div className="space-y-1">
        <div className="font-semibold">{title}</div>
        {description && <div className="max-w-sm text-sm text-muted-foreground">{description}</div>}
      </div>
      {children && <div className="mt-2 flex flex-wrap justify-center gap-2">{children}</div>}
    </motion.div>
  );
}

export function CategoryBadge({ category, className }: { category: Category | string | null; className?: string }) {
  const c = categoryOf(category);
  return (
    <span
      className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold leading-none", className)}
      style={{ background: `${c.color}22`, color: c.color }}
    >
      <c.icon className="size-3" />
      {c.label}
    </span>
  );
}

export function ScoreBadge({ score, className }: { score: number; className?: string }) {
  const tone = score >= 75 ? "text-orange-400 bg-orange-500/15" : score >= 50 ? "text-primary bg-primary/15" : "text-muted-foreground bg-muted";
  return <span className={cn("inline-flex items-center rounded-md px-1.5 py-0.5 font-mono text-[11px] font-bold tabular-nums", tone, className)}>{Math.round(score)}</span>;
}

const STAGE_LABEL: Record<string, string> = {
  import: "Importing", prepare: "Preparing media", transcribe: "Transcribing", signals: "Detecting moments", score: "Ranking", done: "Done",
};

export function StatusBadge({ project }: { project: Pick<Project, "status" | "stage" | "progress"> }) {
  if (project.status === "ready") return <Badge variant="success"><CheckCircle2 /> Ready</Badge>;
  if (project.status === "failed") return <Badge variant="destructive"><AlertTriangle /> Failed</Badge>;
  return (
    <Badge variant="default">
      <Loader2 className="animate-spin" /> {STAGE_LABEL[project.stage ?? ""] ?? "Queued"} · {Math.round(project.progress * 100)}%
    </Badge>
  );
}

export function stageLabel(s: string | null) {
  return STAGE_LABEL[s ?? ""] ?? "Queued";
}

export function ProjectCard({ p, index = 0 }: { p: Project; index?: number }) {
  const busy = p.status === "processing" || p.status === "importing";
  return (
    <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(index, 10) * 0.04 }} layout>
      <Link
        href={`/projects/${p.id}`}
        className="group block overflow-hidden rounded-xl border bg-card transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-xl hover:shadow-primary/5"
      >
        <div className="relative aspect-video overflow-hidden bg-muted">
          {p.thumbnail_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={p.thumbnail_url} alt="" className="size-full object-cover transition-transform duration-500 group-hover:scale-105" />
          ) : (
            <div className="grid size-full place-items-center bg-grid">
              {busy ? <Loader2 className="size-6 animate-spin text-primary" /> : <Film className="size-6 text-muted-foreground" />}
            </div>
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent" />
          <div className="absolute left-2 top-2 flex gap-1">
            <StatusBadge project={p} />
            {p.source_type === "demo" && <Badge variant="secondary"><Sparkles /> Demo</Badge>}
          </div>
          {p.favorite && <Star className="absolute right-2 top-2 size-4 fill-yellow-400 text-yellow-400" />}
          <div className="absolute bottom-2 left-2 right-2 flex items-end justify-between text-xs text-white">
            <span className="flex items-center gap-1 rounded bg-black/50 px-1.5 py-0.5 font-mono tabular-nums backdrop-blur">
              <Clock className="size-3" /> {formatDuration(p.duration)}
            </span>
            {p.status === "ready" && (
              <span className="rounded bg-black/50 px-1.5 py-0.5 font-medium backdrop-blur">
                {p.highlight_count} moments{p.top_score ? ` · top ${Math.round(p.top_score)}` : ""}
              </span>
            )}
          </div>
          {busy && <Progress value={p.progress} className="absolute inset-x-0 bottom-0 h-1 rounded-none bg-black/40" />}
        </div>
        <div className="space-y-1.5 p-3">
          <div className="truncate text-sm font-semibold">{p.title}</div>
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <span>{timeAgo(p.created_at)}</span>
            {p.has_chat && <span className="flex items-center gap-0.5"><MessageSquare className="size-3" /> chat</span>}
            {p.language && <span className="uppercase">{p.language}</span>}
            {p.clip_count > 0 && <span>{p.clip_count} clips</span>}
          </div>
          {p.status === "failed" && p.error && <div className="truncate text-xs text-destructive">{p.error}</div>}
          {busy && p.message && <div className="truncate text-xs text-muted-foreground">{p.message}</div>}
        </div>
      </Link>
    </motion.div>
  );
}

export function PageHeader({ title, description, children }: { title: React.ReactNode; description?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
