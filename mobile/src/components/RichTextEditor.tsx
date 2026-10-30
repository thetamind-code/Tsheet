// Small rich-text editor for the Weekly Summary: a toolbar (font, size, colour, bold,
// italic, underline, strikethrough, bullets, numbering, alignment, undo/redo, clear
// formatting) above an editable box. Built on the browser's own editing commands, so
// it adds no dependencies. `value` / `onChange` carry HTML.
import { useEffect, useRef, useState } from "react";
import { RICH_TEXT_CLASSES, isBlankHtml, sanitizeHtml, toHtml } from "../lib/richText";

const FONTS = [
  { label: "Default", value: "inherit" },
  { label: "Serif", value: "Georgia, serif" },
  { label: "Monospace", value: "'Courier New', monospace" },
  { label: "Arial", value: "Arial, sans-serif" },
  { label: "Verdana", value: "Verdana, sans-serif" },
];
const SIZES = [
  { label: "Small", px: 12 },
  { label: "Normal", px: 14 },
  { label: "Large", px: 18 },
  { label: "Huge", px: 24 },
];
const COLORS = [
  { label: "Ink", value: "#1F2937" },
  { label: "Navy", value: "#23345A" },
  { label: "Brass", value: "#A9762F" },
  { label: "Green", value: "#2F7D4F" },
  { label: "Red", value: "#A6382A" },
  { label: "Grey", value: "#6B7280" },
];

type Active = { bold: boolean; italic: boolean; underline: boolean; strike: boolean; ul: boolean; ol: boolean };
const NONE: Active = { bold: false, italic: false, underline: false, strike: false, ul: false, ol: false };

type Props = {
  id?: string;
  value: string;
  onChange: (html: string) => void;
  disabled?: boolean;
  /** Blocks typing and the toolbar (used while dictation is filling the box). */
  readOnly?: boolean;
  placeholder?: string;
};

export default function RichTextEditor({ id, value, onChange, disabled, readOnly, placeholder }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<Active>(NONE);
  const [menu, setMenu] = useState<"font" | "size" | "color" | null>(null);
  const locked = !!disabled || !!readOnly;

  // Push outside changes (loading a week, dictation) into the box without disturbing typing.
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (el.innerHTML !== value) el.innerHTML = toHtml(value);
  }, [value]);

  // Keep the bold/italic/list buttons in step with the caret.
  useEffect(() => {
    function update() {
      const el = ref.current;
      const sel = window.getSelection();
      if (!el || !sel || !sel.anchorNode || !el.contains(sel.anchorNode)) return;
      const q = (c: string) => {
        try {
          return document.queryCommandState(c);
        } catch {
          return false;
        }
      };
      setActive({
        bold: q("bold"), italic: q("italic"), underline: q("underline"), strike: q("strikeThrough"),
        ul: q("insertUnorderedList"), ol: q("insertOrderedList"),
      });
    }
    document.addEventListener("selectionchange", update);
    return () => document.removeEventListener("selectionchange", update);
  }, []);

  function emit() {
    if (ref.current) onChange(ref.current.innerHTML);
  }

  function exec(cmd: string, arg?: string) {
    const el = ref.current;
    if (!el || locked) return;
    el.focus();
    document.execCommand("styleWithCSS", false, "true");
    document.execCommand(cmd, false, arg);
    emit();
  }

  function applySize(px: number) {
    const el = ref.current;
    if (!el || locked) return;
    el.focus();
    document.execCommand("styleWithCSS", false, "true");
    // Apply the largest built-in size, then swap it for the exact pixel size we want.
    document.execCommand("fontSize", false, "7");
    el.querySelectorAll<HTMLElement>("font[size='7'], span").forEach((n) => {
      if (n.tagName === "FONT" || n.style.fontSize === "xxx-large") {
        const span = n.tagName === "FONT" ? document.createElement("span") : n;
        if (n.tagName === "FONT") {
          while (n.firstChild) span.appendChild(n.firstChild);
          n.replaceWith(span);
        }
        span.style.fontSize = `${px}px`;
      }
    });
    emit();
  }

  const keep = (e: React.MouseEvent) => e.preventDefault(); // clicking the toolbar must not steal the selection

  const btn = (on?: boolean) =>
    `h-7 min-w-7 px-1.5 inline-flex items-center justify-center rounded text-xs transition-colors disabled:opacity-40 ${
      on ? "bg-primary-soft text-primary" : "text-ink-soft hover:bg-paper hover:text-primary"
    }`;

  function Tool({ label, cmd, arg, on, children }: { label: string; cmd: string; arg?: string; on?: boolean; children: React.ReactNode }) {
    return (
      <button type="button" title={label} aria-label={label} disabled={locked} onMouseDown={keep} onClick={() => exec(cmd, arg)} className={btn(on)}>
        {children}
      </button>
    );
  }

  const Sep = () => <span className="w-px h-5 bg-line mx-1" aria-hidden="true" />;

  function Dropdown({ name, title, label, children }: { name: "font" | "size" | "color"; title?: string; label: React.ReactNode; children: React.ReactNode }) {
    return (
      <div className="relative">
        <button
          type="button"
          disabled={locked}
          onMouseDown={keep}
          onClick={() => setMenu(menu === name ? null : name)}
          className={btn(menu === name) + " gap-1"}
          title={title}
          aria-label={title}
          aria-haspopup="true"
          aria-expanded={menu === name}
        >
          {label}
          <span className="text-[9px]">▾</span>
        </button>
        {menu === name && (
          <div onMouseDown={keep} className="absolute z-20 left-0 top-8 min-w-32 rounded-md border border-line bg-surface shadow-md p-1">
            {children}
          </div>
        )}
      </div>
    );
  }

  const item = "w-full text-left px-2 py-1 rounded text-xs text-ink hover:bg-paper";

  return (
    <div className={`rounded-md border border-line bg-surface focus-within:border-primary transition-colors ${locked ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-center gap-0.5 px-2 py-1.5 border-b border-line bg-paper rounded-t-md" role="toolbar" aria-label="Text formatting">
        <Dropdown name="font" label="Font">
          {FONTS.map((f) => (
            <button key={f.label} type="button" className={item} style={{ fontFamily: f.value }} onClick={() => { exec("fontName", f.value); setMenu(null); }}>
              {f.label}
            </button>
          ))}
        </Dropdown>
        <Dropdown name="size" label="Size">
          {SIZES.map((s) => (
            <button key={s.label} type="button" className={item} onClick={() => { applySize(s.px); setMenu(null); }}>
              {s.label} <span className="text-ink-faint">{s.px}px</span>
            </button>
          ))}
        </Dropdown>
        <Dropdown name="color" title="Text colour" label={<span className="font-bold underline decoration-[3px] decoration-brass">A</span>}>
          <div className="grid grid-cols-3 gap-1 p-1">
            {COLORS.map((c) => (
              <button
                key={c.value}
                type="button"
                title={c.label}
                aria-label={`Text colour ${c.label}`}
                onClick={() => { exec("foreColor", c.value); setMenu(null); }}
                className="h-6 w-6 rounded border border-line"
                style={{ backgroundColor: c.value }}
              />
            ))}
          </div>
        </Dropdown>
        <Sep />
        <Tool label="Bold" cmd="bold" on={active.bold}><b>B</b></Tool>
        <Tool label="Italic" cmd="italic" on={active.italic}><i className="font-serif">I</i></Tool>
        <Tool label="Underline" cmd="underline" on={active.underline}><u>U</u></Tool>
        <Tool label="Strikethrough" cmd="strikeThrough" on={active.strike}><s>S</s></Tool>
        <Sep />
        <Tool label="Bulleted list" cmd="insertUnorderedList" on={active.ul}>• List</Tool>
        <Tool label="Numbered list" cmd="insertOrderedList" on={active.ol}>1. List</Tool>
        <Sep />
        <Tool label="Align left" cmd="justifyLeft">⇤</Tool>
        <Tool label="Align centre" cmd="justifyCenter">↔</Tool>
        <Sep />
        <Tool label="Undo" cmd="undo">↶</Tool>
        <Tool label="Redo" cmd="redo">↷</Tool>
        <Tool label="Clear formatting" cmd="removeFormat">Tx</Tool>
      </div>
      <div className="relative">
        {isBlankHtml(value) && placeholder && (
          <span className="absolute left-3 top-2 text-sm text-ink-faint pointer-events-none select-none">{placeholder}</span>
        )}
        <div
          id={id}
          ref={ref}
          role="textbox"
          aria-multiline="true"
          aria-label="Weekly Summary"
          contentEditable={!locked}
          suppressContentEditableWarning
          onInput={emit}
          onBlur={() => {
            // Tidy whatever the browser produced (stray tags, scripts pasted in) when leaving the box.
            const el = ref.current;
            if (el) {
              const clean = sanitizeHtml(el.innerHTML);
              if (clean !== el.innerHTML) el.innerHTML = clean;
              emit();
            }
          }}
          onPaste={(e) => {
            // Paste as plain text so outside styles don't sneak in.
            e.preventDefault();
            const text = e.clipboardData.getData("text/plain");
            document.execCommand("insertText", false, text);
          }}
          className={`min-h-[84px] px-3 py-2 text-sm text-ink outline-none ${RICH_TEXT_CLASSES}`}
        />
      </div>
    </div>
  );
}
