// Small date helpers. The backend stores week_start_date/week_end_date as
// plain ISO dates (YYYY-MM-DD); timesheet weeks always run Monday–Sunday.

export function toISODate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** Monday of the week containing `d` (defaults to today). */
export function startOfWeek(d: Date = new Date()): Date {
  const copy = new Date(d);
  const day = copy.getDay(); // 0 = Sunday
  const diff = day === 0 ? -6 : 1 - day;
  copy.setDate(copy.getDate() + diff);
  copy.setHours(0, 0, 0, 0);
  return copy;
}

export function addDays(d: Date, days: number): Date {
  const copy = new Date(d);
  copy.setDate(copy.getDate() + days);
  return copy;
}

export function addWeeks(weekStartISO: string, weeks: number): string {
  const [y, m, d] = weekStartISO.split("-").map(Number);
  const start = new Date(y, m - 1, d);
  return toISODate(addDays(start, weeks * 7));
}

export function weekDatesFrom(weekStartISO: string): string[] {
  const [y, m, d] = weekStartISO.split("-").map(Number);
  const start = new Date(y, m - 1, d);
  return Array.from({ length: 7 }, (_, i) => toISODate(addDays(start, i)));
}

export function formatWeekRange(weekStartISO: string, weekEndISO: string): string {
  const [sy, sm, sd] = weekStartISO.split("-").map(Number);
  const [, em, ed] = weekEndISO.split("-").map(Number);
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const startStr = `${monthNames[sm - 1]} ${sd}`;
  const endStr = sm === em ? `${ed}` : `${monthNames[em - 1]} ${ed}`;
  return `${startStr} – ${endStr}, ${sy}`;
}

export function formatShortDate(iso: string): string {
  // Accepts a date ("2026-10-07") or a full timestamp ("2026-10-07T13:20:00Z").
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${monthNames[m - 1]} ${d}`;
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${monthNames[d.getMonth()]} ${d.getDate()}`;
}

export const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
