import { Suspense, type ReactNode } from "react";
import { WorkflowBar } from "@/components/ai-studio/workflow-bar";

export default function AIStudioLayout({ children }: { children: ReactNode }) {
  return (
    <div className="ai-studio-workspace">
      <Suspense fallback={null}>
        <WorkflowBar />
      </Suspense>
      {children}
    </div>
  );
}
