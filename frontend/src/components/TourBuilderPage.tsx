import { useEffect, useMemo, useState } from "react";
import { tourApi, apiMessage, type TourConfig, type TourRole, type TourStep } from "../lib/api";
import { Panel, FilterTabs } from "../lib/ui";
import { textProblem } from "../lib/inputGuard";
import ProductTour from "./ProductTour";
import { DRAFT_KEY, PICKED_KEY, PICK_KEY, ssDel, ssGet, ssSet } from "../lib/tourSelector";

export interface TourTarget { id: string; label: string }

const ROLES: { role: TourRole; label: string }[] = [
  { role: "admin", label: "Admin" },
  { role: "manager", label: "Manager" },
  { role: "employee", label: "Employee" },
];
const MAX_STEPS = 30;
const TITLE_MAX = 120;
const MESSAGE_MAX = 600;

interface Draft { enabled: boolean; steps: (TourStep & { hint?: string })[] }
const clone = (d: Draft): Draft => ({ enabled: d.enabled, steps: d.steps.map((s) => ({ ...s })) });
const same = (a: Draft, b: Draft) =>
  a.enabled === b.enabled && a.steps.length === b.steps.length &&
  a.steps.every((s, n) => s.target === b.steps[n].target && s.enabled === b.steps[n].enabled && (s.page || "") === (b.steps[n].page || "") && (s.selector || "") === (b.steps[n].selector || "") && s.title === b.steps[n].title && s.message === b.steps[n].message);

const isField = (s: TourStep) => !!(s.page || s.selector);

function stepProblem(s: TourStep): string | null {
  if (!s.title.trim()) return "Give this step a title.";
  if (isField(s) && !s.selector) return "Pick the field on the page this step should point at.";
  return textProblem(s.title, "Title") ?? textProblem(s.message, "Message", false);
}

/**
 * Superuser only. Build the product tour each role sees: pick sidebar items, write the bubble text,
 * put the steps in order. `targets` lists the sidebar items each role actually has.
 */
export default function TourBuilderPage({ targets, onNavigate }: { targets: Record<TourRole, TourTarget[]>; onNavigate: (page: string) => void }) {
  const [role, setRole] = useState<TourRole>("admin");
  const [saved, setSaved] = useState<Record<TourRole, Draft> | null>(null);
  const [drafts, setDrafts] = useState<Record<TourRole, Draft> | null>(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [previewing, setPreviewing] = useState(false);

  useEffect(() => {
    tourApi.config().then((rows: TourConfig[]) => {
      const m = {} as Record<TourRole, Draft>;
      for (const r of ROLES) {
        const row = rows.find((x) => x.role === r.role);
        m[r.role] = { enabled: row ? row.enabled : true, steps: (row?.steps ?? []).map((s) => ({ target: s.target, title: s.title, message: s.message, enabled: s.enabled !== false, page: s.page || "", selector: s.selector || "" })) };
      }
      setSaved(m);
      // Coming back from picking a field on another page: restore the unsaved work and apply the pick.
      const back = ssGet<{ role: TourRole; drafts: Record<TourRole, Draft> }>(DRAFT_KEY);
      const picked = ssGet<{ role: TourRole; index: number; page: string; selector: string; hint: string }>(PICKED_KEY);
      ssDel(DRAFT_KEY); ssDel(PICKED_KEY); ssDel(PICK_KEY);
      if (back && back.drafts) {
        const d = clone2(back.drafts);
        if (picked && d[picked.role]?.steps[picked.index]) {
          d[picked.role].steps[picked.index] = { ...d[picked.role].steps[picked.index], target: "", page: picked.page, selector: picked.selector, hint: picked.hint };
        }
        setDrafts(d);
        setRole(back.role);
      } else {
        setDrafts(clone2(m));
      }
    }).catch((e) => setLoadError(apiMessage(e, "Couldn't load the tours.")));
  }, []);

  const labelOf = useMemo(() => {
    const m: Record<string, string> = {};
    for (const t of targets[role]) m[t.id] = t.label;
    return m;
  }, [targets, role]);

  if (loadError) return <p className="text-sm text-danger">{loadError}</p>;
  if (!drafts || !saved) return <p className="text-sm text-ink-soft">Loading…</p>;

  const draft = drafts[role];
  const dirty = (r: TourRole) => !same(drafts[r], saved[r]);
  const problems = draft.steps.map(stepProblem);
  const firstProblem = problems.find((p) => p) ?? null;
  const canSave = dirty(role) && !firstProblem && !busy;

  const update = (fn: (d: Draft) => Draft) => {
    setMessage(null);
    setDrafts((all) => (all ? { ...all, [role]: fn(all[role]) } : all));
  };
  const patch = (n: number, p: Partial<Draft["steps"][number]>) =>
    update((d) => ({ ...d, steps: d.steps.map((s, k) => (k === n ? { ...s, ...p } : s)) }));
  const move = (n: number, dir: -1 | 1) =>
    update((d) => {
      const steps = d.steps.slice();
      const j = n + dir;
      if (j < 0 || j >= steps.length) return d;
      [steps[n], steps[j]] = [steps[j], steps[n]];
      return { ...d, steps };
    });
  const remove = (n: number) => update((d) => ({ ...d, steps: d.steps.filter((_, k) => k !== n) }));
  const add = () =>
    update((d) => (d.steps.length >= MAX_STEPS ? d : { ...d, steps: [...d.steps, { target: "", title: "", message: "", enabled: true, page: "", selector: "" }] }));
  const suggest = () =>
    update((d) => {
      const used = new Set(d.steps.map((s) => s.target));
      const extra = targets[role]
        .filter((t) => !used.has(t.id))
        .slice(0, MAX_STEPS - d.steps.length)
        .map((t) => ({ target: t.id, title: t.label, message: `This is where you open ${t.label}.`, enabled: true, page: "", selector: "" }));
      return { ...d, steps: [...d.steps, ...extra] };
    });

  const save = async () => {
    setBusy(true); setMessage(null);
    try {
      const out = await tourApi.saveRole(role, draft.enabled, draft.steps);
      const fresh: Draft = { enabled: out.enabled, steps: out.steps.map((s, k) => ({ target: s.target, title: s.title, message: s.message, enabled: s.enabled !== false, page: s.page || "", selector: s.selector || "", hint: draft.steps[k]?.selector === s.selector ? draft.steps[k]?.hint : undefined })) };
      setSaved((s) => (s ? { ...s, [role]: fresh } : s));
      setDrafts((d) => (d ? { ...d, [role]: clone(fresh) } : d));
      setMessage({ ok: true, text: "Saved. People see this tour the next time they sign in." });
    } catch (e) {
      setMessage({ ok: false, text: apiMessage(e, "Couldn't save the tour.") });
    } finally { setBusy(false); }
  };
  // Leave for the chosen page; the floating picker there sends the person back with the field they clicked.
  const startPick = (n: number) => {
    const pg = draft.steps[n].page;
    if (!pg) return;
    ssSet(DRAFT_KEY, { role, drafts });
    ssSet(PICK_KEY, { role, index: n, page: pg });
    onNavigate(pg);
  };
  const discard = () => { setMessage(null); setDrafts((d) => (d ? { ...d, [role]: clone(saved[role]) } : d)); };

  const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
  const label = "text-[11px] font-medium text-ink-soft";
  const roleLabel = ROLES.find((r) => r.role === role)!.label;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-ink">Product tour</h2>
        <p className="text-sm text-ink-soft mt-0.5">
          Build the walkthrough each role sees after signing in. It points at sidebar items, in the order you set, until the person turns it off in their profile.
        </p>
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        <FilterTabs
          options={ROLES.map((r) => r.label)}
          value={roleLabel}
          onChange={(v) => setRole(ROLES.find((r) => r.label === v)!.role)}
          counts={Object.fromEntries(ROLES.filter((r) => dirty(r.role)).map((r) => [r.label, 1]))}
        />
      </div>

      <Panel
        title={`${roleLabel} tour`}
        subtitle={`${draft.steps.length} step${draft.steps.length === 1 ? "" : "s"}${draft.steps.some((s) => s.enabled === false) ? ` (${draft.steps.filter((s) => s.enabled === false).length} switched off)` : ""}. ${dirty(role) ? "Unsaved changes." : "Saved."}`}
        right={
          <label className="flex items-center gap-2 text-xs text-ink">
            <input type="checkbox" checked={draft.enabled} onChange={(e) => update((d) => ({ ...d, enabled: e.target.checked }))} />
            Show this tour to {roleLabel.toLowerCase()}s
          </label>
        }
      >
        <div className="p-5 space-y-3">
          {draft.steps.length === 0 && (
            <p className="text-sm text-ink-soft">No steps yet. Add one, or start from the suggested steps for this role's menu.</p>
          )}

          {draft.steps.map((s, n) => (
            <div key={n} data-testid="tour-step" className={`rounded-lg border border-line p-3 bg-paper/40 ${s.enabled === false ? "opacity-60" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <span className="text-xs font-semibold text-ink">Step {n + 1}</span>
                  <label className="flex items-center gap-1.5 text-xs text-ink-soft">
                    <input type="checkbox" aria-label={`Step ${n + 1} enabled`} checked={s.enabled !== false} onChange={(e) => patch(n, { enabled: e.target.checked })} />
                    {s.enabled === false ? "Off" : "On"}
                  </label>
                </div>
                <div className="flex items-center gap-1">
                  <button type="button" aria-label={`Move step ${n + 1} up`} disabled={n === 0} onClick={() => move(n, -1)}
                    className="h-7 w-7 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↑</button>
                  <button type="button" aria-label={`Move step ${n + 1} down`} disabled={n === draft.steps.length - 1} onClick={() => move(n, 1)}
                    className="h-7 w-7 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↓</button>
                  <button type="button" aria-label={`Remove step ${n + 1}`} onClick={() => remove(n)}
                    className="h-7 px-2 rounded-md border border-line text-xs text-danger hover:bg-paper">Remove</button>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 mt-2">
                <label className="block">
                  <span className={label}>Points at</span>
                  <select
                    aria-label={`Step ${n + 1} points at`} className={input}
                    value={isField(s) ? "__field__" : s.target}
                    onChange={(e) => {
                      const v = e.target.value;
                      if (v === "__field__") patch(n, { target: "", page: s.page || targets[role][0]?.id || "", selector: "", hint: undefined });
                      else patch(n, { target: v, page: "", selector: "", hint: undefined });
                    }}
                  >
                    <option value="">Nothing (centred message)</option>
                    {targets[role].map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                    {s.target && !labelOf[s.target] && <option value={s.target}>{s.target} (not in this menu)</option>}
                    <option value="__field__">A field inside a page…</option>
                  </select>
                </label>
                <label className="block">
                  <span className={label}>Title</span>
                  <input aria-label={`Step ${n + 1} title`} className={input} value={s.title} maxLength={TITLE_MAX} onChange={(e) => patch(n, { title: e.target.value })} />
                </label>
              </div>
              {isField(s) && (
                <div className="mt-3 rounded-md border border-line bg-surface p-3 flex items-end gap-3 flex-wrap" data-testid="field-picker">
                  <label className="block">
                    <span className={label}>On page</span>
                    <select aria-label={`Step ${n + 1} page`} className="mt-1 h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
                      value={s.page} onChange={(e) => patch(n, { page: e.target.value, selector: "", hint: undefined })}>
                      {targets[role].map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                    </select>
                  </label>
                  <button type="button" onClick={() => startPick(n)}
                    className="h-9 px-3 rounded-md bg-primary text-primary-foreground text-sm font-semibold">
                    {s.selector ? "Pick a different field" : "Pick the field on the page"}
                  </button>
                  <p className="text-xs text-ink-soft min-w-0 break-words" aria-live="polite">
                    {s.selector ? <>Pointing at <span className="font-medium text-ink">{s.hint || s.selector}</span></> : "Opens that page; click the field you want highlighted."}
                  </p>
                </div>
              )}
              <label className="block mt-3">
                <span className={label}>Message <span className="text-ink-soft/70">({s.message.length}/{MESSAGE_MAX})</span></span>
                <textarea aria-label={`Step ${n + 1} message`} rows={2} maxLength={MESSAGE_MAX}
                  className="mt-1 w-full px-2.5 py-2 rounded-md border border-line text-sm text-ink bg-surface"
                  value={s.message} onChange={(e) => patch(n, { message: e.target.value })} />
              </label>
              {problems[n] && <p className="mt-1 text-xs text-danger">{problems[n]}</p>}
            </div>
          ))}

          <div className="flex items-center gap-2 flex-wrap">
            <button type="button" onClick={add} disabled={draft.steps.length >= MAX_STEPS}
              className="h-9 px-3 rounded-md border border-line text-sm font-medium text-ink hover:bg-paper disabled:opacity-50">Add step</button>
            <button type="button" onClick={suggest} disabled={draft.steps.length >= MAX_STEPS}
              className="h-9 px-3 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper disabled:opacity-50">Add suggested steps</button>
            <button type="button" onClick={() => setPreviewing(true)} disabled={draft.steps.every((s) => s.enabled === false) || !!firstProblem}
              className="h-9 px-3 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper disabled:opacity-50">Preview</button>
          </div>
          <p className="text-[11px] text-ink-soft">Fields are picked on your own screens, so a page that looks different for the {roleLabel.toLowerCase()} role may not contain the field (such steps are skipped for them). Preview runs on your own menu, so items only the {roleLabel.toLowerCase()} role has appear as centred messages.</p>
        </div>

        <div className="px-5 py-3 border-t border-line flex items-center gap-3 flex-wrap">
          <button type="button" onClick={save} disabled={!canSave}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50">
            {busy ? "Saving…" : "Save tour"}
          </button>
          <button type="button" onClick={discard} disabled={!dirty(role) || busy}
            className="h-9 px-3 rounded-md border border-line text-sm text-ink-soft hover:bg-paper disabled:opacity-50">Discard changes</button>
          {message && <p role="status" className={`text-sm ${message.ok ? "text-ink-soft" : "text-danger"}`}>{message.text}</p>}
        </div>
      </Panel>

      {previewing && <ProductTour steps={draft.steps.filter((s) => s.enabled !== false)} preview onClose={() => setPreviewing(false)} />}
    </div>
  );
}

function clone2(m: Record<TourRole, Draft>): Record<TourRole, Draft> {
  return { admin: clone(m.admin), manager: clone(m.manager), employee: clone(m.employee) };
}
