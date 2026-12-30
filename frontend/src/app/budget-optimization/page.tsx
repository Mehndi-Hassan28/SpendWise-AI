import { Suspense } from "react";
import { PageHeader } from "@/components/ui/page-header";
import { OptimizationPreview } from "@/components/optimization-preview";
import { LoadingState } from "@/components/ui/loading-state";

export default function BudgetOptimizationPage() {
  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="M4.6 OR-TOOLS BUDGET OPTIMIZATION"
        title="Budget Optimizer"
        description="Run real constraint-based creator allocation, generate alternative rosters, and compare scenarios side by side."
      />
      <Suspense fallback={<LoadingState label="Loading budget optimizer" rows={4} />}>
        <OptimizationPreview />
      </Suspense>
    </main>
  );
}
