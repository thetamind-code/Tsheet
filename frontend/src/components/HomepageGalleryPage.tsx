import { useEffect, useRef, useState } from "react";
import { API_BASE, apiMessage, homepageApi, type GalleryItem } from "../lib/api";
import { textProblem } from "../lib/inputGuard";

type Frame = "browser" | "phone";
const LABEL_MAX = 40;
const ALT_MAX = 200;
const MAX_MB = 3;
const ACCEPT = ".svg,.png,.jpg,.jpeg,.webp,image/svg+xml,image/png,image/jpeg,image/webp";

/** "02-timesheet_fill-mobile.svg" -> "Timesheet fill" (phone frame when the name says mobile/phone). */
export function guessFromFilename(name: string): { label: string; frame: Frame } {
  const base = name.replace(/\.[^.]+$/, "");
  const frame: Frame = /mobile|phone/i.test(base) ? "phone" : "browser";
  const words = base
    .replace(/^\d+[\s._-]*/, "")
    .replace(/[-_]*(mobile|phone)[-_]*/gi, " ")
    .replace(/[-_]+/g, " ")
    .trim();
  const label = (words ? words[0].toUpperCase() + words.slice(1) : "Screen").slice(0, LABEL_MAX);
  return { label, frame };
}

interface Edit { label: string; alt: string; frame: Frame; enabled: boolean }
const toEdit = (i: GalleryItem): Edit => ({ label: i.label, alt: i.alt, frame: i.frame, enabled: i.enabled });
const problem = (e: Edit) => (!e.label.trim() ? "Give it a label." : textProblem(e.label, "Label") ?? textProblem(e.alt, "Description"));

/** Superuser only. Upload, replace, reorder, switch on/off and label the images on the public landing page. */
export default function HomepageGalleryPage() {
  const [items, setItems] = useState<GalleryItem[] | null>(null);
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [loadError, setLoadError] = useState("");
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const replaceInput = useRef<HTMLInputElement>(null);
  const replaceTarget = useRef<string>("");

  const apply = (rows: GalleryItem[]) => {
    setItems(rows);
    setEdits((prev) => {
      const next: Record<string, Edit> = {};
      for (const r of rows) next[r.id] = prev[r.id] && !sameAsServer(prev[r.id], items?.find((x) => x.id === r.id)) ? prev[r.id] : toEdit(r);
      return next;
    });
  };
  const sameAsServer = (e: Edit, i?: GalleryItem) => !!i && e.label === i.label && e.alt === i.alt && e.frame === i.frame && e.enabled === i.enabled;

  useEffect(() => {
    homepageApi.list().then((rows) => { setItems(rows); setEdits(Object.fromEntries(rows.map((r) => [r.id, toEdit(r)]))); })
      .catch((e) => setLoadError(apiMessage(e, "Couldn't load the gallery.")));
  }, []);

  if (loadError) return <p className="text-sm text-danger">{loadError}</p>;
  if (!items) return <p className="text-sm text-ink-soft">Loading…</p>;

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setStatus(null);
    try { await fn(); } catch (e) { setStatus({ ok: false, text: apiMessage(e, "That didn't work.") }); } finally { setBusy(false); }
  };

  const onFiles = (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const list = Array.from(files);
    run(async () => {
      const failed: string[] = [];
      let added = 0;
      for (const f of list) {
        if (f.size > MAX_MB * 1024 * 1024) { failed.push(`${f.name}: larger than ${MAX_MB} MB`); continue; }
        const g = guessFromFilename(f.name);
        try { await homepageApi.create(f, { label: g.label, alt: g.label, frame: g.frame, enabled: true }); added++; }
        catch (e) { failed.push(`${f.name}: ${apiMessage(e, "failed")}`); }
      }
      apply(await homepageApi.list());
      setStatus({ ok: failed.length === 0, text: `${added} added.${failed.length ? ` Not added — ${failed.join("; ")}` : " Edit the labels below if you like."}` });
    });
    if (fileInput.current) fileInput.current.value = "";
  };

  const save = (id: string) => run(async () => {
    const e = edits[id];
    await homepageApi.update(id, { label: e.label.trim(), alt: e.alt.trim(), frame: e.frame, enabled: e.enabled });
    const rows = await homepageApi.list();
    setItems(rows); setEdits((p) => ({ ...p, [id]: toEdit(rows.find((r) => r.id === id)!) }));
    setStatus({ ok: true, text: "Saved." });
  });
  const move = (n: number, dir: -1 | 1) => run(async () => {
    const ids = items.map((i) => i.id); const j = n + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[n], ids[j]] = [ids[j], ids[n]];
    apply(await homepageApi.setOrder(ids));
  });
  const remove = (id: string, label: string) => {
    if (!window.confirm(`Remove "${label}" from the landing page?`)) return;
    run(async () => { await homepageApi.remove(id); apply(await homepageApi.list()); setStatus({ ok: true, text: "Removed." }); });
  };
  const onReplace = (files: FileList | null) => {
    const f = files?.[0]; const id = replaceTarget.current;
    if (replaceInput.current) replaceInput.current.value = "";
    if (!f || !id) return;
    if (f.size > MAX_MB * 1024 * 1024) { setStatus({ ok: false, text: `That file is larger than ${MAX_MB} MB.` }); return; }
    run(async () => { await homepageApi.replaceFile(id, f); apply(await homepageApi.list()); setStatus({ ok: true, text: "Image replaced." }); });
  };

  const input = "mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface";
  const label = "text-[11px] font-medium text-ink-soft";

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-ink">Home page gallery</h2>
        <p className="text-sm text-ink-soft mt-0.5">
          The images behind "See Tsheet in action" on the public home page. Upload SVG, PNG, JPEG or WEBP (up to {MAX_MB} MB each). SVGs may be animated; scripts and outside links are refused.
          Images named like <span className="font-medium">04-voice-summary-mobile.svg</span> get a tidy label and, when the name contains "mobile", the phone frame. With nothing uploaded, the page shows its built-in placeholders.
        </p>
      </div>

      <div className="flex items-center gap-3 flex-wrap">
        <input ref={fileInput} type="file" multiple accept={ACCEPT} className="hidden" aria-label="Choose images to upload" onChange={(e) => onFiles(e.target.files)} />
        <button type="button" disabled={busy} onClick={() => fileInput.current?.click()}
          className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-60">
          {busy ? "Working…" : "Upload images"}
        </button>
        <input ref={replaceInput} type="file" accept={ACCEPT} className="hidden" aria-label="Choose the replacement image" onChange={(e) => onReplace(e.target.files)} />
        {status && <p role="status" className={`text-sm ${status.ok ? "text-ink-soft" : "text-danger"}`}>{status.text}</p>}
      </div>

      {items.length === 0 && <p className="text-sm text-ink-soft">Nothing uploaded yet, so the home page shows its built-in placeholders.</p>}

      {items.map((it, n) => {
        const e = edits[it.id] ?? toEdit(it);
        const p = problem(e);
        const dirty = !sameAsServer(e, it);
        const upd = (patch: Partial<Edit>) => setEdits((all) => ({ ...all, [it.id]: { ...e, ...patch } }));
        return (
          <div key={it.id} data-testid="gallery-item" className={`rounded-lg border border-line bg-surface p-3 flex gap-4 flex-wrap ${e.enabled ? "" : "opacity-60"}`}>
            <div className={`flex-shrink-0 rounded-md border border-line bg-paper overflow-hidden flex items-center justify-center ${it.frame === "phone" ? "w-[90px] h-[180px]" : "w-[240px] h-[150px]"}`}>
              <img src={`${API_BASE}${it.url}`} alt={it.alt || it.label} className="w-full h-full object-cover object-top" />
            </div>
            <div className="flex-1 min-w-[260px] space-y-3">
              <div className="grid gap-3 sm:grid-cols-[1fr_140px]">
                <label className="block"><span className={label}>Tab label ({e.label.length}/{LABEL_MAX})</span>
                  <input aria-label={`Image ${n + 1} label`} className={input} value={e.label} maxLength={LABEL_MAX} onChange={(ev) => upd({ label: ev.target.value })} /></label>
                <label className="block"><span className={label}>Frame</span>
                  <select aria-label={`Image ${n + 1} frame`} className={input} value={e.frame} onChange={(ev) => upd({ frame: ev.target.value as Frame })}>
                    <option value="browser">Browser (web)</option><option value="phone">Phone (mobile)</option>
                  </select></label>
              </div>
              <label className="block"><span className={label}>Description for screen readers ({e.alt.length}/{ALT_MAX})</span>
                <input aria-label={`Image ${n + 1} description`} className={input} value={e.alt} maxLength={ALT_MAX} onChange={(ev) => upd({ alt: ev.target.value })} /></label>
              {p && <p className="text-xs text-danger">{p}</p>}
              <div className="flex items-center gap-2 flex-wrap">
                <label className="flex items-center gap-1.5 text-xs text-ink-soft">
                  <input type="checkbox" aria-label={`Image ${n + 1} shown`} checked={e.enabled} onChange={(ev) => upd({ enabled: ev.target.checked })} /> Shown on the home page
                </label>
                <span className="flex-1" />
                <button type="button" aria-label={`Move image ${n + 1} up`} disabled={busy || n === 0} onClick={() => move(n, -1)} className="h-8 w-8 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↑</button>
                <button type="button" aria-label={`Move image ${n + 1} down`} disabled={busy || n === items.length - 1} onClick={() => move(n, 1)} className="h-8 w-8 rounded-md border border-line text-ink-soft disabled:opacity-30 hover:bg-paper">↓</button>
                <button type="button" aria-label={`Replace image ${n + 1}`} disabled={busy} onClick={() => { replaceTarget.current = it.id; replaceInput.current?.click(); }} className="h-8 px-3 rounded-md border border-line text-xs text-ink hover:bg-paper">Replace file</button>
                <button type="button" aria-label={`Remove image ${n + 1}`} disabled={busy} onClick={() => remove(it.id, it.label)} className="h-8 px-3 rounded-md border border-line text-xs text-danger hover:bg-paper">Remove</button>
                <button type="button" aria-label={`Save image ${n + 1}`} disabled={busy || !dirty || !!p} onClick={() => save(it.id)} className="h-8 px-4 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50">Save</button>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
