import { Suspense } from "react";
import { TrendScoutView } from "@/components/ai-studio/trend-scout-view";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function TrendScoutPage() {
  return (
    <main className="dashboard-content workbench-content">
      <PageHeader
        className="sw-ai-hero"
        eyebrow="STEP 03 · STRATEGY"
        title="Trend Scout"
        description="Spot category opportunities, audience risks, and grounded campaign recommendations."
      />
      <Suspense fallback={<LoadingState label="Loading Trend Scout" rows={3} />}>
        <TrendScoutView />
      </Suspense>
    </main>
  );
}

