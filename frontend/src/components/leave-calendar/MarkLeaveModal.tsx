import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createLeave } from '../../lib/leaveApi';
import {
  LEAVE_TYPES, leavesClash, rangeLabel, workingDays, type DayPart, type Leave, type LeaveDraft, type LeaveType,
} from '../../lib/leaveUtils';

interface Props {
  initialDate: string;
  existing: Leave[];
  onClose: () => void;
  onSaved: (leave: Leave) => void;
}

export default function MarkLeaveModal({ initialDate, existing, onClose, onSaved }: Props) {
  const [form, setForm] = useState<LeaveDraft>({
    leave_type: 'annual', from_date: initialDate, to_date: initialDate, day_part: 'full', reason: '',
  });
  const [serverError, setServerError] = useState('');
  const [saving, setSaving] = useState(false);

  const single = !!form.from_date && form.from_date === form.to_date;
  const set = (patch: Partial<LeaveDraft>) => setForm((f) => {
    const next = { ...f, ...patch };
    if (patch.from_date && next.to_date < patch.from_date) next.to_date = patch.from_date;
    if (next.from_date !== next.to_date) next.day_part = 'full';
    return next;
  });

  const { days, error } = useMemo(() => {
    if (!form.from_date || !form.to_date) return { days: 0, error: 'Pick a start and end date.' };
    if (form.to_date < form.from_date) return { days: 0, error: 'End date is before the start date.' };
    const d = workingDays(form.from_date, form.to_date, form.day_part);
    if (d === 0) return { days: 0, error: 'This range has no working days.' };
    const clash = existing.find((l) => leavesClash(form, l));
    if (clash) return { days: d, error: `Overlaps your ${LEAVE_TYPES[clash.leave_type].label.toLowerCase()} on ${rangeLabel(clash)}.` };
    return { days: d, error: '' };
  }, [form, existing]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (error || saving) return;
    setSaving(true);
    setServerError('');
    try {
      onSaved(await createLeave({ ...form, reason: form.reason.trim() || null }));
    } catch (err) {
      setServerError(err instanceof Error ? err.message : 'Could not save the leave');
      setSaving(false);
    }
  }

  const shown = error || serverError;
  return (
    <div className="lc-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="lc-modal" onSubmit={submit} role="dialog" aria-modal="true" aria-labelledby="lc-mark-title">
        <h3 id="lc-mark-title">Mark leave</h3>
        <p className="lc-sub">Weekends are skipped automatically.</p>
        <div className="lc-form">
          <div className="lc-field lc-full">
            <label htmlFor="lc-type">Leave type</label>
            <select id="lc-type" value={form.leave_type} onChange={(e) => set({ leave_type: e.target.value as LeaveType })}>
              {(Object.keys(LEAVE_TYPES) as LeaveType[]).map((k) => <option key={k} value={k}>{LEAVE_TYPES[k].label}</option>)}
            </select>
          </div>
          <div className="lc-field">
            <label htmlFor="lc-from">From</label>
            <input id="lc-from" type="date" required value={form.from_date} onChange={(e) => set({ from_date: e.target.value })} />
          </div>
          <div className="lc-field">
            <label htmlFor="lc-to">To</label>
            <input id="lc-to" type="date" required min={form.from_date} value={form.to_date} onChange={(e) => set({ to_date: e.target.value })} />
          </div>
          <div className="lc-field lc-full">
            <label htmlFor="lc-part">Day part</label>
            <select id="lc-part" disabled={!single} value={form.day_part} onChange={(e) => set({ day_part: e.target.value as DayPart })}>
              <option value="full">Full day</option>
              <option value="first">First half</option>
              <option value="second">Second half</option>
            </select>
          </div>
          <div className="lc-field lc-full">
            <label htmlFor="lc-reason">Reason (optional)</label>
            <input id="lc-reason" type="text" maxLength={120} placeholder="e.g. Family function" value={form.reason} onChange={(e) => set({ reason: e.target.value })} />
          </div>
          {shown
            ? <div className="lc-alert lc-full" role="alert">{shown}</div>
            : <div className="lc-summary lc-full">Counts as <b>{days}</b> working day{days === 1 ? '' : 's'}.</div>}
        </div>
        <div className="lc-actions">
          <button type="button" className="lc-btn" onClick={onClose}>Cancel</button>
          <button type="submit" className="lc-btn lc-primary" disabled={!!error || saving}>{saving ? 'Saving…' : 'Save leave'}</button>
        </div>
      </form>
    </div>
  );
}
