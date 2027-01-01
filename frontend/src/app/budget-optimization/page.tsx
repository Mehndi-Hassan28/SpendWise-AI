import { Suspense } from "react";
import { AIStudioRedirect } from "@/components/ai-studio/ai-studio-redirect";
import { LoadingState } from "@/components/ui/loading-state";

export default function BudgetOptimizationPage() {
  return (
    <Suspense fallback={<main className="dashboard-content"><LoadingState label="Opening Budget Optimization" rows={2} /></main>}>
      <AIStudioRedirect target="/ai-studio/budget-optimization" />
    </Suspense>
  );
}
