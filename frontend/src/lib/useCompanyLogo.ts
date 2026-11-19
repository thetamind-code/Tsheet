// The company logo ("Powered by" in the landing-page footer). Kept in its own small store, loaded straight from
// GET /branding, so the Branding page and the landing page always agree - an upload on Branding shows on the
// landing page at once (also after signing out), and a reload fetches it again from the server.
import { useEffect, useState } from "react";
import { API_BASE, brandingApi, type BrandingOut } from "./api";

let current: string | null = null;
let loaded = false;
const listeners = new Set<(v: string | null) => void>();

function toSrc(b: BrandingOut): string | null {
  return b.company_logo_url ? `${API_BASE}${b.company_logo_url}` : null;
}
function publish(v: string | null) {
  current = v;
  listeners.forEach((l) => l(v));
}

/** Call with the server's reply after an upload / remove so every screen updates immediately. */
export function applyCompanyLogo(b: BrandingOut) {
  loaded = true;
  publish(toSrc(b));
}

export function useCompanyLogo(): string | null {
  const [src, setSrc] = useState<string | null>(current);
  useEffect(() => {
    listeners.add(setSrc);
    // Fetch on first use (and again on every mount of the landing page / Branding page: it is one tiny request).
    brandingApi.get().then((b) => { loaded = true; publish(toSrc(b)); }).catch(() => { if (!loaded) publish(null); });
    return () => { listeners.delete(setSrc); };
  }, []);
  return src;
}
