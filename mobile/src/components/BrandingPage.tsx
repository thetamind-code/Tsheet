import { useRef, useState } from "react";
import { Logo, DEFAULT_LOGO_SRC, useBranding } from "../lib/branding";
import { ApiError, brandingApi } from "../lib/api";

const MAX_LOGO_MB = 2;
const ALLOWED_LOGO_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/svg+xml", "image/x-icon"]);

/** Product Management → Branding (superuser only). Moved here from Settings. */
export default function BrandingPage() {
  const { logoSrc, refresh: refreshBranding } = useBranding();
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState<string | null>(null);
  const [uploadingLogo, setUploadingLogo] = useState(false);
  const [resettingLogo, setResettingLogo] = useState(false);
  const [brandingMessage, setBrandingMessage] = useState<string | null>(null);
  const [brandingError, setBrandingError] = useState<string | null>(null);
  const logoInputRef = useRef<HTMLInputElement>(null);

  function handlePickLogo(file: File | null) {
    setBrandingMessage(null);
    setBrandingError(null);
    if (!file) {
      setLogoFile(null);
      setLogoPreview(null);
      return;
    }
    if (!ALLOWED_LOGO_TYPES.has(file.type)) {
      setBrandingError("Unsupported image type — upload a PNG, JPEG, WEBP, ICO, or SVG file.");
      return;
    }
    if (file.size > MAX_LOGO_MB * 1024 * 1024) {
      setBrandingError(`That image is too large — the logo must be ${MAX_LOGO_MB}MB or smaller.`);
      return;
    }
    setLogoFile(file);
    setLogoPreview(URL.createObjectURL(file));
  }

  async function handleUploadLogo() {
    if (!logoFile) return;
    setUploadingLogo(true);
    setBrandingMessage(null);
    setBrandingError(null);
    try {
      await brandingApi.uploadLogo(logoFile);
      await refreshBranding();
      setLogoFile(null);
      setLogoPreview(null);
      if (logoInputRef.current) logoInputRef.current.value = "";
      setBrandingMessage("Logo updated — it's now showing everywhere in the app.");
    } catch (e) {
      setBrandingError(e instanceof ApiError ? e.message : "Couldn't upload that logo.");
    } finally {
      setUploadingLogo(false);
    }
  }

  async function handleResetLogo() {
    setResettingLogo(true);
    setBrandingMessage(null);
    setBrandingError(null);
    try {
      await brandingApi.resetLogo();
      await refreshBranding();
      setBrandingMessage("Reverted to the default logo.");
    } catch (e) {
      setBrandingError(e instanceof ApiError ? e.message : "Couldn't reset the logo.");
    } finally {
      setResettingLogo(false);
    }
  }

  return (
    <div className="max-w-3xl">
    <div className="bg-surface border border-line rounded-lg overflow-hidden">
      <div className="px-6 py-5 border-b border-line">
        <p className="text-sm font-medium text-ink mb-1">App Logo</p>
        <p className="text-xs text-ink-soft leading-relaxed">
          Shown in the sidebar and on the sign-in screen for everyone in your organization. Best results with a
          logo designed for a dark background — it's displayed on a small dark rounded tile everywhere it
          appears, so a transparent PNG or SVG works well.
        </p>
      </div>
      <div className="px-6 py-5 space-y-4">
        <div>
          <p className="text-xs font-medium text-ink-soft mb-2">
            {logoPreview ? "New logo (preview)" : "Current logo"}
          </p>
          {logoPreview ? (
            <div className="inline-flex items-center rounded-md bg-sidebar px-2.5 py-1.5">
              <img src={logoPreview} alt="New logo preview" style={{ height: 40, width: "auto" }} className="object-contain" />
            </div>
          ) : (
            <Logo height={40} />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={logoInputRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/svg+xml,image/x-icon"
            onChange={(e) => handlePickLogo(e.target.files?.[0] ?? null)}
            className="text-xs text-ink-soft file:mr-3 file:py-2 file:px-3 file:rounded-md file:border-0 file:text-xs file:font-semibold file:bg-paper file:text-ink hover:file:bg-line/40 file:cursor-pointer cursor-pointer"
          />
          <button
            onClick={handleUploadLogo}
            disabled={!logoFile || uploadingLogo}
            className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
          >
            {uploadingLogo ? "Uploading…" : "Upload logo"}
          </button>
          {logoSrc !== DEFAULT_LOGO_SRC && (
            <button
              onClick={handleResetLogo}
              disabled={resettingLogo}
              className="h-9 px-4 rounded-md border border-line text-sm font-medium text-ink-soft hover:bg-paper transition-colors disabled:opacity-60"
            >
              {resettingLogo ? "Resetting…" : "Reset to default"}
            </button>
          )}
        </div>

        <p className="text-[11px] text-ink-faint">PNG, JPEG, WEBP, ICO, or SVG — up to {MAX_LOGO_MB}MB.</p>

        {brandingMessage && <p className="text-xs text-success">{brandingMessage}</p>}
        {brandingError && <p className="text-xs text-danger">{brandingError}</p>}
      </div>
    </div>
    </div>
  );
}
