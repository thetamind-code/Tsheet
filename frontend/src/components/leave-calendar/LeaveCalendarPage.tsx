import { useCallback, useEffect, useMemo, useState, type CSSProperties } from 'react';
import { holidaysApi, leavesApi, type HolidayOut, type LeaveRequestOut } from '../../lib/api';
import { deleteLeave, getBalance, listLeaves } from '../../lib/leaveApi';
import {
  LEAVE_TYPES, MONTHS, WEEKDAYS, buildMonthGrid, leavesOn, partLabel, rangeLabel, toKey,
  type BalanceItem, type Leave,
} from '../../lib/leaveUtils';
import ImportModal from './ImportModal';
import MarkLeaveModal from './MarkLeaveModal';
import './leave-calendar.css';

const color = (t: Leave['leave_type']) => ({ '--cc': LEAVE_TYPES[t].color }) as CSSProperties;

const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

/** `canViewTeam` (managers, admins, superuser) adds the "Team Calendar" tab. */
export default function LeaveCalendarPage({ canViewTeam = false }: { canViewTeam?: boolean }) {
  const [tab, setTab] = useState<'mine' | 'team'>('mine');
  const [team, setTeam] = useState<LeaveRequestOut[]>([]);
  const [dayKey, setDayKey] = useState<string | null>(null);   // team tab: day whose people are listed
  const [who, setWho] = useState('');
  const [holidays, setHolidays] = useState<Record<string, string>>({});  // date -> name
  const today = useMemo(() => new Date(), []);
  const todayKey = toKey(today);
  const [view, setView] = useState({ y: today.getFullYear(), m: today.getMonth() });
  const [leaves, setLeaves] = useState<Leave[]>([]);        // leaves touching the visible grid
  const [upcoming, setUpcoming] = useState<Leave[]>([]);    // next 12 months
  const [balance, setBalance] = useState<BalanceItem[]>([]);
  const [markDate, setMarkDate] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [toast, setToast] = useState('');
  const [loadError, setLoadError] = useState('');

  const grid = useMemo(() => buildMonthGrid(view.y, view.m), [view]);

  const load = useCallback(async () => {
    try {
      const yearEnd = toKey(new Date(today.getFullYear() + 1, today.getMonth(), today.getDate()));
      const [g, up, bal] = await Promise.all([
        listLeaves(grid[0].key, grid[grid.length - 1].key),
        listLeaves(todayKey, yearEnd),
        getBalance(view.y),
      ]);
      setLeaves(g); setUpcoming(up); setBalance(bal); setLoadError('');
      try {
        const h = await holidaysApi.list(grid[0].key, grid[grid.length - 1].key);
        setHolidays(Object.fromEntries(h.holidays.map((x: HolidayOut) => [x.date, x.name])));
      } catch { setHolidays({}); }
      if (canViewTeam) setTeam(await leavesApi.team(grid[0].key, grid[grid.length - 1].key));
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Unknown error');
    }
  }, [grid, todayKey, today, view.y, canViewTeam]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(''), 2600);
    return () => clearTimeout(t);
  }, [toast]);

  const step = (n: number) => setView(({ y, m }) => {
    const d = new Date(y, m + n, 1);
    return { y: d.getFullYear(), m: d.getMonth() };
  });

  async function remove(id: string) {
    if (confirmId !== id) { setConfirmId(id); return; }
    setConfirmId(null);
    try { await deleteLeave(id); setToast('Leave removed'); void load(); } catch (e) { setToast(e instanceof Error ? e.message : 'Could not remove'); }
  }

  const isTeam = canViewTeam && tab === 'team';
  const people = useMemo(() => [...new Map(team.map((t) => [t.user_id, t.user_name])).entries()].sort((a, b) => a[1].localeCompare(b[1])), [team]);
  const teamShown = useMemo(() => (who ? team.filter((t) => t.user_id === who) : team), [team, who]);
  const teamOn = (key: string) => teamShown.filter((t) => t.from_date <= key && key <= t.to_date);

  return (
    <div className="lc-root">
      <div className="lc-wrap">
        {canViewTeam && (
          <div className="lc-tabs" role="tablist">
            {([['mine', 'My Calendar'], ['team', 'Team Calendar']] as const).map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} className={`lc-tab${tab === id ? ' lc-tab-on' : ''}`}
                onClick={() => { setTab(id); setDayKey(null); }}>{label}</button>
            ))}
          </div>
        )}
        <div className="lc-bar">
          <button className="lc-icon" aria-label="Previous month" onClick={() => step(-1)}>‹</button>
          <h2>{MONTHS[view.m]} {view.y}</h2>
          <button className="lc-icon" aria-label="Next month" onClick={() => step(1)}>›</button>
          <button className="lc-link" onClick={() => setView({ y: today.getFullYear(), m: today.getMonth() })}>Today</button>
          <span className="lc-spacer" />
          {isTeam ? (
            <select aria-label="Person" className="lc-btn" value={who} onChange={(e) => setWho(e.target.value)}>
              <option value="">Everyone</option>
              {people.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          ) : (
            <>
              <button className="lc-btn" onClick={() => setImporting(true)}>Import .xlsx</button>
              <button className="lc-btn lc-primary" onClick={() => setMarkDate(todayKey)}>Mark leave</button>
            </>
          )}
        </div>

        {loadError && <div className="lc-alert" role="alert" style={{ marginBottom: 12 }}>Could not load leaves: {loadError}</div>}

        <div className="lc-layout">
          <div className="lc-card lc-cal">
            <div className="lc-cal-head">{WEEKDAYS.map((d) => <div key={d}>{d}</div>)}</div>
            <div className="lc-cal-body">
              {grid.map((c) => {
                const ls = leavesOn(leaves, c.key);
                if (isTeam) {
                  const ts = teamOn(c.key);
                  return (
                    <button
                      key={c.key}
                      type="button"
                      className={`lc-cell${c.weekend ? ' lc-we' : ''}${c.inMonth ? '' : ' lc-out'}${c.key === todayKey ? ' lc-today' : ''}${holidays[c.key] ? ' lc-hol' : ''}`}
                      aria-label={`${c.key}${ts.length ? `, ${ts.length} on leave` : ''}`}
                      onClick={() => ts.length && setDayKey(c.key)}
                    >
                      <span className="lc-num">{c.date.getDate()}</span>
                      {holidays[c.key] && <span className="lc-holname" title={holidays[c.key]}>{holidays[c.key]}</span>}
                      <div className="lc-chips">
                        {ts.slice(0, 3).map((l) => (
                          <div key={l.id} className={`lc-chip${l.status === 'pending' ? ' lc-pend' : ''}`} style={color(l.leave_type)}
                            title={`${l.user_name} · ${LEAVE_TYPES[l.leave_type].label} · ${partLabel(l.day_part)} · ${l.status}`}>
                            <span>{l.user_name}</span>
                            {l.day_part !== 'full' && <span className="lc-half">½</span>}
                          </div>
                        ))}
                      </div>
                      {ts.length > 3 && <div className="lc-more">+{ts.length - 3} more</div>}
                    </button>
                  );
                }
                return (
                  <button
                    key={c.key}
                    type="button"
                    className={`lc-cell${c.weekend ? ' lc-we' : ''}${c.inMonth ? '' : ' lc-out'}${c.key === todayKey ? ' lc-today' : ''}${holidays[c.key] ? ' lc-hol' : ''}`}
                    aria-label={`${c.key}${ls.length ? `, ${ls.length} leave` : ''}`}
                    onClick={() => setMarkDate(c.key)}
                  >
                    <span className="lc-num">{c.date.getDate()}</span>
                      {holidays[c.key] && <span className="lc-holname" title={holidays[c.key]}>{holidays[c.key]}</span>}
                    <div className="lc-chips">
                      {ls.slice(0, 3).map((l) => (
                        <div key={l.id} className={`lc-chip${l.status === 'pending' ? ' lc-pend' : ''}${l.status === 'rejected' ? ' lc-rej' : ''}`} style={color(l.leave_type)}
                          title={`${LEAVE_TYPES[l.leave_type].label} · ${partLabel(l.day_part)}${l.reason ? ` · ${l.reason}` : ''} · ${l.status}`}>
                          <span>{LEAVE_TYPES[l.leave_type].short}</span>
                          {l.day_part !== 'full' && <span className="lc-half">½</span>}
                        </div>
                      ))}
                    </div>
                    {ls.length > 3 && <div className="lc-more">+{ls.length - 3} more</div>}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lc-rail">
            {isTeam ? (
              <section className="lc-card lc-pad">
                <h3 className="lc-label">Out this month</h3>
                {(() => {
                  const first = grid.find((g) => g.inMonth)!.key;
                  const last = [...grid].reverse().find((g) => g.inMonth)!.key;
                  const rows = teamShown.filter((t) => t.to_date >= first && t.from_date <= last);
                  return rows.length === 0 ? <p className="lc-empty">No one is on leave this month.</p> : (
                    <ul className="lc-list">
                      {rows.map((l) => (
                        <li key={l.id} style={color(l.leave_type)}>
                          <span className="lc-dot" />
                          <div className="lc-li-body">
                            <div className="lc-li-d">{l.user_name}</div>
                            <div className="lc-li-s">
                              {rangeLabel(l)} · {LEAVE_TYPES[l.leave_type].label}{l.day_part !== 'full' ? ` · ${partLabel(l.day_part)}` : ''}
                            </div>
                            <div className={`lc-status lc-st-${l.status}`}>{l.status === 'pending' ? 'Awaiting approval' : 'Approved'}</div>
                          </div>
                          <span className="lc-mono lc-days">{l.days}d</span>
                        </li>
                      ))}
                    </ul>
                  );
                })()}
              </section>
            ) : (<>
            <section className="lc-card lc-pad">
              <h3 className="lc-label">Leave balance, {view.y}</h3>
              <div className="lc-bal">
                {balance.map((b) => (
                  <div key={b.leave_type} style={color(b.leave_type)}>
                    <div className="lc-bal-t"><span>{b.label}</span><span className="lc-mono">{b.used}{b.quota ? ` / ${b.quota}` : ''} d</span></div>
                    <div className="lc-track"><div style={{ width: `${b.quota ? Math.min(100, (b.used / b.quota) * 100) : b.used ? 100 : 0}%` }} /></div>
                  </div>
                ))}
              </div>
            </section>

            <section className="lc-card lc-pad">
              <h3 className="lc-label">Upcoming leaves</h3>
              {upcoming.length === 0
                ? <p className="lc-empty">No upcoming leaves. Click a date or use Mark leave.</p>
                : (
                  <ul className="lc-list">
                    {upcoming.map((l) => (
                      <li key={l.id} style={color(l.leave_type)}>
                        <span className="lc-dot" />
                        <div className="lc-li-body">
                          <div className="lc-li-d">{rangeLabel(l)}</div>
                          <div className="lc-li-s">
                            {LEAVE_TYPES[l.leave_type].label}{l.day_part !== 'full' ? ` · ${partLabel(l.day_part)}` : ''}{l.reason ? ` · ${l.reason}` : ''}
                          </div>
                          <div className={`lc-status lc-st-${l.status}`}>
                            {l.status === 'pending' ? 'Awaiting approval' : l.status === 'approved' ? 'Approved' : 'Rejected'}
                            {l.reviewed_by_name && l.status !== 'pending' ? ` by ${l.reviewed_by_name}` : ''}
                            {l.status === 'rejected' && l.review_note ? ` — ${l.review_note}` : ''}
                          </div>
                          <button className={`lc-rm${confirmId === l.id ? ' lc-sure' : ''}`} onClick={() => void remove(l.id)}>
                            {confirmId === l.id ? 'Confirm remove' : 'Remove'}
                          </button>
                        </div>
                        <span className="lc-mono lc-days">{l.days}d</span>
                      </li>
                    ))}
                  </ul>
                )}
            </section>
            </>)}
          </div>
        </div>
      </div>

      {dayKey && (
        <div className="lc-overlay" role="dialog" aria-modal="true" onClick={() => setDayKey(null)}>
          <div className="lc-card lc-pad lc-daybox" onClick={(e) => e.stopPropagation()}>
            <h3 className="lc-label">{dayKey}</h3>
            <ul className="lc-list">
              {teamOn(dayKey).map((l) => (
                <li key={l.id} style={color(l.leave_type)}>
                  <span className="lc-dot" />
                  <div className="lc-li-body">
                    <div className="lc-li-d">{l.user_name} <span className="lc-mono">({initials(l.user_name)})</span></div>
                    <div className="lc-li-s">{LEAVE_TYPES[l.leave_type].label} · {partLabel(l.day_part)}{l.reason ? ` · ${l.reason}` : ''}</div>
                    <div className={`lc-status lc-st-${l.status}`}>{l.status === 'pending' ? 'Awaiting approval' : 'Approved'}</div>
                  </div>
                </li>
              ))}
            </ul>
            <button className="lc-btn" onClick={() => setDayKey(null)}>Close</button>
          </div>
        </div>
      )}

      {markDate && (
        <MarkLeaveModal
          initialDate={markDate}
          existing={leaves}
          onClose={() => setMarkDate(null)}
          onSaved={(l) => { setMarkDate(null); setToast(`Leave saved: ${rangeLabel(l)}`); void load(); }}
        />
      )}
      {importing && (
        <ImportModal
          onClose={() => setImporting(false)}
          onImported={(r) => { setImporting(false); setToast(`${r.imported} leave${r.imported === 1 ? '' : 's'} imported`); void load(); }}
        />
      )}
      {toast && <div className="lc-toast" role="status">{toast}</div>}
    </div>
  );
}
