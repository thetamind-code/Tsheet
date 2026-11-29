import { useEffect, useRef, useState } from "react";
import { apiMessage, productSettingsApi, API_BASE, type ProductLink, type ProductSettings, type ProductSettingsOut } from "../lib/api";
import { DEFAULT_PRODUCT_SETTINGS } from "../lib/useProductSettings";
import { textProblem } from "../lib/inputGuard";

const EMAIL_RE = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/;
// Same rule as the server: anchors, paths, http(s), mailto, tel. Never javascript: or data:.
const HREF_RE = /^(#[\w-]{1,60}|\/(?!\/)[^\s<>"']{0,280}|https?:\/\/[^\s<>"']{3,290}|mailto:[^\s<>"']{3,200}|tel:[+\d\-\s()]{3,30})$/i;
// Same rule as the server: https (http only for a local dev server), no login details, no spaces or query.
const APP_URL_RE = /^(https:\/\/[A-Za-z0-9.\-]+(:\d{1,5})?|http:\/\/(localhost|127\.0\.0\.1)(:\d{1,5})?)(\/[^\s<>"'@?#]*)?$/i;
const MAX_LINKS = 8;
const LOGO_MAX_MB = 1;
const LOGO_ACCEPT = ".svg,.png,.jpg,.jpeg,.webp,image/svg+xml,image/png,image/jpeg,image/webp";

export function settingsProblem(s: ProductSettings): string | null {
  if (!EMAIL_RE.test(s.contact_email.trim())) return "Enter a valid contact email address.";
  const url = s.app_url.trim().replace(/\/+$/, "");
  if (url.length > 200 || !APP_URL_RE.test(url)) return "Enter the application address, for example https://tsheet.yourcompany.com";
  for (const [k, v, max] of [["Log in button", s.login_label, 24], ["Main button", s.cta_label, 24], ["Web tab", s.web_tab_label, 24], ["Mobile tab", s.mobile_tab_label, 24], ["Gallery title", s.gallery_title, 60]] as const) {
    if (!v.trim()) return `${k} can't be empty.`;
    if (v.length > max) return `${k} must be ${max} characters or fewer.`;
    const t = textProblem(v, k); if (t) return t;
  }
  for (const [group, links] of [["Header menu", s.header_links], ["Footer", s.footer_links]] as const) {
    for (const [i, l] of links.entries()) {
      if (!l.label.trim()) return `${group} link ${i + 1} needs a name.`;
      if (l.label.length > 30) return `${group} link ${i + 1}: the name must be 30 characters or fewer.`;
      const t = textProblem(l.label, `${group} link ${i + 1} name`); if (t) return t;
      if (!HREF_RE.test(l.href.trim())) return `${group} link "${l.label || i + 1}": use #section, /path, https://…, mailto: or tel:.`;
    }
  }
  return null;
}

const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
const lab = "text-[11px] font-medium text-ink-soft";
const card = "rounded-lg border border-line bg-surface p-4 space-y-3";

function LinkEditor({ title, hint, links, onChange }: { title: string; hint: string; links: ProductLink[]; onChange: (l: ProductLink[]) => void }) {
  const set = (i: number, patch: Partial<ProductLink>) => onChange(links.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  const move = (i: number, d: -1 | 1) => { const j = i + d; if (j < 0 || j >= links.length) return; const c = [...links]; [c[i], c[j]] = [c[j], c[i]]; onChange(c); };
  return (
    <section className={card} aria-label={title}>
      <div><h3 className="text-sm font-semibold text-ink">{title}</h3><p className="text-xs text-ink-soft mt-0.5">{hint}</p></div>
      {links.length === 0 && <p className="text-xs text-ink-soft">No links.</p>}
      {links.map((l, i) => (
        <div key={i} data-testid={`${title}-link`} className={`grid gap-2 items-end sm:grid-cols-[160px_1fr_auto] ${l.enabled ? "" : "opacity-60"}`}>
          <label className="block"><span className={lab}>Name</span>
            <input aria-label={`${title} link ${i + 1} name`} className={input} value={l.label} maxLength={30} onChange={(e) => set(i, { label: e.target.value })} /></label>
          <label className="block"><span className={lab}>Goes to</span>
            <input aria-label={`${title} link ${i + 1} address`} className={input} value={l.href} placeholder="#features, /pricing or https://…" onChange={(e) => set(i, { href: e.target.value })} /></label>
          <div className="flex items-center gap-2 h-9">
            <label className="flex items-center gap-1 text-xs text-ink-soft"><input type="checkbox" aria-label={`${title} link ${i + 1} shown`} checked={l.enabled} onChange={(e) => set(i, { enabled: e.target.checked })} /> Shown</label>
            <label className="flex items-center gap-1 text-xs text-ink-soft"><input type="checkbox" aria-label={`${title} link ${i + 1} new tab`} checked={l.new_tab} onChange={(e) => set(i, { new_tab: e.target.checked })} /> New tab</label>
            <button type="button" aria-label={`Move ${title} link ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)} className="h-8 w-8 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↑</button>
            <button type="button" aria-label={`Move ${title} link ${i + 1} down`} disabled={i === links.length - 1} onClick={() => move(i, 1)} className="h-8 w-8 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↓</button>
            <button type="button" aria-label={`Remove ${title} link ${i + 1}`} onClick={() => onChange(links.filter((_, n) => n !== i))} className="h-8 px-2 rounded-md border border-line text-xs text-danger hover:bg-paper">Remove</button>
          </div>
        </div>
      ))}
      <button type="button" disabled={links.length >= MAX_LINKS} onClick={() => onChange([...links, { label: "", href: "", enabled: true, new_tab: false }])}
        className="h-8 px-3 rounded-md border border-line text-xs text-ink hover:bg-paper disabled:opacity-50">Add link{links.length >= MAX_LINKS ? ` (max ${MAX_LINKS})` : ""}</button>
    </section>
  );
}

function LogoCard({ slot, title, hint, url, busy, onUpload, onRemove }: { slot: "header" | "footer"; title: string; hint: string; url: string | null; busy: boolean; onUpload: (f: File) => void; onRemove: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className="flex-1 min-w-[240px] space-y-2">
      <div><h4 className="text-sm font-semibold text-ink">{title}</h4><p className="text-xs text-ink-soft">{hint}</p></div>
      <div className={`h-20 rounded-md border border-line flex items-center justify-center overflow-hidden ${slot === "header" ? "bg-sidebar" : "bg-paper"}`}>
        {url ? <img src={`${API_BASE}${url}`} alt={`${title} preview`} className="max-h-16 w-auto" /> : <span className={`text-xs ${slot === "header" ? "text-sidebar-fg-muted" : "text-ink-soft"}`}>Using the default logo</span>}
      </div>
      <div className="flex gap-2">
        <input ref={ref} type="file" accept={LOGO_ACCEPT} className="hidden" aria-label={`Choose the ${slot} logo`}
          onChange={(e) => { const f = e.target.files?.[0]; if (ref.current) ref.current.value = ""; if (f) onUpload(f); }} />
        <button type="button" disabled={busy} onClick={() => ref.current?.click()} className="h-8 px-3 rounded-md border border-line text-xs text-ink hover:bg-paper disabled:opacity-50">{url ? "Replace" : "Upload"}</button>
        {url && <button type="button" disabled={busy} onClick={onRemove} className="h-8 px-3 rounded-md border border-line text-xs text-danger hover:bg-paper disabled:opacity-50">Use default</button>}
      </div>
    </div>
  );
}

/** Superuser only (menu: Product Settings). Contact email, header/footer links, button and tab wording and logos of the public landing page. */
export default function ProductSettingsPage() {
  const [saved, setSaved] = useState<ProductSettingsOut | null>(null);
  const [draft, setDraft] = useState<ProductSettings>(DEFAULT_PRODUCT_SETTINGS);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    productSettingsApi.get().then((r) => { setSaved(r); setDraft(r.settings); }).catch((e) => setLoadError(apiMessage(e, "Couldn't load Product Settings.")));
  }, []);

  if (loadError) return <p className="text-sm text-danger">{loadError}</p>;
  if (!saved) return <p className="text-sm text-ink-soft">Loading…</p>;

  const problem = settingsProblem(draft);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved.settings);
  const patch = (p: Partial<ProductSettings>) => { setDraft((d) => ({ ...d, ...p })); setStatus(null); };
  const run = async (fn: () => Promise<void>) => { setBusy(true); setStatus(null); try { await fn(); } catch (e) { setStatus({ ok: false, text: apiMessage(e, "That didn't work.") }); } finally { setBusy(false); } };

  const save = () => run(async () => {
    const clean: ProductSettings = {
      ...draft, contact_email: draft.contact_email.trim(), app_url: draft.app_url.trim().replace(/\/+$/, ""),
      header_links: draft.header_links.map((l) => ({ ...l, label: l.label.trim(), href: l.href.trim() })),
      footer_links: draft.footer_links.map((l) => ({ ...l, label: l.label.trim(), href: l.href.trim() })),
    };
    const r = await productSettingsApi.save(clean); setSaved(r); setDraft(r.settings); setStatus({ ok: true, text: "Saved. The landing page now shows these settings." });
  });
  const logo = (slot: "header" | "footer", f: File) => {
    if (f.size > LOGO_MAX_MB * 1024 * 1024) { setStatus({ ok: false, text: `That logo is larger than ${LOGO_MAX_MB} MB.` }); return; }
    run(async () => { const r = await productSettingsApi.uploadLogo(slot, f); setSaved((s) => (s ? { ...s, logos: r.logos } : r)); setStatus({ ok: true, text: "Logo updated." }); });
  };
  const unlogo = (slot: "header" | "footer") => run(async () => { const r = await productSettingsApi.removeLogo(slot); setSaved((s) => (s ? { ...s, logos: r.logos } : r)); setStatus({ ok: true, text: "Back to the default logo." }); });

  return (
    <div className="space-y-4 max-w-4xl">
      <div>
        <h2 className="text-lg font-semibold text-ink">Product Settings</h2>
        <p className="text-sm text-ink-soft mt-0.5">What visitors see on the public landing page. Only the superuser can change these.</p>
      </div>

      <section className={card} aria-label="Contact">
        <h3 className="text-sm font-semibold text-ink">Contact email</h3>
        <p className="text-xs text-ink-soft">Shown in the landing page footer ("Questions?").</p>
        <label className="block max-w-md"><span className={lab}>Email address</span>
          <input aria-label="Contact email" type="email" className={input} value={draft.contact_email} maxLength={254} onChange={(e) => patch({ contact_email: e.target.value })} /></label>
      </section>

      <section className={card} aria-label="Application link">
        <h3 className="text-sm font-semibold text-ink">Application link</h3>
        <p className="text-xs text-ink-soft">Where the "Open Tsheet" button in notification emails takes people. Use the address people sign in at; it must start with https://.</p>
        <label className="block max-w-xl"><span className={lab}>Tsheet address</span>
          <input aria-label="Tsheet address" type="url" className={input} value={draft.app_url} maxLength={200} placeholder="https://tsheet.yourcompany.com" onChange={(e) => patch({ app_url: e.target.value })} /></label>
        <p className="text-xs text-ink-soft">Emails already sent keep their old link. If this is left unchanged, the default is https://tsheet.thetamindlabs.com.</p>
      </section>

      <LinkEditor title="Header menu" hint="The links in the landing page's top bar. Use #features, #how-it-works or #screenshots to jump to a section, /path for a page on this site, or a full https:// address." links={draft.header_links} onChange={(l) => patch({ header_links: l })} />
      <LinkEditor title="Footer links" hint="Optional links next to the copyright line (for example Privacy or Terms)." links={draft.footer_links} onChange={(l) => patch({ footer_links: l })} />

      <section className={card} aria-label="Buttons and tabs">
        <div><h3 className="text-sm font-semibold text-ink">Buttons, tabs and headings</h3><p className="text-xs text-ink-soft mt-0.5">The wording of the top-bar buttons and the Web / Mobile tabs above the screenshots. The screenshot tabs themselves are set in Home Page Gallery.</p></div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block"><span className={lab}>Log in button</span><input aria-label="Log in button" className={input} value={draft.login_label} maxLength={24} onChange={(e) => patch({ login_label: e.target.value })} /></label>
          <label className="block"><span className={lab}>Main button (every "Try for free")</span><input aria-label="Main button" className={input} value={draft.cta_label} maxLength={24} onChange={(e) => patch({ cta_label: e.target.value })} /></label>
          <label className="block"><span className={lab}>Web tab</span><input aria-label="Web tab" className={input} value={draft.web_tab_label} maxLength={24} onChange={(e) => patch({ web_tab_label: e.target.value })} /></label>
          <label className="block"><span className={lab}>Mobile tab</span><input aria-label="Mobile tab" className={input} value={draft.mobile_tab_label} maxLength={24} onChange={(e) => patch({ mobile_tab_label: e.target.value })} /></label>
          <label className="block sm:col-span-2"><span className={lab}>Screenshot section heading</span><input aria-label="Gallery title" className={input} value={draft.gallery_title} maxLength={60} onChange={(e) => patch({ gallery_title: e.target.value })} /></label>
        </div>
      </section>

      <div className="flex items-center gap-3 flex-wrap">
        <button type="button" disabled={busy || !dirty || !!problem} onClick={save} className="h-9 px-5 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50">{busy ? "Working…" : "Save settings"}</button>
        {dirty && <button type="button" disabled={busy} onClick={() => { setDraft(saved.settings); setStatus(null); }} className="h-9 px-4 rounded-md border border-line text-sm text-ink hover:bg-paper">Discard changes</button>}
        {problem && dirty && <p className="text-sm text-danger">{problem}</p>}
        {status && <p role="status" className={`text-sm ${status.ok ? "text-ink-soft" : "text-danger"}`}>{status.text}</p>}
      </div>

      <section className={card} aria-label="Logos">
        <div><h3 className="text-sm font-semibold text-ink">Logos</h3><p className="text-xs text-ink-soft mt-0.5">SVG, PNG, JPEG or WEBP, up to {LOGO_MAX_MB} MB. Uploaded logos apply at once (no Save needed). Without one, the page uses the logos from Branding.</p></div>
        <div className="flex gap-4 flex-wrap">
          <LogoCard slot="header" title="Header logo" hint="On the dark top bar, so use a light or transparent logo." url={saved.logos.header} busy={busy} onUpload={(f) => logo("header", f)} onRemove={() => unlogo("header")} />
          <LogoCard slot="footer" title="Footer logo" hint='Shown after "Powered by" in the footer.' url={saved.logos.footer} busy={busy} onUpload={(f) => logo("footer", f)} onRemove={() => unlogo("footer")} />
        </div>
      </section>
    </div>
  );
}
