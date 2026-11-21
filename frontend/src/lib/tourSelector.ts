/** Build and resolve the CSS selector a Product Tour step uses to point at a field inside a page. */

// The server only accepts these characters in a selector (see models/tour.py), so only these are generated.
const SAFE_VALUE = /^[A-Za-z0-9_\- .]{1,60}$/;
const SAFE_ID = /^[A-Za-z][A-Za-z0-9_-]{0,59}$/;
const AUTO_ID = /(\d{3,}|^:r|^radix|^headlessui|^react)/i; // generated ids change between visits

const q = (root: ParentNode, sel: string): Element[] => {
  try { return Array.from(root.querySelectorAll(sel)); } catch { return []; }
};

function attrSelector(el: Element): string | null {
  const tag = el.tagName.toLowerCase();
  const tour = el.getAttribute("data-tour");
  if (tour && SAFE_VALUE.test(tour)) return `[data-tour="${tour}"]`;
  const id = el.getAttribute("id");
  if (id && SAFE_ID.test(id) && !AUTO_ID.test(id)) return `#${id}`;
  for (const a of ["name", "aria-label", "placeholder", "title"]) {
    const v = el.getAttribute(a);
    if (v && SAFE_VALUE.test(v)) return `${tag}[${a}="${v}"]`;
  }
  return null;
}

/** A selector that matches exactly this element (or null when none could be made). */
export function buildSelector(el: Element, doc: Document = document): string | null {
  const direct = attrSelector(el);
  if (direct && q(doc, direct).length === 1) return direct;

  // Otherwise walk up: tag:nth-of-type steps until an anchor that is unique on its own.
  const parts: string[] = [];
  let cur: Element | null = el;
  while (cur && cur !== doc.body && cur !== doc.documentElement) {
    const tag = cur.tagName.toLowerCase();
    const parent: Element | null = cur.parentElement;
    let part = tag;
    if (parent) {
      const sameTag = Array.from(parent.children).filter((c) => c.tagName === cur!.tagName);
      if (sameTag.length > 1) part += `:nth-of-type(${sameTag.indexOf(cur) + 1})`;
    }
    const anchor = cur !== el ? attrSelector(cur) : null;
    parts.unshift(anchor && q(doc, anchor).length === 1 ? anchor : part);
    const sel = parts.join(" > ");
    if (anchor && q(doc, anchor).length === 1) {
      return q(doc, sel).length === 1 && q(doc, sel)[0] === el ? sel : null;
    }
    cur = parent;
  }
  const sel = parts.join(" > ");
  const hit = q(doc, sel);
  return hit.length === 1 && hit[0] === el && sel.length <= 300 ? sel : null;
}

/** Short human description of the picked element, for the builder ("Project Name field"). */
export function describeElement(el: Element): string {
  const own = el.getAttribute("aria-label") || el.getAttribute("placeholder") || el.getAttribute("title");
  if (own) return own.slice(0, 60);
  const id = el.getAttribute("id");
  if (id) {
    const lab = document.querySelector(`label[for="${id}"]`);
    if (lab?.textContent) return lab.textContent.trim().slice(0, 60);
  }
  const text = (el.textContent || "").trim().replace(/\s+/g, " ");
  return (text || el.tagName.toLowerCase()).slice(0, 60);
}

/** The visible element a selector points at right now, if any. */
export function findBySelector(selector: string): HTMLElement | null {
  for (const n of q(document, selector)) {
    const r = (n as HTMLElement).getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return n as HTMLElement;
  }
  return null;
}

// ---- hand-off between the builder and the picker (they live on different pages) ----
export const DRAFT_KEY = "tsheet.tour.draft"; // unsaved builder state while the superuser is away picking
export const PICK_KEY = "tsheet.tour.pick"; // {role, index, page}: a pick is in progress
export const PICKED_KEY = "tsheet.tour.picked"; // {role, index, page, selector, hint}: the result

export function ssGet<T>(key: string): T | null {
  try { const v = sessionStorage.getItem(key); return v ? (JSON.parse(v) as T) : null; } catch { return null; }
}
export function ssSet(key: string, value: unknown) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ } }
export function ssDel(key: string) { try { sessionStorage.removeItem(key); } catch { /* ignore */ } }
