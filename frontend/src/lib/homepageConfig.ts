// Configuration for the screenshots shown on the public Home page (the
// hero image and the "See Tsheet in action" gallery further down).
//
// HOW TO UPDATE THESE LATER:
// Each entry's `src` points at an image file under `frontend/public/
// screenshots/`. To swap in a real screenshot of the running app, just
// replace the file at that same path (e.g. export/overwrite
// `public/screenshots/dashboard.png` — any common image format works, not
// just the placeholder .svg name) and rebuild, or point `src` at a
// different path/URL entirely. Nothing in HomePage.tsx needs to change
// either way — it only reads this list.
//
// Until real screenshots are captured, these point at lightweight
// placeholder mockups (frontend/public/screenshots/*.svg) drawn in the
// app's own color palette, so the page looks intentional rather than
// empty. If an image ever fails to load (missing file, bad path),
// HomePage falls back to a plain "Screenshot coming soon" placeholder
// instead of a broken-image icon.
export interface HomepageScreenshot {
  /** Path under /public, or any absolute image URL. */
  src: string;
  /** Alt text / accessible description of what the screenshot shows. */
  alt: string;
  /** Short label shown on the gallery tab (e.g. "Dashboard"). */
  label: string;
  /** How HomePage frames this image: "browser" (default) draws a plain
   * browser-chrome bar above a wide 16:10 image, for desktop screens.
   * "phone" draws a narrow portrait phone frame instead — use this for a
   * mobile-view screenshot so it isn't stretched into a landscape frame. */
  frame?: "browser" | "phone";
}

// Logo shown in the Home page's own header and footer. Deliberately
// separate from the app's org-wide branding logo (lib/branding.tsx's
// <Logo>, which a superuser can replace from Settings → Branding and which
// every signed-in screen uses) — the public marketing page is free to use
// a different logo (e.g. a parent-company brand) without that changing
// what signed-in users see everywhere else.
//
// To update: replace the file at `frontend/public/logo/homepage-logo.png`
// with a new image (any common format — update the extension in
// HOMEPAGE_LOGO_SRC below if it isn't a .png), or point HOMEPAGE_LOGO_SRC
// at a different path/URL. No code change needed beyond that.
export const HOMEPAGE_LOGO_SRC = "/logo/homepage-logo.png";
export const HOMEPAGE_LOGO_ALT = "ThetaMind";

// Contact email shown on the Home page (footer "Questions?" line, and
// anywhere else the marketing page wants a contact address). Kept here
// alongside the screenshot config since both are "marketing page content"
// a superuser might want to change without touching HomePage.tsx itself —
// edit this one line and rebuild.
export const HOMEPAGE_CONTACT_EMAIL = "contact@thetamindlabs.com";

export const HOMEPAGE_SCREENSHOTS: HomepageScreenshot[] = [
  {
    src: "/screenshots/dashboard.svg",
    alt: "Manager dashboard showing pending approvals and weekly stats",
    label: "Dashboard",
  },
  {
    src: "/screenshots/my-timesheet.svg",
    alt: "Weekly timesheet entry grid across projects",
    label: "My Timesheet",
  },
  {
    src: "/screenshots/approvals.svg",
    alt: "Reviewing and approving a submitted timesheet",
    label: "Approvals",
  },
  {
    src: "/screenshots/reports.svg",
    alt: "Project hours report with totals by person and project",
    label: "Reports",
  },
  {
    src: "/screenshots/mobile.svg",
    alt: "Logging time on a phone",
    label: "Mobile",
    frame: "phone",
  },
];
