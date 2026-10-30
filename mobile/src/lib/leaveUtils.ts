// Pure date helpers and types for the Leave Calendar.

export type LeaveType = 'annual' | 'sick' | 'casual' | 'comp' | 'unpaid';
export type DayPart = 'full' | 'first' | 'second';

export interface Leave {
  id: string;
  leave_type: LeaveType;
  from_date: string; // YYYY-MM-DD
  to_date: string;
  day_part: DayPart;
  days: number;
  reason: string | null;
  source: string;
  status: 'pending' | 'approved' | 'rejected';
  review_note: string | null;
  reviewed_by_name: string | null;
}

export interface LeaveDraft {
  leave_type: LeaveType;
  from_date: string;
  to_date: string;
  day_part: DayPart;
  reason: string;
}

export interface BalanceItem {
  leave_type: LeaveType;
  label: string;
  used: number;
  quota: number | null;
}

export interface ImportRow {
  row: number;
  from_date: string | null;
  to_date: string | null;
  leave_type: LeaveType | null;
  day_part: DayPart | null;
  days: number | null;
  reason: string | null;
  error: string | null;
}

export interface ImportPreview {
  rows: ImportRow[];
  ready: number;
  problems: number;
  days: number;
}

export interface ImportResult {
  imported: number;
  skipped: number;
  days: number;
}

export const LEAVE_TYPES: Record<LeaveType, { label: string; short: string; color: string }> = {
  annual: { label: 'Annual leave', short: 'Annual', color: 'var(--primary, #23345a)' },
  sick: { label: 'Sick leave', short: 'Sick', color: 'var(--danger, #b42318)' },
  casual: { label: 'Casual leave', short: 'Casual', color: 'var(--success, #117a4d)' },
  comp: { label: 'Comp off', short: 'Comp off', color: 'var(--brass, #7f5923)' },
  unpaid: { label: 'Unpaid leave', short: 'Unpaid', color: 'var(--ink-soft, #5b6579)' },
};

export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
export const WEEKDAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];

const pad = (n: number) => String(n).padStart(2, '0');

export const toKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseKey = (k: string) => {
  const [y, m, d] = k.split('-').map(Number);
  return new Date(y, m - 1, d, 12); // noon avoids DST edge cases
};
export const isWeekend = (d: Date) => d.getDay() === 0 || d.getDay() === 6;

export function eachDay(fromKey: string, toKey_: string, fn: (d: Date) => void) {
  const end = parseKey(toKey_);
  for (let d = parseKey(fromKey); d <= end; d.setDate(d.getDate() + 1)) fn(new Date(d));
}

export function workingDays(fromKey: string, toKey_: string, part: DayPart = 'full'): number {
  if (fromKey === toKey_ && part !== 'full') return isWeekend(parseKey(fromKey)) ? 0 : 0.5;
  let n = 0;
  eachDay(fromKey, toKey_, (d) => { if (!isWeekend(d)) n += 1; });
  return n;
}

type Span = Pick<Leave, 'from_date' | 'to_date' | 'day_part'>;

/** Same rule as the API: two leaves clash if they share a working day, except a morning and an afternoon half. */
export function leavesClash(a: Span, b: Span): boolean {
  const lo = a.from_date > b.from_date ? a.from_date : b.from_date;
  const hi = a.to_date < b.to_date ? a.to_date : b.to_date;
  if (hi < lo) return false;
  const single = (x: Span) => x.from_date === x.to_date;
  if (single(a) && single(b) && a.from_date === b.from_date && a.day_part !== 'full' && b.day_part !== 'full' && a.day_part !== b.day_part) return false;
  let hit = false;
  eachDay(lo, hi, (d) => { if (!isWeekend(d)) hit = true; });
  return hit;
}

export interface GridCell {
  key: string;
  date: Date;
  inMonth: boolean;
  weekend: boolean;
}

/** Cells for a Monday-first month grid, padded to whole weeks. */
export function buildMonthGrid(year: number, month: number): GridCell[] {
  const offset = (new Date(year, month, 1).getDay() + 6) % 7;
  const count = Math.ceil((offset + new Date(year, month + 1, 0).getDate()) / 7) * 7;
  return Array.from({ length: count }, (_, i) => {
    const date = new Date(year, month, 1 - offset + i, 12);
    return { key: toKey(date), date, inMonth: date.getMonth() === month, weekend: isWeekend(date) };
  });
}

export const shortDate = (k: string) => `${parseKey(k).getDate()} ${MONTHS[parseKey(k).getMonth()].slice(0, 3)}`;
export const fullDate = (k: string) => `${shortDate(k)} ${parseKey(k).getFullYear()}`;
export const rangeLabel = (l: Pick<Leave, 'from_date' | 'to_date'>) =>
  (l.from_date === l.to_date ? shortDate(l.from_date) : `${shortDate(l.from_date)} to ${shortDate(l.to_date)}`);
export const partLabel = (p: DayPart | null) => (p === 'first' ? 'First half' : p === 'second' ? 'Second half' : 'Full day');

export const leavesOn = (leaves: Leave[], key: string) =>
  (isWeekend(parseKey(key)) ? [] : leaves.filter((l) => l.from_date <= key && key <= l.to_date));
