import { Studio } from "@/components/studio/studio";

export default async function StudioPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ clip?: string }> }) {
  const [{ id }, { clip }] = await Promise.all([params, searchParams]);
  return <Studio projectId={id} clipId={clip ?? null} />;
}
