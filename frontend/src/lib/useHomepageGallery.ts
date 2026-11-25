import { useEffect, useState } from "react";
import { API_BASE, homepageApi } from "./api";
import { HOMEPAGE_SCREENSHOTS, type HomepageScreenshot } from "./homepageConfig";

/**
 * What the landing page's "See Tsheet in action" section shows: the images a superuser uploaded
 * (Home Page Gallery), or the built-in placeholders from homepageConfig.ts when none are uploaded
 * or the list can't be loaded. The landing page never breaks because of this.
 */
export function useHomepageGallery(): HomepageScreenshot[] {
  const [uploaded, setUploaded] = useState<HomepageScreenshot[] | null>(null);
  useEffect(() => {
    homepageApi
      .publicList()
      .then((rows) => setUploaded(rows.map((r) => ({ src: `${API_BASE}${r.url}`, alt: r.alt || r.label, label: r.label, frame: r.frame }))))
      .catch(() => setUploaded(null));
  }, []);
  return uploaded && uploaded.length > 0 ? uploaded : HOMEPAGE_SCREENSHOTS;
}
