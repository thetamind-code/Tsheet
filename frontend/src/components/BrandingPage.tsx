import { useRef, useState, type ReactNode } from "react";
import { Logo, DEFAULT_LOGO_SRC, useBranding } from "../lib/branding";
import { ApiError, brandingApi, type BrandingOut } from "../lib/api";
import { applyCompanyLogo, useCompanyLogo } from "../lib/useCompanyLogo";

const MAX_LOGO_MB = 2;
const ALLOWED_LOGO_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/svg+xml", "image/x-icon"]);

/** A readable reason for any failure: the server's message (with its HTTP status / code), or the browser's. */
function describe(e: unknown): string {
  if (e instanceof ApiError) return `${e.message || "no message"} (HTTP ${e.status}, ${e.code})`;
  if (e instanceof Error) return `${e.name}: ${e.message || "no message"}`;
  return String(e) || "unknown error";
}

/** One logo section: pick a file, preview it, upload, and (when a custom one is set) reset it. */
function LogoSection({
  title, description, current, preview, hasCustom, upload, reset, doneMessage, resetMessage, onApplied,
}: {
  title: string;
  description: string;
  /** What is showing now (rendered when there is no new file picked). */
  current: ReactNode;
  /** Wraps a picked file's object URL for the preview. */
  preview: (src: string) => ReactNode;
  hasCustom: boolean;
  upload: (file: File) => Promise<BrandingOut>;
  reset: () => Promise<BrandingOut>;
  doneMessage: string;
  resetMessage: string;
  /** Called with the server's reply after an upload / remove. */
  onApplied?: (b: BrandingOut) => void;
}) {
  const { apply, refresh } = useBranding(); // the server's response is applied directly, so the new logo shows (and stays) at once
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pick(f: File | null) {
    setMessage(null);
    setError(null);
    if (!f) { setFile(null); setPreviewUrl(null); return; }
    if (!ALLOWED_LOGO_TYPES.has(f.type)) { setError("Unsupported image type — upload a PNG, JPEG, WEBP, ICO, or SVG file."); return; }
    if (f.size > MAX_LOGO_MB * 1024 * 1024) { setError(`That image is too large — it must be ${MAX_LOGO_MB}MB or smaller.`); return; }
    setFile(f);
    setPreviewUrl(URL.createObjectURL(f));
  }

  async function doUpload() {
    if (!file) return;
    setUploading(true); setMessage(null); setError(null);
    try {
      if (typeof upload !== "function") throw new Error("src/lib/api.ts is out of date (no upload function for this logo) - replace it with the latest copy");
      const out = await upload(file);
      onApplied?.(out);
      if (typeof apply === "function") apply(out);
      else await refresh(); // an older src/lib/branding.tsx
      setFile(null); setPreviewUrl(null);
      if (inputRef.current) inputRef.current.value = "";
      setMessage(doneMessage);
    } catch (e) {
      console.error("Branding upload failed", e);
      setError(`Couldn't upload that image — ${describe(e)}`);
    } finally {
      setUploading(false);
    }
  }

  async function doReset() {
    setResetting(true); setMessage(null); setError(null);
    try {
      if (typeof reset !== "function") throw new Error("src/lib/api.ts is out of date - replace it with the latest copy");
      const out = await reset();
      onApplied?.(out);
      if (typeof apply === "function") apply(out);
      else await refresh();
      setMessage(resetMessage);
    } catch (e) {
      console.error("Branding reset failed", e);
      setError(`Couldn't remove it — ${describe(e)}`);
    } finally {
      setResetting(false);
    }
  }

  return (
    <div className="bg-surface border border-line rounded-lg overflow-hidden">
      <div className="px-6 py-5 border-b border-line">
        <p className="text-sm font-medium text-ink mb-1">{title}</p>
        <p className="text-xs text-ink-soft leading-relaxed">{description}</p>
      </div>
      <div className="px-6 py-5 space-y-4">
        <div>
          <p className="text-xs font-medium text-ink-soft mb-2">{previewUrl ? "New logo (preview)" : "Current logo"}</p>
          {previewUrl ? preview(previewUrl) : current}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={inputRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/svg+xml,image/x-icon"
            onChange={(e) => pick(e.target.files?.[0] ?? null)}
            className="text-xs text-ink-soft file:mr-3 file:py-2 file:px-3 file:rounded-md file:border-0 file:text-xs file:font-semibold file:bg-paper file:text-ink hover:file:bg-line/40 file:cursor-pointer cursor-pointer"
          />
          <button
            onClick={doUpload}
            disabled={!file || uploading}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
          >
            {uploading ? "Uploading…" : "Upload logo"}
          </button>
          {hasCustom && (
            <button
              onClick={doReset}
              disabled={resetting}
              className="h-9 px-4 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors disabled:opacity-60"
            >
              {resetting ? "Removing…" : "Remove"}
            </button>
          )}
        </div>
        <p className="text-[11px] text-ink-faint">PNG, JPEG, WEBP, ICO, or SVG — up to {MAX_LOGO_MB}MB.</p>
        {message && <p className="text-xs text-success">{message}</p>}
        {error && <p className="text-xs text-danger">{error}</p>}
      </div>
    </div>
  );
}

/** Product Management → Branding (superuser only): the App Logo and the company logo. */
export default function BrandingPage() {
  const { logoSrc } = useBranding();
  const companyLogoSrc = useCompanyLogo();
  return (
    <div className="max-w-3xl space-y-6">
      <LogoSection
        title="App Logo"
        description="Shown in the sidebar, on the sign-in screen and in the header of the landing page. Best results with a logo designed for a dark background — it's displayed on a small dark rounded tile everywhere it appears, so a transparent PNG or SVG works well."
        current={<Logo height={40} />}
        preview={(src) => (
          <div className="inline-flex items-center rounded-md bg-sidebar px-2.5 py-1.5">
            <img src={src} alt="New logo preview" style={{ height: 40, width: "auto" }} className="object-contain" />
          </div>
        )}
        hasCustom={logoSrc !== DEFAULT_LOGO_SRC}
        upload={brandingApi.uploadLogo}
        reset={brandingApi.resetLogo}
        doneMessage="Logo updated — it's now showing everywhere in the app."
        resetMessage="Reverted to the default logo."
      />
      <LogoSection
        title="Company Logo"
        description='Shown at the bottom of the landing page after "Powered by". It sits on the light page background, so use a logo that reads well on light colours. Nothing is shown there until you upload one.'
        current={
          companyLogoSrc ? (
            <div className="inline-flex items-center gap-2.5 rounded-md border border-line bg-paper px-3 py-2">
              <span className="text-xs text-ink-faint">Powered by</span>
              <img src={companyLogoSrc} alt="Company logo" style={{ height: 28, width: "auto" }} className="object-contain" />
            </div>
          ) : (
            <p className="text-xs text-ink-faint">No company logo set.</p>
          )
        }
        preview={(src) => (
          <div className="inline-flex items-center gap-2.5 rounded-md border border-line bg-paper px-3 py-2">
            <span className="text-xs text-ink-faint">Powered by</span>
            <img src={src} alt="New company logo preview" style={{ height: 28, width: "auto" }} className="object-contain" />
          </div>
        )}
        hasCustom={!!companyLogoSrc}
        upload={brandingApi.uploadCompanyLogo}
        reset={brandingApi.resetCompanyLogo}
        doneMessage="Company logo updated — it's now showing at the bottom of the landing page."
        resetMessage="Company logo removed."
        onApplied={applyCompanyLogo}
      />
    </div>
  );
}
