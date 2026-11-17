// Small formatting helpers shared across pages.

/** "submitted" -> "Submitted". Used to feed the StatusBadge component,
 * which expects the capitalized labels used throughout the design. */
export function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Timesheet status as it comes back from the API ("submitted") mapped to
 * the label the manager approval queue uses ("Pending"). */
export function timesheetStatusLabel(status: string): string {
  if (status === "submitted") return "Pending";
  return capitalize(status);
}

export function formatHours(hours: number): string {
  // Never round away quarter hours (8.75 stays 8.75); trim trailing zeros and float noise from sums.
  return String(Math.round(hours * 100) / 100);
}

/** e.g. formatCurrency(212500, "INR") -> "₹2,12,500" (Indian digit
 * grouping, no decimals for whole numbers — how every licensing price is
 * set). Falls back to US grouping for any other currency. */
export function formatCurrency(amount: number, currency = "INR"): string {
  const locale = currency === "INR" ? "en-IN" : "en-US";
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(amount);
}
