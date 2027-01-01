import { Suspense } from "react";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { OptimizationPreview } from "@/components/optimization-preview";

export function BudgetOptimizationScreen() {
  return (
    <main className="dashboard-content workbench-content">
      <PageHeader
        className="sw-ai-hero"
        eyebrow="STEP 05 · OPTIMIZE"
        title="Budget Optimization"
        description="Allocate campaign budget across eligible creators using constraint optimization."
      />
      <Suspense fallback={<LoadingState label="Loading budget optimizer" rows={4} />}>
        <OptimizationPreview />
      </Suspense>
    </main>
  );
}
