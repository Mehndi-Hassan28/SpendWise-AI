export function ProvenanceTag({
  isSynthetic,
  isPreliminary = false,
  dataSource,
}: {
  isSynthetic?: boolean;
  isPreliminary?: boolean;
  dataSource?: string;
}) {
  return (
    <span className="prov-row">
      {typeof isSynthetic === "boolean" && (
        <span className={`prov-badge ${isSynthetic ? "prov-synthetic" : "prov-manual"}`}>
          {isSynthetic ? "Synthetic Data" : dataSource ? `Live · ${dataSource}` : "Manual / Live"}
        </span>
      )}
      {isPreliminary && <span className="prov-badge prov-preliminary">Preliminary Estimate</span>}
    </span>
  );
}
