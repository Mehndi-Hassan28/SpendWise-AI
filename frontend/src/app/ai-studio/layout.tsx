import type { ReactNode } from "react";
import { AIStudioNavigation } from "@/components/ai-studio/ai-studio-navigation";

export default function AIStudioLayout({ children }: { children: ReactNode }) {
  return <div className="ai-studio-workspace"><AIStudioNavigation />{children}</div>;
}
