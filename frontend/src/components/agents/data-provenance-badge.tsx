import type { DataProvenance } from "@/components/agents/types";

export function DataProvenanceBadge({ provenance }: { provenance: DataProvenance }) {
  return <span className={`data-provenance data-provenance-${provenance}`}>{provenance === "verified" ? "Verified data" : "Mock data"}</span>;
}
