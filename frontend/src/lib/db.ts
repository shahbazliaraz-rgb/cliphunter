import "server-only";
import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "@/generated/prisma/client";

/** Server-side, read-only access to the backend's Postgres (writes always go through the API). */
const g = globalThis as unknown as { prisma?: PrismaClient };

function toPgUrl(url: string) {
  // the backend uses the SQLAlchemy dialect prefix; node-postgres wants a plain URL
  return url.replace(/^postgresql\+\w+:\/\//, "postgresql://");
}

export const prisma =
  g.prisma ??
  new PrismaClient({
    adapter: new PrismaPg({ connectionString: toPgUrl(process.env.DATABASE_URL ?? "postgresql://cliphunter:cliphunter@localhost:5432/cliphunter") }),
  });

if (process.env.NODE_ENV !== "production") g.prisma = prisma;

export interface Overview {
  topMoments: { id: string; projectId: string; projectTitle: string; start: number; end: number; score: number; category: string; reason: string | null; favorite: boolean }[];
  tags: { tag: string; count: number }[];
  favorites: number;
}

export async function getOverview(): Promise<Overview | null> {
  try {
    const [top, tagRows, favorites] = await Promise.all([
      prisma.highlight.findMany({
        where: { status: { not: "rejected" } },
        orderBy: [{ favorite: "desc" }, { score: "desc" }],
        take: 8,
        include: { project: { select: { title: true } } },
      }),
      prisma.$queryRaw<{ tag: string; count: bigint }[]>`
        SELECT tag, count(*) AS count FROM (
          SELECT unnest(tags) AS tag FROM clips UNION ALL SELECT unnest(tags) FROM highlights UNION ALL SELECT unnest(tags) FROM projects
        ) t GROUP BY tag ORDER BY count DESC LIMIT 24`,
      prisma.highlight.count({ where: { favorite: true } }),
    ]);
    return {
      topMoments: top.map((h) => ({
        id: h.id, projectId: h.projectId, projectTitle: h.project.title, start: h.start, end: h.end, score: h.score,
        category: h.category, reason: h.reason, favorite: h.favorite,
      })),
      tags: tagRows.map((r) => ({ tag: r.tag, count: Number(r.count) })),
      favorites,
    };
  } catch (e) {
    console.warn("[prisma] overview unavailable:", (e as Error).message);
    return null;
  }
}
