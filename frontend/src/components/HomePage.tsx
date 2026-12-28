// Public marketing home page — the first thing a signed-out visitor sees,
// before the Login screen. Loosely modeled on greythr's and Odoo's
// timesheet product pages (hero + feature grid + "how it works" +
// screenshot tour + closing CTA), kept deliberately lightweight: no
// external UI libraries, no carousel dependency, just the app's own
// design tokens and a handful of inline SVGs.
//
// Screenshots are NOT hardcoded here — see lib/homepageConfig.ts for how
// to point this page at real captures of the app later.
import { useEffect, useState } from "react";
import { CheckCircleIcon, ChartIcon, ClockIcon, ShieldIcon } from "../lib/ui";
import { useProductSettings, linkProps } from "../lib/useProductSettings";
import { useHomepageGallery } from "../lib/useHomepageGallery";
import { Logo } from "../lib/branding";
import { useCompanyLogo } from "../lib/useCompanyLogo";
import TrialCta from "./TrialCta";

interface HomePageProps {
  /** Both the nav bar and every "Try for free" CTA on the page land here —
   * there's no separate signup flow yet, so "try it" and "log in" both
   * go to the same Login screen (see App.tsx). */
  onTryForFree: () => void;
  onLogin: () => void;
}

const FEATURES = [
  {
    icon: ClockIcon,
    title: "Effortless time tracking",
    description:
      "Log hours against a project in seconds, from any device — no spreadsheets, no chasing people down at month-end.",
  },
  {
    icon: CheckCircleIcon,
    title: "One-click approvals",
    description:
      "Managers review a submitted week and approve or send it back in one click, with every entry routed to the right person automatically.",
  },
  {
    icon: ChartIcon,
    title: "Reporting that's actually useful",
    description:
      "See where every hour went by person, project, or period, and pull a report whenever finance needs the numbers.",
  },
  {
    icon: ShieldIcon,
    title: "Role-based access",
    description:
      "Employees, managers, and admins each see exactly what they need — nothing more, nothing hidden, and nothing to configure.",
  },
];

const STEPS = [
  {
    step: "1",
    title: "Log your time",
    description: "Add hours against a project as you work, or fill in your week in a couple of minutes at the end of the day.",
  },
  {
    step: "2",
    title: "Submit for approval",
    description: "Send your timesheet to your manager with one click — no emails, no spreadsheets passed around.",
  },
  {
    step: "3",
    title: "Get approved & reported",
    description: "Approved hours flow straight into reports your team and finance can both rely on.",
  },
];

/** Renders a screenshot inside a plain browser-chrome frame. Falls back to
 * a neutral placeholder (instead of a broken-image icon) if the configured
 * image hasn't been added yet — see lib/homepageConfig.ts. */
function ScreenshotFrame({ src, alt, frame = "browser" }: { src: string; alt: string; frame?: "browser" | "phone" }) {
  const [broken, setBroken] = useState(false);

  const image = !broken ? (
    <img src={src} alt={alt} className="w-full h-full object-cover object-top" onError={() => setBroken(true)} />
  ) : (
    <div className="w-full h-full flex items-center justify-center text-ink-faint text-xs text-center px-4">
      Screenshot coming soon
    </div>
  );

  if (frame === "phone") {
    // Narrow portrait frame with a phone-style bezel, centered rather than
    // stretched full-width — a mobile screenshot looks wrong inside the
    // same wide browser-chrome frame used for desktop screens.
    return (
      <div className="mx-auto w-[260px] rounded-[2rem] border-[6px] border-sidebar bg-sidebar shadow-[0_12px_32px_-12px_rgba(22,33,58,0.25)] overflow-hidden">
        <div className="aspect-[9/19.5] bg-paper rounded-[1.4rem] overflow-hidden">{image}</div>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-line bg-surface shadow-[0_12px_32px_-12px_rgba(22,33,58,0.25)] overflow-hidden">
      <div className="flex items-center gap-1.5 px-3.5 h-8 bg-paper border-b border-line">
        <span className="w-2.5 h-2.5 rounded-full bg-line-strong" />
        <span className="w-2.5 h-2.5 rounded-full bg-line-strong" />
        <span className="w-2.5 h-2.5 rounded-full bg-line-strong" />
      </div>
      <div className="aspect-[16/10] bg-paper">{image}</div>
    </div>
  );
}

export default function HomePage({ onTryForFree, onLogin }: HomePageProps) {
  const companyLogoSrc = useCompanyLogo();
  const { settings: ps, headerLogo, footerLogo } = useProductSettings();
  const footerLogoSrc = footerLogo ?? companyLogoSrc;
  const gallery = useHomepageGallery();
  const hasPhone = gallery.some((s) => s.frame === "phone");
  const hasWeb = gallery.some((s) => s.frame !== "phone");
  // Web and Mobile are separate groups of tabs (shown with a switch when both exist).
  const [view, setView] = useState<"web" | "phone">("web");
  const group = gallery.filter((s) => (view === "phone") === (s.frame === "phone"));
  const shots = group.length ? group : gallery;
  const [activeShot, setActiveShot] = useState(0);
  useEffect(() => { setActiveShot(0); }, [view, gallery]);
  const current = shots[Math.min(activeShot, shots.length - 1)];
  const hero = gallery.find((s) => s.frame !== "phone") ?? gallery[0];

  return (
    <div className="min-h-screen bg-paper [&_button]:cursor-pointer [&_button:disabled]:cursor-not-allowed">
      {/* Nav */}
      <header className="sticky top-0 z-30 bg-sidebar border-b border-sidebar-line">
        <div className="max-w-6xl mx-auto px-6 h-[76px] md:h-[108px] flex items-center justify-between">
          {/* The App Logo from Branding: large on desktop (like the reference), a smaller one on phones. */}
          {headerLogo ? (
            <>
              <img src={headerLogo} alt="Tsheet" className="hidden md:block h-[72px] w-auto" />
              <img src={headerLogo} alt="Tsheet" className="md:hidden h-[44px] w-auto" />
            </>
          ) : (
            <>
              <span className="hidden md:block"><Logo height={72} chip={false} /></span>
              <span className="md:hidden"><Logo height={44} chip={false} /></span>
            </>
          )}
          <nav className="hidden md:flex items-center gap-8 text-sm font-medium text-sidebar-fg-muted">
            {ps.header_links.filter((l) => l.enabled).map((l) => (
              <a key={`${l.label}-${l.href}`} href={l.href} {...linkProps(l)} className="hover:text-white transition-colors">{l.label}</a>
            ))}
          </nav>
          <div className="flex items-center gap-3">
            <button onClick={onLogin} className="text-sm font-medium text-sidebar-fg-muted hover:text-white transition-colors">
              {ps.login_label}
            </button>
            <button
              onClick={onTryForFree}
              className="h-9 px-4 rounded-md bg-brass text-sidebar text-sm font-semibold hover:bg-brass-hover transition-colors"
            >
              {ps.cta_label}
            </button>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="max-w-6xl mx-auto px-6 pt-16 pb-20 grid lg:grid-cols-2 gap-12 items-center">
        <div>
          <span className="inline-block text-xs font-semibold tracking-wide uppercase text-brass bg-brass-soft px-2.5 py-1 rounded-sm mb-5">
            Time tracking, simplified
          </span>
          <h1 className="text-4xl sm:text-5xl font-semibold text-ink leading-tight mb-5">
            Timesheets your team will actually fill in
          </h1>
          <p className="text-lg text-ink-soft leading-relaxed mb-8 max-w-lg">
            Tsheet replaces spreadsheets and chasing emails with simple time
            logging, one-click manager approvals, and reports you can trust —
            for employees, managers, and admins alike.
          </p>
          <div className="flex flex-wrap items-center gap-5">
            <button
              onClick={onTryForFree}
              className="h-11 px-6 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
            >
              {ps.cta_label}
            </button>
            <TrialCta variant="outline" size="lg" />
            <a href="#how-it-works" className="text-sm font-semibold text-ink hover:text-primary transition-colors">
              See how it works →
            </a>
          </div>
        </div>
        <ScreenshotFrame src={hero.src} alt={hero.alt} />
      </section>

      {/* Features */}
      <section id="features" className="bg-surface border-y border-line">
        <div className="max-w-6xl mx-auto px-6 py-20">
          <div className="max-w-xl mb-12">
            <h2 className="text-2xl sm:text-3xl font-semibold text-ink mb-3">
              Everything a timesheet needs — nothing it doesn't
            </h2>
            <p className="text-ink-soft leading-relaxed">
              Built around the way teams actually track time: log, submit, approve, report.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-6">
            {FEATURES.map(({ icon: Icon, title, description }) => (
              <div key={title} className="p-5 rounded-lg border border-line bg-paper">
                <div className="w-9 h-9 rounded-md bg-primary-soft text-primary flex items-center justify-center mb-4">
                  <Icon size={18} />
                </div>
                <h3 className="text-sm font-semibold text-ink mb-1.5">{title}</h3>
                <p className="text-xs text-ink-soft leading-relaxed">{description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* How it works */}
      <section id="how-it-works" className="max-w-6xl mx-auto px-6 py-20">
        <div className="max-w-xl mb-12">
          <h2 className="text-2xl sm:text-3xl font-semibold text-ink mb-3">
            From logged hour to approved report in three steps
          </h2>
        </div>
        <div className="grid sm:grid-cols-3 gap-8">
          {STEPS.map(({ step, title, description }) => (
            <div key={step}>
              <div className="w-9 h-9 rounded-full bg-sidebar text-sidebar-fg flex items-center justify-center text-sm font-semibold mb-4">
                {step}
              </div>
              <h3 className="text-base font-semibold text-ink mb-2">{title}</h3>
              <p className="text-sm text-ink-soft leading-relaxed">{description}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Screenshot gallery */}
      <section id="screenshots" className="bg-sidebar">
        <div className="max-w-6xl mx-auto px-6 py-20">
          <div className="max-w-xl mb-10">
            <h2 className="text-2xl sm:text-3xl font-semibold text-sidebar-fg mb-3">{ps.gallery_title}</h2>
            <p className="text-sidebar-fg-muted leading-relaxed">
              A quick look at the screens your team will use every day.
            </p>
          </div>
          {hasPhone && hasWeb && (
            <div className="inline-flex gap-1 p-1 rounded-lg bg-sidebar-active/50 mb-4" role="group" aria-label="Show web or mobile screens">
              {(["web", "phone"] as const).map((v) => (
                <button
                  key={v}
                  onClick={() => setView(v)}
                  aria-pressed={view === v}
                  className={`h-8 px-4 rounded-md text-sm font-medium transition-colors ${
                    view === v ? "bg-sidebar text-white" : "text-sidebar-fg-muted hover:text-white"
                  }`}
                >
                  {v === "web" ? ps.web_tab_label : ps.mobile_tab_label}
                </button>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2 mb-6">
            {shots.map((shot, i) => (
              <button
                key={shot.label}
                onClick={() => setActiveShot(i)}
                className={`h-9 px-4 rounded-md text-sm font-medium transition-colors ${
                  i === activeShot
                    ? "bg-sidebar-active text-sidebar-fg"
                    : "text-sidebar-fg-muted hover:bg-sidebar-active/60 hover:text-sidebar-fg"
                }`}
              >
                {shot.label}
              </button>
            ))}
          </div>
          <ScreenshotFrame key={current.src} src={current.src} alt={current.alt} frame={current.frame} />
        </div>
      </section>

      {/* Final CTA */}
      <section className="max-w-6xl mx-auto px-6 py-20 text-center">
        <h2 className="text-2xl sm:text-3xl font-semibold text-ink mb-4">
          Ready to simplify your team's timesheets?
        </h2>
        <p className="text-ink-soft mb-8 max-w-md mx-auto">
          Create an account and start tracking time in minutes.
        </p>
        <button
          onClick={onTryForFree}
          className="h-11 px-7 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
        >
          {ps.cta_label}
        </button>
        <span className="ml-3 inline-block align-top"><TrialCta variant="outline" size="lg" /></span>
      </section>

      {/* Footer */}
      <footer className="border-t border-line">
        <div className="max-w-6xl mx-auto px-6 py-8 md:py-10 flex flex-wrap items-center justify-between gap-4">
          {footerLogoSrc ? (
            <div className="flex items-center gap-2.5">
              <span className="text-sm text-ink-faint">Powered by</span>
              {/* The logo file has a pale green-grey background (about #E9EEE6). Brightening pushes it to white and
                  "multiply" then shows the page colour through it, so it blends in; the navy lettering stays dark. */}
              <img
                src={footerLogoSrc}
                alt="Company logo"
                className="h-[50px] md:h-20 w-auto"
                style={{ filter: "brightness(1.11)", mixBlendMode: "multiply" }}
              />
            </div>
          ) : (
            <span />
          )}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            {ps.footer_links.filter((l) => l.enabled).map((l) => (
              <a key={`${l.label}-${l.href}`} href={l.href} {...linkProps(l)} className="text-xs text-ink-faint hover:text-ink-soft">{l.label}</a>
            ))}
            <p className="text-xs text-ink-faint">
              © {new Date().getFullYear()} THETAMIND LABS. Questions?{" "}
              <a href={`mailto:${ps.contact_email}`} className="underline hover:text-ink-soft">
                {ps.contact_email}
              </a>
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}
