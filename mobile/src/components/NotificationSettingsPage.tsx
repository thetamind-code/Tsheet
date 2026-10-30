// Admin page: switch each notification on or off, choose whether it is also emailed, and tune the
// timing of the overdue reminders. A superuser can edit the global default or any one organization;
// an admin tied to an organization edits that organization.
import { useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, notificationSettingsApi, type NotificationSetting, type NotificationSettings } from "../lib/api";

function Switch({ on, onChange, disabled, label }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${on ? "bg-primary" : "bg-line"}`}
    >
      <span className={`inline-block h-4 w-4 rounded-full bg-surface shadow transition-transform ${on ? "translate-x-[18px]" : "translate-x-0.5"}`} />
    </button>
  );
}

function ParamInput({ setting, busy, onSave }: { setting: NotificationSetting; busy: boolean; onSave: (params: Record<string, number>) => void }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  useEffect(() => setDraft({}), [setting]);
  if (setting.params.length === 0) return null;
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-3 items-end">
      {setting.params.map((p) => {
        const shown = draft[p.key] ?? String(p.value);
        const commit = () => {
          if (draft[p.key] === undefined) return;
          const n = Number(draft[p.key]);
          if (Number.isFinite(n) && n !== p.value) onSave({ [p.key]: n });
          else setDraft((d) => { const { [p.key]: _drop, ...rest } = d; return rest; });
        };
        return (
          <label key={p.key} className="block text-xs text-ink-soft">
            <span className="block mb-1">{p.label}</span>
            <input
              type="number"
              min={p.min}
              max={p.max}
              value={shown}
              disabled={busy || !setting.enabled}
              onChange={(e) => setDraft((d) => ({ ...d, [p.key]: e.target.value }))}
              onBlur={commit}
              onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
              className="w-24 h-8 px-2 rounded-md border border-line bg-surface text-sm text-ink disabled:opacity-50"
            />
            {p.unit && <span className="ml-1.5">{p.unit}</span>}
          </label>
        );
      })}
    </div>
  );
}

export default function NotificationSettingsPage() {
  const [data, setData] = useState<NotificationSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [runMsg, setRunMsg] = useState<string | null>(null);

  function load(scope?: string) {
    notificationSettingsApi.get(scope).then(setData).catch(() => setError("Couldn't load notification settings."));
  }
  useEffect(() => load(), []);

  async function act(typeKey: string, fn: () => Promise<NotificationSettings>) {
    setBusy(typeKey);
    setError(null);
    try {
      setData(await fn());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save that change.");
    } finally {
      setBusy(null);
    }
  }

  // "Send now" on one reminder: goes to everyone it applies to in the organization being viewed, right away.
  async function sendNow(typeKey: string, name: string) {
    setBusy(`send:${typeKey}`);
    setRunMsg(null);
    setError(null);
    try {
      const r = await notificationSettingsApi.runChecks({ type_key: typeKey, scope: data?.scope, force: true });
      const n = r.created[typeKey] ?? 0;
      setRunMsg(n ? `${name}: sent ${n} notification${n === 1 ? "" : "s"}.` : `${name}: nobody to notify right now.`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't send.");
    } finally {
      setBusy(null);
    }
  }

  async function runNow() {
    setBusy("run");
    setRunMsg(null);
    try {
      const r = await notificationSettingsApi.runChecks({ scope: data?.scope });
      const total = Object.values(r.created).reduce((a, b) => a + b, 0);
      setRunMsg(total ? `Sent ${total} reminder${total === 1 ? "" : "s"}.` : "Nothing is overdue right now (or reminders were already sent recently).");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't run the checks.");
    } finally {
      setBusy(null);
    }
  }

  if (!data) return <p className="text-sm text-ink-soft">{error ?? "Loading…"}</p>;

  const isOrg = data.scope !== "global";
  const categories = Array.from(new Set(data.settings.map((s) => s.category)));

  return (
    <div className="max-w-4xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-ink">Notifications</h2>
          <p className="text-sm text-ink-soft mt-0.5">
            Choose which notifications people receive{isOrg ? ` in ${data.scope_name}` : ""}. Turned-off notifications are not sent at all.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {data.can_change_scope && (
            <select
              value={data.scope}
              onChange={(e) => load(e.target.value)}
              className="h-9 px-2 rounded-md border border-line bg-surface text-sm text-ink"
              aria-label="Settings for"
            >
              {data.scopes.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          )}
          <button
            onClick={runNow}
            disabled={busy === "run"}
            className="h-9 px-3 rounded-md border border-line bg-surface text-sm text-ink hover:bg-paper disabled:opacity-50"
          >
            {busy === "run" ? "Checking…" : "Run reminder checks now"}
          </button>
        </div>
      </div>

      {isOrg && data.can_change_scope && (
        <p className="text-xs text-ink-soft">
          Settings marked <b>Customized</b> apply only to this organization; the others follow the global default.
        </p>
      )}
      {error && <p className="text-sm text-danger">{error}</p>}
      {runMsg && <p className="text-sm text-success">{runMsg}</p>}

      {categories.map((cat) => (
        <Panel key={cat} title={cat} subtitle={cat === "Reminders" ? "Checked automatically about every 15 minutes." : undefined}>
          <ul className="divide-y divide-line">
            {data.settings.filter((s) => s.category === cat).map((s) => (
              <li key={s.type_key} className="px-5 py-4">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-medium text-ink">{s.name}</span>
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-paper text-ink-soft">To: {s.audience}</span>
                      {s.customized && <span className="text-[11px] px-1.5 py-0.5 rounded bg-primary-soft text-primary">Customized</span>}
                    </div>
                    <p className="text-xs text-ink-soft mt-1">{s.description}</p>
                  </div>
                  <div className="flex items-center gap-4 shrink-0">
                    <label className="flex items-center gap-2 text-xs text-ink-soft">
                      Email too
                      <Switch
                        on={s.email_enabled}
                        disabled={busy === s.type_key || !s.enabled}
                        label={`Also email: ${s.name}`}
                        onChange={(v) => act(s.type_key, () => notificationSettingsApi.update(s.type_key, data.scope, { email_enabled: v }))}
                      />
                    </label>
                    <label className="flex items-center gap-2 text-xs text-ink-soft">
                      {s.enabled ? "On" : "Off"}
                      <Switch
                        on={s.enabled}
                        disabled={busy === s.type_key}
                        label={`Enable: ${s.name}`}
                        onChange={(v) => act(s.type_key, () => notificationSettingsApi.update(s.type_key, data.scope, { enabled: v }))}
                      />
                    </label>
                  </div>
                </div>
                <ParamInput
                  setting={s}
                  busy={busy === s.type_key}
                  onSave={(params) => act(s.type_key, () => notificationSettingsApi.update(s.type_key, data.scope, { params }))}
                />
                {s.category === "Reminders" && (
                  <button
                    onClick={() => void sendNow(s.type_key, s.name)}
                    disabled={!s.enabled || busy === `send:${s.type_key}`}
                    title={s.enabled ? "Send this reminder now to everyone it applies to" : "Turn this notification on first"}
                    className="mt-2 mr-4 h-8 px-3 rounded-md border border-primary text-xs font-medium text-primary hover:bg-primary hover:text-primary-foreground transition-colors disabled:opacity-40 disabled:pointer-events-none"
                  >
                    {busy === `send:${s.type_key}` ? "Sending…" : "Send now"}
                  </button>
                )}
                {isOrg && s.customized && (
                  <button
                    onClick={() => act(s.type_key, () => notificationSettingsApi.reset(s.type_key, data.scope))}
                    className="mt-2 text-xs text-primary hover:text-primary-hover"
                  >
                    Reset to global default
                  </button>
                )}
              </li>
            ))}
          </ul>
        </Panel>
      ))}
    </div>
  );
}
