import { useEffect, useRef, useState } from "react";
import { PICK_KEY, PICKED_KEY, buildSelector, describeElement, ssDel, ssGet, ssSet } from "../lib/tourSelector";

interface PickRequest { role: string; index: number; page: string }

/**
 * Superuser only. While the Product Tour builder has a pick in progress, shows a bar on the page
 * and lets the superuser click the field to highlight. The click is captured (the field itself
 * does nothing), the result is handed back through sessionStorage, and we return to the builder.
 */
export default function TourPicker({ currentPage, onNavigate }: { currentPage: string; onNavigate: (page: string) => void }) {
  const [req, setReq] = useState<PickRequest | null>(() => ssGet<PickRequest>(PICK_KEY));
  const [hover, setHover] = useState<DOMRect | null>(null);
  const [error, setError] = useState("");
  const barRef = useRef<HTMLDivElement>(null);

  // Re-read after every page change: the builder sets the request just before navigating here.
  useEffect(() => { setReq(ssGet<PickRequest>(PICK_KEY)); setError(""); }, [currentPage]);

  const active = !!req && req.page === currentPage;

  useEffect(() => {
    if (!active || !req) return;
    const inBar = (t: EventTarget | null) => !!barRef.current && t instanceof Node && barRef.current.contains(t);
    const onMove = (e: MouseEvent) => {
      const el = e.target as Element | null;
      if (!el || inBar(el) || el === document.body || el === document.documentElement) { setHover(null); return; }
      setHover(el.getBoundingClientRect());
    };
    const onClick = (e: MouseEvent) => {
      if (inBar(e.target)) return;
      const el = e.target as Element | null;
      if (!el) return;
      e.preventDefault(); e.stopPropagation(); // the field must not react to a pick
      const selector = buildSelector(el);
      if (!selector) { setError("Couldn't make a reliable pointer for that spot. Try clicking the input or button itself."); return; }
      ssSet(PICKED_KEY, { role: req.role, index: req.index, page: req.page, selector, hint: describeElement(el) });
      ssDel(PICK_KEY);
      setReq(null); setHover(null);
      onNavigate("product-tour");
    };
    const swallow = (e: Event) => { if (!inBar(e.target)) { e.preventDefault(); e.stopPropagation(); } };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") cancel(); };
    document.addEventListener("mousemove", onMove, true);
    document.addEventListener("click", onClick, true);
    document.addEventListener("mousedown", swallow, true);
    document.addEventListener("mouseup", swallow, true);
    document.addEventListener("submit", swallow, true);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousemove", onMove, true);
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("mousedown", swallow, true);
      document.removeEventListener("mouseup", swallow, true);
      document.removeEventListener("submit", swallow, true);
      window.removeEventListener("keydown", onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, req]);

  function cancel() {
    ssDel(PICK_KEY);
    setReq(null); setHover(null);
    onNavigate("product-tour"); // the builder restores the unsaved draft
  }

  if (!active) return null;
  return (
    <>
      {hover && (
        <div className="fixed z-[110] pointer-events-none rounded border-2 border-primary bg-primary/10"
          style={{ top: hover.top, left: hover.left, width: hover.width, height: hover.height }} data-testid="picker-outline" />
      )}
      <div ref={barRef} className="fixed top-3 left-1/2 -translate-x-1/2 z-[120] bg-surface border border-line shadow-xl rounded-lg px-4 py-2.5 flex items-center gap-3" data-testid="picker-bar">
        <p className="text-sm text-ink">Click the field to point the tour at. <span className="text-ink-soft">Esc to cancel.</span></p>
        {error && <p className="text-xs text-danger max-w-xs">{error}</p>}
        <button type="button" onClick={cancel} className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper">Cancel</button>
      </div>
    </>
  );
}
