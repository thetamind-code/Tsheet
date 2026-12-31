import { Avatar, XIcon } from "../lib/ui";
import type { User } from "../lib/api";
import type { ApprovalLevels, ApproverUser } from "../lib/approvalApi";

export const MAX_APPROVAL_LEVELS = 5;
export const MAX_APPROVERS_PER_LEVEL = 10;

/** Every level needs someone, otherwise saving is refused by the server. */
export const approvalLevelsValid = (levels: ApprovalLevels): boolean => levels.every((l) => l.length > 0);

/**
 * The approval hierarchy of a project: Level 1, Level 2, ... Timesheet hours on the project are approved level by level;
 * any ONE person at a level is enough. No levels = the employee's reporting manager approves, as before.
 */
export default function ProjectApprovalLevelsEditor({ levels, onChange, candidates, disabled }: {
  levels: ApprovalLevels;
  onChange: (next: ApprovalLevels) => void;
  /** People who can be picked (anyone in the organization). */
  candidates: User[];
  disabled?: boolean;
}) {
  const setLevel = (i: number, people: ApproverUser[]) => onChange(levels.map((l, j) => (j === i ? people : l)));
  const move = (i: number, by: -1 | 1) => {
    const j = i + by;
    if (j < 0 || j >= levels.length) return;
    const next = [...levels];
    [next[i], next[j]] = [next[j], next[i]];
    onChange(next);
  };

  return (
    <div>
      <p className="text-xs text-ink-soft mb-3">
        Hours on this project are approved one level at a time: Level 1 first, then Level 2, and so on. Any <b>one</b> person at a
        level can approve it. With no levels, the employee's reporting manager approves.
      </p>

      {levels.length === 0 && <p className="text-sm text-ink-soft py-1">No approval levels — the reporting manager approves.</p>}

      <div className="space-y-2.5">
        {levels.map((people, i) => {
          const taken = new Set(people.map((p) => p.id));
          const options = candidates.filter((c) => !taken.has(c.id));
          return (
            <div key={i} className="rounded-md border border-line bg-surface px-3 py-2.5" data-testid={`approval-level-${i + 1}`}>
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-ink uppercase tracking-wide">Level {i + 1}</span>
                <span className="text-xs text-ink-soft">{i === 0 ? "approves first" : "after Level " + i}</span>
                <span className="flex-1" />
                <button type="button" disabled={disabled || i === 0} onClick={() => move(i, -1)} aria-label={`Move level ${i + 1} up`}
                  className="px-1.5 text-ink-soft hover:text-ink disabled:opacity-30">↑</button>
                <button type="button" disabled={disabled || i === levels.length - 1} onClick={() => move(i, 1)} aria-label={`Move level ${i + 1} down`}
                  className="px-1.5 text-ink-soft hover:text-ink disabled:opacity-30">↓</button>
                <button type="button" disabled={disabled} onClick={() => onChange(levels.filter((_, j) => j !== i))} aria-label={`Remove level ${i + 1}`}
                  className="text-ink-faint hover:text-danger p-0.5 disabled:opacity-40"><XIcon size={12} /></button>
              </div>

              <div className="flex flex-wrap items-center gap-2 mt-2">
                {people.map((p) => (
                  <span key={p.id} className="inline-flex items-center gap-1.5 h-7 pl-1.5 pr-2 rounded-full bg-paper border border-line text-xs text-ink">
                    <Avatar name={p.full_name} size={18} />
                    {p.full_name}
                    <button type="button" disabled={disabled} onClick={() => setLevel(i, people.filter((x) => x.id !== p.id))}
                      aria-label={`Remove ${p.full_name} from level ${i + 1}`} className="text-ink-faint hover:text-danger disabled:opacity-40"><XIcon size={10} /></button>
                  </span>
                ))}
                {people.length === 0 && <span className="text-xs text-danger">Add at least one approver, or remove this level.</span>}
                {people.length < MAX_APPROVERS_PER_LEVEL && (
                  <select
                    value="" disabled={disabled || options.length === 0} aria-label={`Add an approver to level ${i + 1}`}
                    onChange={(e) => {
                      const u = candidates.find((c) => c.id === e.target.value);
                      if (u) setLevel(i, [...people, { id: u.id, full_name: u.full_name, email: u.email }]);
                    }}
                    className="h-7 px-2 rounded-md border border-line text-xs text-ink-soft bg-surface focus:outline-none focus:border-primary"
                  >
                    <option value="">{options.length === 0 ? "No managers available" : "+ Add approver…"}</option>
                    {options.map((c) => <option key={c.id} value={c.id}>{c.full_name} · {c.email}</option>)}
                  </select>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {levels.length < MAX_APPROVAL_LEVELS && (
        <button type="button" disabled={disabled} onClick={() => onChange([...levels, []])}
          className="mt-3 h-8 px-3 rounded-md border border-line text-xs font-medium text-ink hover:bg-paper disabled:opacity-50">
          + Add level {levels.length + 1}
        </button>
      )}
    </div>
  );
}
