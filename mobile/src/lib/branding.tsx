// Org-wide branding (currently just the logo). A superuser can upload a
// custom one from Settings → Branding; everyone else — including someone
// who hasn't signed in yet, on the login/forgot/reset screens — just sees
// whatever's currently set. See app/services/branding_service.py for the
// backend half of this (filesystem-only, no database table).
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { API_BASE, brandingApi } from "./api";

// Bundled with the frontend build itself (frontend/public/branding/), so
// it's always available even before the backend has been asked anything —
// no flash of a missing image while the first /branding request is in
// flight, and it's what's shown until a superuser ever uploads something
// different.
export const DEFAULT_LOGO_SRC = "/branding/default-logo.png";

interface BrandingContextValue {
  /** Resolved, ready-to-use <img src>. Never null — falls back to
   *  DEFAULT_LOGO_SRC whenever no custom logo is set. */
  logoSrc: string;
  loading: boolean;
  /** Re-fetches from the backend — call after an upload or reset so every
   *  <Logo> on screen (sidebar, header, etc.) updates immediately. */
  refresh: () => Promise<void>;
}

const BrandingContext = createContext<BrandingContextValue>({
  logoSrc: DEFAULT_LOGO_SRC,
  loading: true,
  refresh: async () => {},
});

export function BrandingProvider({ children }: { children: ReactNode }) {
  const [logoSrc, setLogoSrc] = useState(DEFAULT_LOGO_SRC);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const branding = await brandingApi.get();
      setLogoSrc(branding.logo_url ? `${API_BASE}${branding.logo_url}` : DEFAULT_LOGO_SRC);
    } catch {
      // Backend unreachable, or the endpoint 404s against an
      // older/stale deployment — the bundled default is a perfectly
      // fine fallback either way, so this never blocks rendering.
      setLogoSrc(DEFAULT_LOGO_SRC);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return <BrandingContext.Provider value={{ logoSrc, loading, refresh }}>{children}</BrandingContext.Provider>;
}

export function useBranding() {
  return useContext(BrandingContext);
}

/** Drop-in replacement for the old icon-plus-wordmark `Mark` — the default
 * asset (and typically any custom upload too) is a full logo lockup with
 * its own dark-navy background baked in (matching the sidebar), so it's
 * shown inside a small rounded chip of that same navy rather than bare —
 * that keeps it looking intentional wherever it's placed, including on
 * the app's light-colored screens (login, forgot/reset password), instead
 * of showing a mismatched rectangle around the image. */
export function Logo({
  height = 32,
  className = "",
  chip = true,
}: {
  height?: number;
  className?: string;
  /** Wrap the image in a small rounded navy chip — on by default, since
   *  the logo's own background is baked-in navy and needs that backdrop
   *  to look intentional on the app's light-colored screens. Turn it off
   *  when the surrounding area is already that same navy (the sidebar
   *  header), so the chip doesn't add redundant padding there. */
  chip?: boolean;
}) {
  const { logoSrc } = useBranding();
  const img = (
    <img
      src={logoSrc}
      alt="Tsheet"
      style={{ height, width: "auto" }}
      className="flex-shrink-0 object-contain"
      onError={(e) => {
        // A custom logo URL that 404s (e.g. the uploads volume was reset
        // without clearing the reference) shouldn't leave a broken-image
        // icon in the sidebar — fall back to the bundled default.
        const el = e.currentTarget;
        if (!el.src.endsWith(DEFAULT_LOGO_SRC)) el.src = DEFAULT_LOGO_SRC;
      }}
    />
  );
  if (!chip) return <span className={className}>{img}</span>;
  return <div className={`inline-flex items-center rounded-md bg-sidebar px-2.5 py-1.5 ${className}`}>{img}</div>;
}
