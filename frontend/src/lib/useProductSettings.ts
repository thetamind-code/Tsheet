import { useEffect, useState } from "react";
import { API_BASE, productSettingsApi, type ProductSettings } from "./api";
import { HOMEPAGE_CONTACT_EMAIL } from "./homepageConfig";

/** What the landing page shows when nothing has been configured (or the settings can't be loaded). */
export const DEFAULT_PRODUCT_SETTINGS: ProductSettings = {
  contact_email: HOMEPAGE_CONTACT_EMAIL,
  app_url: "https://tsheet.thetamindlabs.com",
  header_links: [
    { label: "Features", href: "#features", enabled: true, new_tab: false },
    { label: "How it works", href: "#how-it-works", enabled: true, new_tab: false },
    { label: "Product tour", href: "#screenshots", enabled: true, new_tab: false },
  ],
  footer_links: [],
  login_label: "Log in",
  cta_label: "Try for free",
  web_tab_label: "Web",
  mobile_tab_label: "Mobile",
  gallery_title: "See Tsheet in action",
};

export interface ResolvedProductSettings { settings: ProductSettings; headerLogo: string | null; footerLogo: string | null }

/** Landing-page configuration set in Product Settings. Never breaks the page: failures fall back to the defaults. */
export function useProductSettings(): ResolvedProductSettings {
  const [state, setState] = useState<ResolvedProductSettings>({ settings: DEFAULT_PRODUCT_SETTINGS, headerLogo: null, footerLogo: null });
  useEffect(() => {
    productSettingsApi.publicGet()
      .then((r) => setState({
        settings: { ...DEFAULT_PRODUCT_SETTINGS, ...r.settings },
        headerLogo: r.logos.header ? `${API_BASE}${r.logos.header}` : null,
        footerLogo: r.logos.footer ? `${API_BASE}${r.logos.footer}` : null,
      }))
      .catch(() => undefined);
  }, []);
  return state;
}

/** A link's extra attributes: new tab opens safely. */
export const linkProps = (l: { new_tab: boolean }) => (l.new_tab ? { target: "_blank", rel: "noopener noreferrer" } : {});
