import { Suspense } from "react";
import { RiskAnalysis } from "@/components/workbench/risk-analysis";
import { LoadingState } from "@/components/ui/loading-state";

export default function CampaignAuditorPage() {
  return (
    <Suspense fallback={<main className="dashboard-content"><LoadingState label="Loading campaign auditor" rows={4} /></main>}>
      <RiskAnalysis />
    </Suspense>
  );
}
