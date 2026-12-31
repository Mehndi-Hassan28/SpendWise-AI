import { Suspense } from "react";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { OptimizationPreview } from "@/components/optimization-preview";

export function BudgetOptimizationScreen() {
  return (
    <main className="dashboard-content workbench-content">
      <PageHeader
        eyebrow="M4.6 OR-TOOLS BUDGET OPTIMIZATION"
        title="Budget Optimizer"
        description="Run constraint-based creator allocation, generate alternative rosters, and compare scenarios side by side."
      />
      <Suspense fallback={<LoadingState label="Loading budget optimizer" rows={4} />}>
        <OptimizationPreview />
      </Suspense>
    </main>
  );
}
