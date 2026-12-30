import { Suspense } from "react";
import { CampaignPerformance } from "@/components/workbench/campaign-performance";
import { LoadingState } from "@/components/ui/loading-state";

export default function CampaignPerformancePage() {
  return (
    <Suspense fallback={<main className="dashboard-content"><LoadingState label="Loading campaigns" rows={4} /></main>}>
      <CampaignPerformance />
    </Suspense>
  );
}
