import { Suspense } from "react";
import { CampaignAuditorView } from "@/components/ai-studio/campaign-auditor-view";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function CampaignAuditorPage() {
  return (
    <main className="dashboard-content workbench-content">
      <PageHeader
        className="sw-ai-hero"
        eyebrow="STEP 04 · AUDIT"
        title="Campaign Auditor"
        description="Evaluate actual observed performance alongside predicted forecasts and campaign risks."
      />
      <Suspense fallback={<LoadingState label="Loading Campaign Auditor" rows={3} />}>
        <CampaignAuditorView />
      </Suspense>
    </main>
  );
}

