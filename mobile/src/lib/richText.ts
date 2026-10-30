// Helpers for the formatted Weekly Summary. It is stored as a small subset of HTML
// (the server cleans it too - see backend/app/services/rich_text.py). Older summaries
// are plain text, so every reader goes through `toHtml` first.

const TAG_RE = /<\/?(p|div|br|span|b|i|u|s|strike|strong|em|ul|ol|li|font|script|style|a|img)\b/i;
const ALLOWED_TAGS = new Set(["P", "DIV", "BR", "SPAN", "B", "STRONG", "I", "EM", "U", "S", "STRIKE", "UL", "OL", "LI"]);
const DROP_WITH_CONTENT = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "EMBED", "TEMPLATE", "NOSCRIPT"]);
const STYLE_PROPS = new Set([
  "color", "background-color", "font-family", "font-size", "font-weight", "font-style",
  "text-decoration", "text-decoration-line", "text-align",
]);
const SAFE_VALUE = /^[#\w\s,.%()'"-]+$/;
const BAD_VALUE = /url\s*\(|expression|javascript|@import|var\s*\(/i;

export function looksLikeHtml(text: string): boolean {
  return TAG_RE.test(text);
}

export function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function cleanStyle(value: string): string {
  const kept: string[] = [];
  for (const part of value.split(";")) {
    const i = part.indexOf(":");
    if (i < 0) continue;
    const prop = part.slice(0, i).trim().toLowerCase();
    const val = part.slice(i + 1).trim();
    if (STYLE_PROPS.has(prop) && val && val.length <= 80 && SAFE_VALUE.test(val) && !BAD_VALUE.test(val)) {
      kept.push(`${prop}: ${val}`);
    }
  }
  return kept.join("; ");
}

function cleanNode(node: Node, doc: Document): Node | null {
  if (node.nodeType === Node.TEXT_NODE) return doc.createTextNode(node.textContent ?? "");
  if (node.nodeType !== Node.ELEMENT_NODE) return null;
  const el = node as Element;
  const tag = el.tagName.toUpperCase();
  if (DROP_WITH_CONTENT.has(tag)) return null;
  const children = document.createDocumentFragment();
  el.childNodes.forEach((c) => {
    const cleaned = cleanNode(c, doc);
    if (cleaned) children.appendChild(cleaned);
  });
  if (!ALLOWED_TAGS.has(tag)) return children; // unknown tag: keep its text, drop the tag
  const out = doc.createElement(tag.toLowerCase());
  const style = el.getAttribute("style");
  if (style) {
    const safe = cleanStyle(style);
    if (safe) out.setAttribute("style", safe);
  }
  out.appendChild(children);
  return out;
}

/** Whitelist-clean a piece of HTML (tags, and a short list of harmless CSS properties). */
export function sanitizeHtml(html: string): string {
  const parsed = new DOMParser().parseFromString(`<body>${html}</body>`, "text/html");
  const box = document.createElement("div");
  parsed.body.childNodes.forEach((c) => {
    const cleaned = cleanNode(c, document);
    if (cleaned) box.appendChild(cleaned);
  });
  return box.innerHTML;
}

/** HTML for display/editing from whatever is stored (plain text from older summaries or the mobile app, or HTML). */
export function toHtml(stored: string | null | undefined): string {
  if (!stored) return "";
  if (!looksLikeHtml(stored)) return escapeHtml(stored).replace(/\r?\n/g, "<br>");
  return sanitizeHtml(stored);
}

/** True when there is no visible text (e.g. an emptied editor leaves "<br>"). */
export function isBlankHtml(html: string): boolean {
  return html.replace(/<[^>]*>|&nbsp;|\s/g, "") === "";
}

/** What to send to the server: null when empty, otherwise cleaned HTML. */
export function forSave(editorHtml: string): string | null {
  return isBlankHtml(editorHtml) ? null : sanitizeHtml(editorHtml);
}

/** Classes that bring back list bullets/numbers (Tailwind resets them) inside formatted text. */
export const RICH_TEXT_CLASSES =
  "[&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_p]:my-0 [&_li]:my-0 break-words";
