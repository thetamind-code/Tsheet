import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { tourApi, takeTourPending, TOUR_REPLAY_EVENT, type TourStep } from "../lib/api";
import { findBySelector } from "../lib/tourSelector";

const PAD = 6; // breathing room around the highlighted item
const BUBBLE_W = 320;
const GAP = 14;
const WAIT_MS = 3000; // how long to wait for a field to show up after moving to its page

interface Box { top: number; left: number; width: number; height: number }

function findTarget(id: string): HTMLElement | null {
  if (!id) return null;
  const nodes = document.querySelectorAll<HTMLElement>(`[data-tour="${id.replace(/[^a-z0-9_-]/gi, "")}"]`);
  for (const n of Array.from(nodes)) {
    const r = n.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return n; // skip hidden copies (e.g. the closed mobile menu)
  }
  return null;
}

/** The element a step points at: a field picked inside a page, else a sidebar item. */
function resolve(step: TourStep): HTMLElement | null {
  return step.selector ? findBySelector(step.selector) : findTarget(step.target);
}

const typing = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
};

/**
 * A walkthrough of speech bubbles. It never blocks the page: there is no dimming layer, clicks and typing go
 * through to the page underneath, and only the bubble itself takes clicks. A step points at a sidebar item or at
 * a field inside a page (the tour moves to that page first). Steps whose item this user doesn't have are skipped;
 * with no target a step is centred. In `preview` nothing navigates and missing targets are centred.
 */
export default function ProductTour({
  steps,
  onClose,
  onDisable,
  preview = false,
  page,
  go,
}: {
  steps: TourStep[];
  onClose: () => void;
  /** "Don't show this again" — turns the tour off in the user's profile. Omitted in preview. */
  onDisable?: () => void;
  preview?: boolean;
  /** Current page id and a way to change page, for steps that point inside another page. */
  page?: string;
  go?: (page: string) => void;
}) {
  const usable = useMemo(
    // Sidebar steps for items this user doesn't have are dropped now; field steps are checked when reached.
    () => steps.filter((s) => preview || s.selector || !s.target || findTarget(s.target)),
    // Decided once when the tour starts so the dots don't jump around.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const [i, setI] = useState(0);
  const [box, setBox] = useState<Box | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [h, setH] = useState(160);
  const bubbleRef = useRef<HTMLDivElement>(null);
  const dir = useRef<1 | -1>(1);
  const pageRef = useRef(page);
  pageRef.current = page;
  const step = usable[i];
  const hasAnchor = !!step && !!(step.selector || step.target);

  const measure = useCallback(() => {
    const el = step ? resolve(step) : null;
    if (!el) { setBox(null); return; }
    const r = el.getBoundingClientRect();
    const next = { top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 };
    setBox((b) => (b && b.top === next.top && b.left === next.left && b.width === next.width && b.height === next.height ? b : next));
  }, [step]);

  const last = i >= usable.length - 1;
  const next = useCallback(() => { dir.current = 1; if (last) onClose(); else setI((n) => n + 1); }, [last, onClose]);
  const back = useCallback(() => { dir.current = -1; setI((n) => Math.max(0, n - 1)); }, []);

  // Move to the step's page, then wait for its target to appear (the page may still be loading).
  useEffect(() => {
    if (!step) return;
    setBox(null);
    if (!hasAnchor) { setWaiting(false); return; }
    if (!preview && step.page && go && pageRef.current !== step.page) go(step.page);
    setWaiting(!preview);
    const started = Date.now();
    const timer = window.setInterval(() => {
      const el = resolve(step);
      if (el) {
        window.clearInterval(timer);
        setWaiting(false);
        if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
        measure();
      } else if (Date.now() - started > WAIT_MS) {
        window.clearInterval(timer);
        setWaiting(false);
        // Not on this page for this user: skip it (a preview just centres it).
        if (!preview) {
          if (dir.current === 1) { if (i >= usable.length - 1) onClose(); else setI(i + 1); }
          else if (i > 0) setI(i - 1); else setI(i + 1 < usable.length ? i + 1 : i);
        }
      }
    }, 100);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [i]);

  // Keep the highlight on its target while the person works: scrolling, resizing, content changing.
  useLayoutEffect(() => {
    measure();
    if (bubbleRef.current) setH(bubbleRef.current.offsetHeight || 160);
  }, [step, measure, box === null]);
  useEffect(() => {
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    const t = window.setInterval(measure, 300);
    return () => { window.removeEventListener("resize", measure); window.removeEventListener("scroll", measure, true); window.clearInterval(t); };
  }, [measure]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (typing(e.target)) return; // never steal keys while the person is typing in the page
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight") next();
      else if (e.key === "ArrowLeft") back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [next, back, onClose]);

  if (!step) return null;

  // ---- bubble placement: sidebar items -> to the right; fields -> below (else above, else right) ----
  const vw = window.innerWidth, vh = window.innerHeight;
  const w = Math.min(BUBBLE_W, vw - 24);
  const fits = {
    right: !!box && box.left + box.width + GAP + w <= vw - 12,
    below: !!box && box.top + box.height + GAP + h <= vh - 12,
    above: !!box && box.top - GAP - h >= 12,
  };
  const order: ("right" | "below" | "above")[] = step.selector ? ["below", "above", "right"] : ["right", "below", "above"];
  const place = box ? order.find((p) => fits[p]) ?? "below" : null;
  let style: React.CSSProperties;
  let arrow: "left" | "top" | "bottom" | null = null;
  let arrowAt = 24;
  if (box && place === "right") {
    const top = Math.min(Math.max(12, box.top + box.height / 2 - 28), Math.max(12, vh - h - 12));
    style = { top, left: box.left + box.width + GAP, width: w };
    arrow = "left";
    arrowAt = Math.min(Math.max(14, box.top + box.height / 2 - top - 6), h - 26);
  } else if (box) {
    const left = Math.min(Math.max(12, box.left), vw - w - 12);
    const above = place === "above";
    style = { top: above ? Math.max(12, box.top - GAP - h) : Math.min(box.top + box.height + GAP, Math.max(12, vh - h - 12)), left, width: w };
    arrow = above ? "bottom" : "top";
    arrowAt = Math.min(Math.max(14, box.left + 20 - left), w - 30);
  } else {
    style = { top: Math.max(12, (vh - h) / 2), left: Math.max(12, (vw - w) / 2), width: w };
  }

  return (
    // The wrapper ignores the mouse; only the bubble takes clicks, so the page stays fully usable.
    <div className="fixed inset-0 z-[100] pointer-events-none" data-testid="product-tour" role="region" aria-label="Product tour">
      {box && (
        <>
          <div
            data-testid="tour-spotlight"
            className="absolute rounded-lg pointer-events-none transition-all duration-200 ring-2 ring-brass"
            style={{ ...box, boxShadow: "0 0 0 4px rgba(255,255,255,0.10), 0 0 18px 2px rgba(255,255,255,0.22)" }}
          />
          <div className="absolute rounded-lg pointer-events-none animate-pulse ring-2 ring-brass" style={{ ...box }} />
        </>
      )}

      <div
        ref={bubbleRef}
        data-testid="tour-bubble"
        className="absolute pointer-events-auto text-white rounded-xl border border-white/25 p-4 transition-all duration-200 backdrop-blur-xl backdrop-saturate-150 [text-shadow:0_1px_2px_rgba(0,0,0,0.5)]"
        style={{
          ...style,
          // Frosted glass: a dark-to-clear tint of the menu colour, a bright top edge and a soft shadow.
          background: "linear-gradient(135deg, color-mix(in srgb, var(--sidebar) 62%, transparent) 0%, color-mix(in srgb, var(--sidebar) 30%, transparent) 100%)",
          boxShadow: "inset 0 1px 0 rgba(255,255,255,0.35), inset 0 0 0 1px rgba(255,255,255,0.06), 0 12px 32px rgba(0,0,0,0.35)",
        }}
      >
        {/* Arrows are clipped triangles outside the bubble, so the 75% background doesn't double up. */}
        {arrow === "left" && (
          <span className="absolute w-2 h-3.5 bg-sidebar/45" style={{ left: -8, top: arrowAt, clipPath: "polygon(100% 0, 0 50%, 100% 100%)" }} />
        )}
        {arrow === "top" && (
          <span className="absolute w-3.5 h-2 bg-sidebar/45" style={{ top: -8, left: arrowAt, clipPath: "polygon(50% 0, 0 100%, 100% 100%)" }} />
        )}
        {arrow === "bottom" && (
          <span className="absolute w-3.5 h-2 bg-sidebar/45" style={{ bottom: -8, left: arrowAt, clipPath: "polygon(0 0, 100% 0, 50% 100%)" }} />
        )}

        <div className="flex items-start justify-between gap-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-white">
            Step {i + 1} of {usable.length}
          </p>
          <button onClick={onClose} aria-label="Skip tour" className="text-xs text-white hover:text-white/80">
            {preview ? "Close" : "Skip"}
          </button>
        </div>
        <h4 className="mt-1 text-base font-semibold text-white">{step.title}</h4>
        {step.message && <p className="mt-1.5 text-sm text-white whitespace-pre-line">{step.message}</p>}
        {preview && step.selector && !box && (
          <p className="mt-1.5 text-[11px] text-white italic">This step points at a field on another page; users will see it highlighted there.</p>
        )}
        {waiting && <p className="mt-1.5 text-[11px] text-white">Opening the page…</p>}

        <div className="mt-4 flex items-center justify-between gap-2">
          <div className="flex gap-1" aria-hidden>
            {usable.map((_, n) => (
              <span key={n} className={`h-1.5 rounded-full transition-all ${n === i ? "w-4 bg-white" : "w-1.5 bg-white/35"}`} />
            ))}
          </div>
          <div className="flex items-center gap-2">
            {i > 0 && (
              <button onClick={back} className="h-8 px-3 rounded-md border border-white/50 text-xs font-medium text-white hover:bg-white/15">
                Back
              </button>
            )}
            <button onClick={next} className="h-8 px-3.5 rounded-md bg-sidebar-active border border-brass text-white text-xs font-semibold hover:bg-white/15">
              {last ? "Finish" : "Next"}
            </button>
          </div>
        </div>

        {!preview && onDisable && (
          <button onClick={onDisable} className="mt-3 text-[11px] text-white hover:text-white/80 underline underline-offset-2">
            Don't show this again
          </button>
        )}
      </div>
    </div>
  );
}

/**
 * Mount once while signed in. Runs the tour for a fresh sign-in (the app calls markTourPending()
 * after a password or Google/Microsoft sign-in) — not on a page refresh — and only if the user's
 * role tour is on, has steps, and the user hasn't switched it off in their profile.
 */
export function TourLauncher({
  userId,
  page,
  go,
  onProfileChange,
}: {
  userId: string;
  page?: string;
  go?: (page: string) => void;
  onProfileChange?: (enabled: boolean) => void;
}) {
  const [steps, setSteps] = useState<TourStep[] | null>(null);
  const [run, setRun] = useState(0); // a new run restarts the tour from step 1

  useEffect(() => {
    if (!takeTourPending()) return;
    // No cancel flag on purpose: React StrictMode runs this effect twice and the flag is consumed once.
    tourApi.me().then((t) => { if (t.show && t.steps.length) { setSteps(t.steps); setRun((n) => n + 1); } }).catch(() => { /* a tour must never block the app */ });
  }, [userId]);

  // "Take the tour" buttons (header, profile) ask for a replay at any time, even with the tour switched off.
  useEffect(() => {
    const onReplay = () => {
      tourApi.me(true).then((t) => { if (t.steps.length) { setSteps(t.steps); setRun((n) => n + 1); } }).catch(() => { /* ignore */ });
    };
    window.addEventListener(TOUR_REPLAY_EVENT, onReplay);
    return () => window.removeEventListener(TOUR_REPLAY_EVENT, onReplay);
  }, []);

  if (!steps) return null;
  return (
    <ProductTour
      steps={steps}
      page={page}
      go={go}
      key={run}
      onClose={() => setSteps(null)}
      onDisable={() => {
        setSteps(null);
        tourApi.setMine(false).then(() => onProfileChange?.(false)).catch(() => { /* try again from the profile */ });
      }}
    />
  );
}
