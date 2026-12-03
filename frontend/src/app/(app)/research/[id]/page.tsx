import { Suspense } from "react";

import { LoadingBlock } from "@/components/ui";
import { LiveResearch } from "@/features/research/live-research";

export default function ResearchProjectPage({ params }: PageProps<"/research/[id]">) {
  return (
    <Suspense fallback={<LoadingBlock />}>
      <LiveResearch params={params} />
    </Suspense>
  );
}
