"use client";
import * as React from "react";
import { AnimatePresence } from "framer-motion";
import { Film, Plus, Search, Sparkles, Star } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Segmented } from "@/components/ui/segmented";
import { EmptyState, PageHeader, ProjectCard } from "@/components/common";
import { ImportDialog } from "@/components/import-dialog";
import { api, type Project } from "@/lib/api";
import { PROJECT_RELOAD_EVENTS, projectPatch, useLiveEvents } from "@/lib/events";
import { formatDuration } from "@/lib/utils";

type Filter = "all" | "ready" | "processing" | "failed" | "favorites";

export default function LibraryPage() {
  const [projects, setProjects] = React.useState<Project[] | null>(null);
  const [q, setQ] = React.useState("");
  const [filter, setFilter] = React.useState<Filter>("all");
  const [sort, setSort] = React.useState("recent");

  const load = React.useCallback(() => {
    api.projects(`?sort=${sort}`).then(setProjects).catch(() => setProjects([]));
  }, [sort]);
  React.useEffect(load, [load]);
  useLiveEvents(() => load(), (e) => PROJECT_RELOAD_EVENTS.includes(e.event));
  useLiveEvents((e) => {
    const patch = projectPatch(e);
    if (patch) setProjects((ps) => ps?.map((p) => (p.id === e.project_id ? { ...p, ...patch } : p)) ?? ps);
  }, "project.");

  const shown = (projects ?? []).filter((p) => {
    if (q && !`${p.title} ${p.source_url ?? ""} ${p.tags.join(" ")}`.toLowerCase().includes(q.toLowerCase())) return false;
    if (filter === "favorites") return p.favorite;
    if (filter === "processing") return p.status === "processing" || p.status === "importing";
    if (filter !== "all") return p.status === filter;
    return true;
  });
  const total = (projects ?? []).reduce((a, p) => a + p.duration, 0);

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-6 lg:p-8">
      <PageHeader title="Library" description={projects ? `${projects.length} streams · ${formatDuration(total)} of footage` : "Loading…"}>
        <ImportDialog>
          <Button variant="glow"><Plus /> New project</Button>
        </ImportDialog>
      </PageHeader>
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-64 flex-1">
          <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by title, URL or tag…" className="pl-9" />
        </div>
        <Segmented
          id="lib-filter"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "All" },
            { value: "ready", label: "Ready" },
            { value: "processing", label: "Processing" },
            { value: "failed", label: "Failed" },
            { value: "favorites", label: "", icon: <Star /> },
          ]}
        />
        <Select
          value={sort}
          onValueChange={setSort}
          className="w-40"
          options={[
            { value: "recent", label: "Newest first" },
            { value: "title", label: "Title A–Z" },
            { value: "duration", label: "Longest first" },
          ]}
        />
      </div>
      {!projects ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="aspect-[4/3] rounded-xl" />)}
        </div>
      ) : shown.length === 0 ? (
        projects.length === 0 ? (
          <EmptyState icon={Film} title="Your library is empty" description="Drop a stream recording anywhere on this page, or try the demo stream.">
            <ImportDialog><Button variant="glow"><Plus /> Upload a stream</Button></ImportDialog>
            <ImportDialog defaultTab="demo"><Button variant="outline"><Sparkles /> Demo</Button></ImportDialog>
          </EmptyState>
        ) : (
          <EmptyState icon={Search} title="Nothing matches" description="Try a different filter or search term." />
        )
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          <AnimatePresence>{shown.map((p, i) => <ProjectCard key={p.id} p={p} index={i} />)}</AnimatePresence>
        </div>
      )}
    </div>
  );
}
