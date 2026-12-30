import { PageHeader } from "@/components/ui/page-header";
import { OptimizationPreview } from "@/components/optimization-preview";

export default function BudgetOptimizationPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="BUDGET OPTIMIZATION · MOCK EXAMPLES" title="Plan creator spending" description="Review example creator combinations and constraints. These options are static fixtures, not algorithmically optimized results." /><OptimizationPreview /></main>;
}
