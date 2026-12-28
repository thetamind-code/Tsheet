// "Start free trial" button + request form, for the public landing page.
// Renders nothing while trials are switched off (Trial Requests → Trial settings), so it can sit on the page permanently.
// Usage:  <TrialCta />   or   <TrialCta label="Try it free" variant="outline" />
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../lib/api";
import { trialApi, type TrialForm } from "../lib/trialApi";
import { CheckIcon, XIcon } from "../lib/ui";

let cachedEnabled: boolean | null = null;

export function useTrialsEnabled(): boolean {
  const [enabled, setEnabled] = useState<boolean>(cachedEnabled ?? false);
  useEffect(() => {
    if (cachedEnabled !== null) return;
    let alive = true;
    trialApi.config().then((c) => { cachedEnabled = c.enabled; if (alive) setEnabled(c.enabled); }).catch(() => {});
    return () => { alive = false; };
  }, []);
  return enabled;
}

const field = "w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all";
const label = "block text-xs font-medium text-ink-soft mb-1.5";

export function StartTrialModal({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState<TrialForm>({ full_name: "", email: "", company: "", phone: "", team_size: 5, message: "", website: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const set = <K extends keyof TrialForm>(k: K, v: TrialForm[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!form.full_name.trim() || !form.company.trim() || !form.email.trim()) {
      setError("Please fill in your name, work email and company.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await trialApi.submit({ ...form, team_size: Math.max(1, Number(form.team_size) || 1) });
      setDone(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't send your request. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-black/40" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label="Start your free trial" className="w-full max-w-[440px] max-h-[92vh] overflow-y-auto bg-surface rounded-lg border border-line shadow-xl">
        <div className="flex items-start justify-between gap-3 px-6 pt-5 pb-3">
          <div>
            <h2 className="text-lg font-semibold text-ink">Start your free trial</h2>
            <p className="text-xs text-ink-soft mt-0.5">Tell us a little about you. We review each request and email you when it's approved.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="text-ink-soft hover:text-ink p-1"><XIcon /></button>
        </div>

        {done ? (
          <div className="px-6 pb-6 pt-2">
            <div className="flex items-start gap-3 rounded-md bg-success-bg text-success px-3 py-3 text-sm leading-relaxed">
              <span className="mt-0.5"><CheckIcon /></span>
              <span>{done}</span>
            </div>
            <button onClick={onClose} className="mt-5 w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors">Done</button>
          </div>
        ) : (
          <form onSubmit={submit} className="px-6 pb-6 space-y-3.5" noValidate>
            <div>
              <label className={label} htmlFor="trial-name">Your name</label>
              <input id="trial-name" ref={first} className={field} value={form.full_name} maxLength={120} autoComplete="name" onChange={(e) => set("full_name", e.target.value)} />
            </div>
            <div>
              <label className={label} htmlFor="trial-email">Work email</label>
              <input id="trial-email" type="email" className={field} value={form.email} maxLength={255} autoComplete="email" placeholder="you@company.com" onChange={(e) => set("email", e.target.value)} />
            </div>
            <div>
              <label className={label} htmlFor="trial-company">Company</label>
              <input id="trial-company" className={field} value={form.company} maxLength={120} autoComplete="organization" onChange={(e) => set("company", e.target.value)} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className={label} htmlFor="trial-size">People who'll use it</label>
                <input id="trial-size" type="number" min={1} max={100000} className={field} value={form.team_size} onChange={(e) => set("team_size", Number(e.target.value))} />
              </div>
              <div>
                <label className={label} htmlFor="trial-phone">Phone (optional)</label>
                <input id="trial-phone" type="tel" className={field} value={form.phone} maxLength={40} autoComplete="tel" onChange={(e) => set("phone", e.target.value)} />
              </div>
            </div>
            <div>
              <label className={label} htmlFor="trial-msg">Anything we should know? (optional)</label>
              <textarea id="trial-msg" rows={3} maxLength={500} value={form.message} onChange={(e) => set("message", e.target.value)} className="w-full px-3 py-2 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary resize-none" />
            </div>
            {/* Honeypot: hidden from people, bots tend to fill it in. */}
            <div aria-hidden="true" style={{ position: "absolute", left: "-10000px", width: 1, height: 1, overflow: "hidden" }}>
              <label>Website<input tabIndex={-1} autoComplete="off" value={form.website} onChange={(e) => set("website", e.target.value)} /></label>
            </div>
            {error && <div role="alert" className="px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{error}</div>}
            <button type="submit" disabled={busy} className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60">
              {busy ? "Sending…" : "Request free trial"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

export default function TrialCta({ label: text = "Start free trial", variant = "primary", size = "md", className = "" }: { label?: string; variant?: "primary" | "outline"; size?: "md" | "lg"; className?: string }) {
  const enabled = useTrialsEnabled();
  const [open, setOpen] = useState(false);
  if (!enabled) return null;
  const look = variant === "primary"
    ? "bg-primary text-primary-foreground hover:bg-primary-hover"
    : "border border-line bg-surface text-ink hover:bg-paper";
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className={`${size === "lg" ? "h-11 px-6" : "h-10 px-5"} rounded-md text-sm font-semibold transition-colors ${look} ${className}`}>{text}</button>
      {open && <StartTrialModal onClose={() => setOpen(false)} />}
    </>
  );
}
