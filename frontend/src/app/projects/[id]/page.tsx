import { Suspense } from "react";
import { Editor } from "@/components/editor/editor";

export default async function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense>
      <Editor id={id} />
    </Suspense>
  );
}
