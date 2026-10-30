// Which modules the signed-in user's organization has switched on (per customer: the plan's
// setting, unless the superuser overrode it for that organization). The server enforces every
// gate; this only hides what would be refused - menus, cards and buttons.
import { createContext, useContext, type ReactNode } from "react";

export type FeatureFlags = Record<string, boolean> | null;

const FeaturesContext = createContext<FeatureFlags>(null);

export function FeaturesProvider({ flags, children }: { flags: FeatureFlags; children: ReactNode }) {
  return <FeaturesContext.Provider value={flags}>{children}</FeaturesContext.Provider>;
}

/** A checker: `on("billing")`. Anything unknown, or flags not loaded yet, counts as on (never hide by guess). */
export function useFeatures(): (key: string | null | undefined) => boolean {
  const flags = useContext(FeaturesContext);
  return (key) => !key || !flags || flags[key] !== false;
}

export function useFeature(key: string): boolean {
  return useFeatures()(key);
}

/** The feature behind a page (null = always available). "reports" is two modules: the org-wide
 *  Advanced Insights for admins, the personal / team Reports for everyone else. */
export function pageFeature(page: string, adminView: boolean): string | null {
  switch (page) {
    case "tasks":
      return "tasks";
    case "approval-delegation":
      return "approval_delegation";
    case "hierarchy":
      return "user_hierarchy";
    case "budget":
      return "budget_vs_actual";
    case "billing":
      return "billing";
    case "invoices":
      return "invoices";
    case "connectors":
      return "connectors";
    case "reports":
      return adminView ? "advanced_insights" : "reports";
    default:
      return null;
  }
}
