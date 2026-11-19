// Public marketing home page — the first thing a signed-out visitor sees,
// before the Login screen. Loosely modeled on greythr's and Odoo's
// timesheet product pages (hero + feature grid + "how it works" +
// screenshot tour + closing CTA), kept deliberately lightweight: no
// external UI libraries, no carousel dependency, just the app's own
// design tokens and a handful of inline SVGs.
//
// Screenshots are NOT hardcoded here — see lib/homepageConfig.ts for how
// to point this page at real captures of the app later.
import { useState } from "react";
import { CheckCircleIcon, ChartIcon, ClockIcon, ShieldIcon } from "../lib/ui";
import { HOMEPAGE_CONTACT_EMAIL, HOMEPAGE_SCREENSHOTS } from "../lib/homepageConfig";
import { Logo } from "../lib/branding";
import { useCompanyLogo } from "../lib/useCompanyLogo";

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
  const [activeShot, setActiveShot] = useState(0);
  const current = HOMEPAGE_SCREENSHOTS[activeShot];

  return (
    <div className="min-h-screen bg-paper [&_button]:cursor-pointer [&_button:disabled]:cursor-not-allowed">
      {/* Nav */}
      <header className="sticky top-0 z-30 bg-paper/90 backdrop-blur border-b border-line">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          {/* The App Logo from Branding */}
          <Logo height={36} />
          <nav className="hidden md:flex items-center gap-8 text-sm font-medium text-ink-soft">
            <a href="#features" className="hover:text-ink transition-colors">Features</a>
            <a href="#how-it-works" className="hover:text-ink transition-colors">How it works</a>
            <a href="#screenshots" className="hover:text-ink transition-colors">Product tour</a>
          </nav>
          <div className="flex items-center gap-3">
            <button onClick={onLogin} className="text-sm font-medium text-ink-soft hover:text-ink transition-colors">
              Log in
            </button>
            <button
              onClick={onTryForFree}
              className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
            >
              Try for free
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
              Try for free
            </button>
            <a href="#how-it-works" className="text-sm font-semibold text-ink hover:text-primary transition-colors">
              See how it works →
            </a>
          </div>
        </div>
        <ScreenshotFrame src={HOMEPAGE_SCREENSHOTS[0].src} alt={HOMEPAGE_SCREENSHOTS[0].alt} />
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
            <h2 className="text-2xl sm:text-3xl font-semibold text-sidebar-fg mb-3">See Tsheet in action</h2>
            <p className="text-sidebar-fg-muted leading-relaxed">
              A quick look at the screens your team will use every day.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 mb-6">
            {HOMEPAGE_SCREENSHOTS.map((shot, i) => (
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
          <ScreenshotFrame src={current.src} alt={current.alt} frame={current.frame} />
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
          Try for free
        </button>
      </section>

      {/* Footer */}
      <footer className="border-t border-line">
        <div className="max-w-6xl mx-auto px-6 py-8 flex flex-wrap items-center justify-between gap-4">
          {companyLogoSrc ? (
            <div className="flex items-center gap-2.5">
              <span className="text-xs text-ink-faint">Powered by</span>
              <img src={companyLogoSrc} alt="Company logo" className="h-6 w-auto" />
            </div>
          ) : (
            <span />
          )}
          <p className="text-xs text-ink-faint">
            © {new Date().getFullYear()} Tsheet. Questions?{" "}
            <a href={`mailto:${HOMEPAGE_CONTACT_EMAIL}`} className="underline hover:text-ink-soft">
              {HOMEPAGE_CONTACT_EMAIL}
            </a>
          </p>
        </div>
      </footer>
    </div>
  );
}
