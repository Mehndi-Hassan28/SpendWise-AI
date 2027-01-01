import { Suspense } from "react";
import { InfluencerIntelView } from "@/components/ai-studio/influencer-intel-view";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function InfluencerIntelPage() {
  return (
    <main className="dashboard-content workbench-content">
      <PageHeader
        className="sw-ai-hero"
        eyebrow="STEP 02 · DISCOVER"
        title="Influencer Intel"
        description="Filter, predict engagement, and compare creators side by side before optimizing budget."
      />
      <Suspense fallback={<LoadingState label="Loading Influencer Intel" rows={3} />}>
        <InfluencerIntelView />
      </Suspense>
    </main>
  );
}

