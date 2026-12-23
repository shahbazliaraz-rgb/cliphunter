"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { motion } from "framer-motion";
import { Search as SearchIcon, Star, Mic, Wand2, Loader2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { CategoryBadge, EmptyState, PageHeader, ScoreBadge } from "@/components/common";
import { api } from "@/lib/api";
import { CATEGORY } from "@/lib/categories";
import { cn, formatTime } from "@/lib/utils";

interface Result {
  transcript: { project_id: string; title: string; start: number; end: number; text: string; snippet: string }[];
  highlights: { id: string; project_id: string; project_title: string; start: number; end: number; score: number; category: string; reason: string; quote: string | null; favorite: boolean }[];
}
interface Favs {
  highlights: { id: string; project_id: string; project_title: string; start: number; score: number; category: string; reason: string }[];
  clips: { id: string; project_id: string; project_title: string; name: string; start: number; end: number; category: string | null; tags: string[] }[];
  tags: { tag: string; count: number }[];
}

function SearchInner() {
  const params = useSearchParams();
  const router = useRouter();
  const [q, setQ] = React.useState(params.get("q") ?? "");
  const [cat, setCat] = React.useState<string>("all");
  const [res, setRes] = React.useState<Result | null>(null);
  const [favs, setFavs] = React.useState<Favs | null>(null);
  const [loading, setLoading] = React.useState(false);

  React.useEffect(() => { api.get<Favs>("/api/favorites").then(setFavs).catch(() => {}); }, []);
  React.useEffect(() => {
    const term = q.trim();
    const h = setTimeout(() => {
      router.replace(term ? `/search?q=${encodeURIComponent(term)}` : "/search", { scroll: false });
      if (term.length < 2) { setRes(null); return; }
      setLoading(true);
      api.get<Result>(`/api/search?q=${encodeURIComponent(term)}${cat !== "all" ? `&category=${cat}` : ""}`).then(setRes).finally(() => setLoading(false));
    }, 250);
    return () => clearTimeout(h);
  }, [q, cat, router]);

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6 lg:p-8">
      <PageHeader title="Search" description="Every word said across all your streams, plus AI-picked moments, favorites and tags." />
      <div className="relative">
        <SearchIcon className="absolute left-4 top-1/2 size-5 -translate-y-1/2 text-muted-foreground" />
        <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Try “no way”, “clutch”, a username, or a quote…`} className="h-12 rounded-xl pl-12 text-base" />
        {loading && <Loader2 className="absolute right-4 top-1/2 size-4 -translate-y-1/2 animate-spin text-muted-foreground" />}
      </div>
      <Segmented id="search-cat" value={cat} onChange={setCat} options={[{ value: "all", label: "All moments" }, ...Object.keys(CATEGORY).map((c) => ({ value: c, label: c }))]} className="flex-wrap" />

      {!res && favs && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Star className="size-4 fill-yellow-400 text-yellow-400" /> Favorite moments</CardTitle></CardHeader>
            <CardContent className="space-y-1">
              {!favs.highlights.length && !favs.clips.length && <div className="text-sm text-muted-foreground">Star moments and clips in the editor to collect them here.</div>}
              {favs.highlights.map((h) => (
                <Link key={h.id} href={`/projects/${h.project_id}?t=${h.start}`} className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-accent">
                  <ScoreBadge score={h.score} /><CategoryBadge category={h.category} /><span className="flex-1 truncate">{h.reason}</span>
                </Link>
              ))}
              {favs.clips.map((c) => (
                <Link key={c.id} href={`/projects/${c.project_id}/studio?clip=${c.id}`} className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-accent">
                  <CategoryBadge category={c.category} /><span className="flex-1 truncate">{c.name}</span><span className="text-xs text-muted-foreground">{c.project_title}</span>
                </Link>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="text-base">Tags</CardTitle></CardHeader>
            <CardContent className="flex flex-wrap gap-1.5">
              {!favs.tags.length && <div className="text-sm text-muted-foreground">No tags yet.</div>}
              {favs.tags.map((t) => (
                <button key={t.tag} onClick={() => setQ(t.tag)} className="rounded-full border bg-muted/40 px-2.5 py-1 text-xs hover:border-primary/50 hover:text-primary">#{t.tag} <span className="text-muted-foreground">{t.count}</span></button>
              ))}
            </CardContent>
          </Card>
        </div>
      )}

      {res && !res.highlights.length && !res.transcript.length && <EmptyState icon={SearchIcon} title="No matches" description={`Nothing was said or tagged matching “${q}”.`} />}

      {res && res.highlights.length > 0 && (
        <section className="space-y-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Wand2 className="size-4 text-primary" /> Moments <span className="text-muted-foreground">{res.highlights.length}</span></h2>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {res.highlights.map((h, i) => (
              <motion.div key={h.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.02 }}>
                <Link href={`/projects/${h.project_id}?t=${h.start}`} className="block rounded-xl border bg-card p-3 hover:border-primary/40">
                  <div className="flex items-center gap-2"><ScoreBadge score={h.score} /><CategoryBadge category={h.category} />{h.favorite && <Star className="size-3 fill-yellow-400 text-yellow-400" />}<span className="ml-auto font-mono text-xs text-muted-foreground">{formatTime(h.start)}</span></div>
                  <div className="mt-1.5 text-sm">{h.reason}</div>
                  <div className="mt-1 text-xs text-muted-foreground">{h.project_title}</div>
                </Link>
              </motion.div>
            ))}
          </div>
        </section>
      )}

      {res && res.transcript.length > 0 && (
        <section className="space-y-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold"><Mic className="size-4 text-primary" /> Said on stream <span className="text-muted-foreground">{res.transcript.length}</span></h2>
          <div className="divide-y rounded-xl border bg-card">
            {res.transcript.map((r, i) => (
              <Link key={i} href={`/projects/${r.project_id}?t=${r.start}`} className="flex gap-3 px-4 py-3 hover:bg-accent/40">
                <span className="mt-0.5 font-mono text-xs text-primary tabular-nums">{formatTime(r.start)}</span>
                <div className="min-w-0 flex-1">
                  <div className={cn("text-sm [&_mark]:rounded [&_mark]:bg-yellow-400/40 [&_mark]:px-0.5 [&_mark]:text-foreground")} dangerouslySetInnerHTML={{ __html: escapeKeepMark(r.snippet) }} />
                  <div className="mt-0.5 text-xs text-muted-foreground">{r.title}</div>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

/** Escape HTML from the transcript but keep the <mark> tags Postgres inserted. */
function escapeKeepMark(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/&lt;mark&gt;/g, "<mark>").replace(/&lt;\/mark&gt;/g, "</mark>");
}

export default function SearchPage() {
  return (
    <React.Suspense>
      <SearchInner />
    </React.Suspense>
  );
}
