const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const indianNumberFormatter = new Intl.NumberFormat("en-IN");

const compactNumberFormatter = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

/**
 * Formats a numeric amount as whole Indian Rupees (e.g. `850000` -> `₹8,50,000`).
 */
export function formatInr(amount: number): string {
  return inrFormatter.format(amount);
}

/**
 * Formats a number using Indian digit grouping (e.g. `284000` -> `2,84,000`).
 */
export function formatIndianNumber(value: number): string {
  return indianNumberFormatter.format(value);
}

/**
 * Formats a number using compact international notation (e.g. `1800000` -> `1.8M`).
 */
export function formatCompactNumber(value: number): string {
  return compactNumberFormatter.format(value);
}
