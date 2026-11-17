import { useEffect, useState } from "react";
import { holidaysApi } from "./api";

const cache = new Map<string, string | null>();

/** The currency set in Org Settings for an organization (the signed-in person's own when no id is given).
 * Falls back to INR - the app's default - until it loads or when none is set. */
export function useOrgCurrency(organizationId?: string | null): string {
  const key = organizationId ?? "";
  const [currency, setCurrency] = useState<string | null>(cache.get(key) ?? null);

  useEffect(() => {
    let cancelled = false;
    const today = new Date().toISOString().slice(0, 10);
    holidaysApi
      .list(today, today, organizationId)
      .then((r) => {
        cache.set(key, r.currency);
        if (!cancelled) setCurrency(r.currency);
      })
      .catch(() => { if (!cancelled) setCurrency(null); });
    return () => { cancelled = true; };
  }, [key, organizationId]);

  return currency || "INR";
}
