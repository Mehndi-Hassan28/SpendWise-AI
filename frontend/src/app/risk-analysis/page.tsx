import { Suspense } from "react";
import { RiskAnalysis } from "@/components/workbench/risk-analysis";
import { LoadingState } from "@/components/ui/loading-state";

export default function RiskAnalysisPage() {
  return (
    <Suspense fallback={<main className="dashboard-content"><LoadingState label="Loading risk workbench" rows={4} /></main>}>
      <RiskAnalysis />
    </Suspense>
  );
}
