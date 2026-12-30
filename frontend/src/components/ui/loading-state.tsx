export function LoadingState({ label = "Loading", rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div className="loading-state" role="status" aria-label={label}>
      <span className="loading-spinner" aria-hidden="true" />
      <span className="sr-only">{label}...</span>
      <div className="loading-lines" aria-hidden="true">{Array.from({ length: rows }, (_, index) => <i key={index} />)}</div>
    </div>
  );
}
