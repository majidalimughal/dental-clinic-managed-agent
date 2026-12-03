import { Suspense } from "react";

import { LoadingBlock } from "@/components/ui";
import { ProspectDetail } from "@/features/prospects/prospect-detail";

export default function ProspectPage({ params }: PageProps<"/prospects/[id]">) {
  return (
    <Suspense fallback={<LoadingBlock />}>
      <ProspectDetail params={params} />
    </Suspense>
  );
}
