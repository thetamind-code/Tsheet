// Admin page: switch each notification on or off, choose whether it is also emailed, and tune the
// timing of the overdue reminders. A superuser can edit the global default or any one organization;
// an admin tied to an organization edits that organization.
import { useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, emailSenderApi, notificationSettingsApi, type EmailSenderOut, type NotificationSetting, type NotificationSettings } from "../lib/api";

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

const EMAIL_RE = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/;
const SOURCE_LABEL = { organization: "this organization's sender", global: "the global sender", system: "the server's default sender" } as const;

export function senderProblem(name: string, email: string, replyTo: string): string | null {
  if (!name.trim()) return "Enter a From name (for example your company name).";
  if (/[<>"\r\n]/.test(name)) return "The From name can't contain < > or quotes.";
  if (name.trim().length > 100) return "The From name must be 100 characters or fewer.";
  if (!EMAIL_RE.test(email.trim())) return "Enter a valid From address (name@company.com).";
  if (replyTo.trim() && !EMAIL_RE.test(replyTo.trim())) return "Enter a valid Reply-to address, or leave it empty.";
  return null;
}

/** Who notification emails come from. An organization's admin sets their own; the superuser sets the global default or any organization's. */
function EmailSenderPanel({ scope }: { scope: string }) {
  const [data, setData] = useState<EmailSenderOut | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [replyTo, setReplyTo] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const apply = (d: EmailSenderOut) => {
    setData(d);
    setName(d.customized ? d.from_name : d.effective.from_name);
    setEmail(d.customized ? d.from_email : d.effective.from_email);
    setReplyTo(d.customized ? d.reply_to ?? "" : d.effective.reply_to ?? "");
  };
  useEffect(() => {
    setData(null); setMsg(null); setLoadError(null);
    emailSenderApi.get(scope).then(apply).catch((e) => setLoadError(e instanceof ApiError ? e.message : "Couldn't load the email sender."));
  }, [scope]);

  if (loadError) return <p className="text-sm text-danger">{loadError}</p>;
  if (!data) return null;

  const problem = senderProblem(name, email, replyTo);
  const dirty = !data.customized || name.trim() !== data.from_name || email.trim() !== data.from_email || replyTo.trim() !== (data.reply_to ?? "");
  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key); setMsg(null);
    try { await fn(); } catch (e) { setMsg({ ok: false, text: e instanceof ApiError ? e.message : "That didn't work." }); } finally { setBusy(null); }
  };
  const save = () => run("save", async () => {
    apply(await emailSenderApi.save(data.scope, { from_name: name.trim(), from_email: email.trim(), reply_to: replyTo.trim() || null }));
    setMsg({ ok: true, text: "Saved. Notification emails now use this sender." });
  });
  const reset = () => run("reset", async () => { apply(await emailSenderApi.reset(data.scope)); setMsg({ ok: true, text: "Back to the default sender." }); });
  const test = () => run("test", async () => {
    const r = await emailSenderApi.sendTest(data.scope);
    setMsg({ ok: true, text: r.delivered ? `Test email sent to ${r.sent_to}. Check that it arrives (and isn't in spam).` : "Email delivery isn't set up on this server (SMTP_HOST is empty), so the test was only written to the server log." });
  });
  const isGlobal = data.scope === "global";
  const field = "mt-1 w-full h-9 px-2.5 rounded-md border border-line bg-surface text-sm text-ink";

  return (
    <Panel title="Email sender" subtitle={`Who notification emails come from${isGlobal ? " for every organization without its own sender" : ` in ${data.scope_name}`}.`}>
      <div className="px-5 py-4 space-y-4">
        <p className="text-xs text-ink-soft" data-testid="sender-effective">
          Right now emails use {SOURCE_LABEL[data.effective.source]}: <b>{data.effective.from_name} &lt;{data.effective.from_email}&gt;</b>
          {data.effective.reply_to ? <>, replies go to <b>{data.effective.reply_to}</b></> : null}.
        </p>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block text-xs text-ink-soft"><span>From name</span>
            <input aria-label="From name" className={field} value={name} maxLength={100} onChange={(e) => { setName(e.target.value); setMsg(null); }} /></label>
          <label className="block text-xs text-ink-soft"><span>From address</span>
            <input aria-label="From address" type="email" className={field} value={email} maxLength={254} onChange={(e) => { setEmail(e.target.value); setMsg(null); }} /></label>
          <label className="block text-xs text-ink-soft"><span>Reply-to address (optional)</span>
            <input aria-label="Reply-to address" type="email" className={field} value={replyTo} maxLength={254} onChange={(e) => { setReplyTo(e.target.value); setMsg(null); }} /></label>
        </div>
        <p className="text-xs text-ink-soft">
          Your mail provider must be allowed to send as the From address's domain (SPF/DKIM set up), or messages can be rejected or land in spam. Password-reset emails always use the server's own sender.
        </p>
        <div className="flex items-center gap-2 flex-wrap">
          <button type="button" onClick={save} disabled={!!busy || !!problem || !dirty} className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50">{busy === "save" ? "Saving…" : "Save sender"}</button>
          <button type="button" onClick={test} disabled={!!busy || !data.customized && !data.effective.from_email} title="Email yourself from this sender" className="h-9 px-3 rounded-md border border-line bg-surface text-sm text-ink hover:bg-paper disabled:opacity-50">{busy === "test" ? "Sending…" : "Send test email"}</button>
          {data.customized && <button type="button" onClick={reset} disabled={!!busy} className="text-xs text-primary hover:text-primary-hover">{isGlobal ? "Use the server's default sender" : "Reset to global default"}</button>}
          {problem && dirty && <span className="text-xs text-danger">{problem}</span>}
          {msg && <span role="status" className={`text-sm ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</span>}
        </div>
        {dirty && data.customized && <p className="text-xs text-ink-soft">Save the changes before sending a test: the test uses the saved sender.</p>}
      </div>
    </Panel>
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
      <EmailSenderPanel scope={data.scope} />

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
