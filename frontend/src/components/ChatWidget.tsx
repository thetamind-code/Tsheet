import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import SetupAssistantPanel from "./SetupAssistantPanel";
import { ApiError, documentsApi, type RagSource, type RagStatus } from "../lib/api";

type Mode = "ask" | "search" | "setup";

interface Msg {
  id: number;
  role: "user" | "assistant";
  /** text = plain message; results = search hits */
  kind: "text" | "results";
  text: string;
  sources?: RagSource[];
  /** how the answer was produced (assistant text only) */
  mode?: "answer" | "passages" | "none";
  error?: boolean;
}

const MAX_KEPT = 30;

function load(key: string): Msg[] {
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Msg[]) : [];
  } catch {
    return [];
  }
}

function SourceCard({ s, open, onToggle }: { s: RagSource; open: boolean; onToggle: () => void }) {
  return (
    <li id={`src-${s.n}`} className="rounded-md border border-line bg-surface">
      <button type="button" onClick={onToggle} aria-expanded={open}
        className="w-full text-left px-2.5 py-1.5 flex items-start gap-2">
        <span className={`mt-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded text-[10px] font-semibold px-1 ${s.cited ? "bg-brass text-white" : "bg-line text-ink-soft"}`}>
          {s.n}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-xs font-semibold text-ink truncate">{s.filename}</span>
          {s.locator && <span className="block text-[11px] text-ink-soft truncate">{s.locator}</span>}
        </span>
        <span className="text-[11px] text-ink-soft mt-0.5">{open ? "Hide" : "Show"}</span>
      </button>
      {open && <p className="px-2.5 pb-2 text-xs text-ink whitespace-pre-wrap max-h-48 overflow-y-auto border-t border-line pt-2">{s.text}</p>}
    </li>
  );
}

function Sources({ sources, defaultOpen, highlight }: { sources: RagSource[]; defaultOpen: boolean; highlight: number | null }) {
  const [show, setShow] = useState(defaultOpen);
  const [openN, setOpenN] = useState<number | null>(null);
  useEffect(() => { if (highlight !== null) { setShow(true); setOpenN(highlight); } }, [highlight]);
  if (!sources.length) return null;
  const ordered = [...sources].sort((a, b) => Number(b.cited) - Number(a.cited) || a.n - b.n);
  return (
    <div className="mt-2">
      <button type="button" onClick={() => setShow((v) => !v)} aria-expanded={show} className="text-[11px] font-semibold text-primary hover:underline">
        {show ? "Hide sources" : `Sources (${sources.length})`}
      </button>
      {show && (
        <ul className="mt-1.5 space-y-1.5">
          {ordered.map((s) => <SourceCard key={s.n} s={s} open={openN === s.n} onToggle={() => setOpenN(openN === s.n ? null : s.n)} />)}
        </ul>
      )}
    </div>
  );
}

function Answer({ m }: { m: Msg }) {
  const [highlight, setHighlight] = useState<number | null>(null);
  const parts = m.text.split(/(\[\d{1,2}\])/g);
  const known = new Set((m.sources ?? []).map((s) => s.n));
  return (
    <>
      <p className={`whitespace-pre-wrap break-words ${m.error ? "text-danger" : ""}`}>
        {parts.map((p, i) => {
          const hit = /^\[(\d{1,2})\]$/.exec(p);
          if (hit && known.has(Number(hit[1]))) {
            const n = Number(hit[1]);
            return (
              <button key={i} type="button" onClick={() => setHighlight(n)} aria-label={`Show source ${n}`}
                className="align-super text-[10px] font-semibold text-brass hover:underline px-0.5">
                [{n}]
              </button>
            );
          }
          return <Fragment key={i}>{p}</Fragment>;
        })}
      </p>
      {m.sources && m.sources.length > 0 && <Sources sources={m.sources} defaultOpen={m.mode === "passages"} highlight={highlight} />}
    </>
  );
}

/** Floating assistant for managers and admins: click the round button to open a chat that answers from the
 *  documents uploaded in the Documents menu (with citations), or just searches them. */
export default function ChatWidget({ userId, organizationId, isSuperuser = false }: { userId: string; organizationId?: string; isSuperuser?: boolean }) {
  const storeKey = `tsheet.docchat.v1.${userId}`;
  const [status, setStatus] = useState<RagStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("ask");
  const [msgs, setMsgs] = useState<Msg[]>(() => load(storeKey));
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const idRef = useRef(msgs.reduce((m, x) => Math.max(m, x.id), 0) + 1);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fabRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    documentsApi.status().then(setStatus).catch(() => setStatus(null));
  }, []);

  useEffect(() => {
    try { sessionStorage.setItem(storeKey, JSON.stringify(msgs.slice(-MAX_KEPT))); } catch { /* private window: keep in memory only */ }
  }, [msgs, storeKey]);

  useEffect(() => {
    if (open) {
      listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
      inputRef.current?.focus();
    }
  }, [open, msgs, pending]);

  const close = useCallback(() => { setOpen(false); fabRef.current?.focus(); }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, close]);

  // The Setup tab doesn't need document search, so the assistant stays available when that is switched off or unreachable.
  const docsOn = !!status?.enabled;
  const effMode: Mode = docsOn ? mode : "setup";
  const ready = !!status?.configured;
  const push = (m: Omit<Msg, "id">) => setMsgs((prev) => [...prev, { ...m, id: idRef.current++ }]);

  async function send() {
    const text = input.trim();
    if (!text || pending || !ready || !status) return;
    setInput("");
    const history = msgs
      .filter((m) => m.kind === "text" && !m.error)
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.text }));
    push({ role: "user", kind: "text", text });
    setPending(true);
    try {
      if (mode === "ask") {
        const r = await documentsApi.ask(text, history, organizationId);
        push({ role: "assistant", kind: "text", text: r.answer, sources: r.sources, mode: r.mode });
      } else {
        const r = await documentsApi.search(text, organizationId, 6);
        const sources: RagSource[] = r.results.map((p, i) => ({ n: i + 1, ...p, cited: false }));
        push({
          role: "assistant", kind: "results", sources, mode: "passages",
          text: sources.length ? `Top ${sources.length} matching passage${sources.length > 1 ? "s" : ""}:` : "Nothing matched. Try different words.",
        });
      }
    } catch (e) {
      push({ role: "assistant", kind: "text", error: true, text: e instanceof ApiError ? e.message : "Something went wrong. Please try again." });
    } finally {
      setPending(false);
    }
  }

  // ---- drag the window by its header (position is remembered; double-click the header to put it back in the corner)
  const POS_KEY = "tsheet.assistant.pos";
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(() => {
    try {
      const raw = localStorage.getItem(POS_KEY);
      const v = raw ? (JSON.parse(raw) as { left: number; top: number }) : null;
      return v && Number.isFinite(v.left) && Number.isFinite(v.top) ? v : null;
    } catch { return null; }
  });
  const dragRef = useRef<{ dx: number; dy: number } | null>(null);
  const clampPos = useCallback((left: number, top: number) => {
    const el = dialogRef.current;
    const w = el?.offsetWidth ?? 400, h = el?.offsetHeight ?? 600;
    return { left: Math.min(Math.max(0, left), Math.max(0, window.innerWidth - w)), top: Math.min(Math.max(0, top), Math.max(0, window.innerHeight - Math.min(h, 80))) };
  }, []);
  useEffect(() => {
    const onResize = () => setPos((p) => (p ? clampPos(p.left, p.top) : p));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [clampPos]);
  function dragStart(e: React.PointerEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest("button")) return;
    const el = dialogRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    dragRef.current = { dx: e.clientX - r.left, dy: e.clientY - r.top };
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* not supported */ }
  }
  function dragMove(e: React.PointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    if (d) setPos(clampPos(e.clientX - d.dx, e.clientY - d.dy));
  }
  function dragEnd() {
    if (!dragRef.current) return;
    dragRef.current = null;
    setPos((p) => {
      try { if (p) localStorage.setItem(POS_KEY, JSON.stringify(p)); } catch { /* ignore */ }
      return p;
    });
  }
  function resetPos() {
    setPos(null);
    try { localStorage.removeItem(POS_KEY); } catch { /* ignore */ }
  }

  function clear() {
    setMsgs([]);
    try { sessionStorage.removeItem(storeKey); } catch { /* ignore */ }
  }

  const fab = !open ? (
      <button ref={fabRef} type="button" onClick={() => setOpen(true)} aria-label="Open Tsheet assistant"
        className="fixed bottom-5 right-5 z-50 h-14 w-14 rounded-full bg-primary text-primary-foreground shadow-lg hover:bg-primary-hover flex items-center justify-center focus:outline-none focus-visible:ring-2 focus-visible:ring-brass focus-visible:ring-offset-2">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.6A8 8 0 1 1 21 12z" />
          <path d="M8.5 11h7M8.5 14h4" />
        </svg>
      </button>
  ) : null;

  const placeholder = effMode === "ask" ? "Ask about your documents…" : "Search your documents…";
  return (
    <>
    {fab}
    <div ref={dialogRef} role="dialog" aria-label="Tsheet assistant" hidden={!open}
      style={pos ? { left: pos.left, top: pos.top, right: "auto", bottom: "auto" } : undefined}
      className={`${open ? "" : "hidden "}fixed z-50 bottom-5 right-5 w-[400px] max-w-[calc(100vw-2rem)] h-[600px] max-h-[calc(100vh-2.5rem)] bg-surface border border-line rounded-xl shadow-2xl flex flex-col overflow-hidden`}>
      <div onPointerDown={dragStart} onPointerMove={dragMove} onPointerUp={dragEnd} onPointerCancel={dragEnd} onDoubleClick={(e) => { if (!(e.target as HTMLElement).closest("button")) resetPos(); }}
        title="Drag to move · double-click to reset" style={{ touchAction: "none" }}
        className="bg-primary text-primary-foreground px-4 py-3 flex items-center gap-2 cursor-move select-none">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold leading-tight">Tsheet assistant</div>
          <div className="text-[11px] opacity-80 leading-tight">
            {effMode === "setup" ? "Set up a project step by step" : status && status.documents > 0 ? `${status.documents} document${status.documents > 1 ? "s" : ""} searchable` : "No documents yet"}
          </div>
        </div>
        {effMode !== "setup" && msgs.length > 0 && (
          <button type="button" onClick={clear} className="text-[11px] font-semibold px-2 h-7 rounded hover:bg-white/15">Clear</button>
        )}
        <button type="button" onClick={close} aria-label="Minimize assistant" className="h-8 w-8 rounded hover:bg-white/15 flex items-center justify-center">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M5 12h14" /></svg>
        </button>
      </div>

      <div className="px-3 pt-2.5 pb-2 border-b border-line bg-paper">
        <div role="tablist" aria-label="Mode" className="inline-flex rounded-md border border-line bg-surface p-0.5">
          {(docsOn ? (["ask", "search", "setup"] as Mode[]) : (["setup"] as Mode[])).map((m) => (
            <button key={m} role="tab" type="button" aria-selected={effMode === m} onClick={() => setMode(m)}
              className={`h-7 px-3 rounded text-xs font-semibold ${effMode === m ? "bg-primary text-primary-foreground" : "text-ink-soft hover:text-ink"}`}>
              {m === "ask" ? "Ask" : m === "search" ? "Search" : "Setup"}
            </button>
          ))}
        </div>
        <span className="ml-2 text-[11px] text-ink-soft">{effMode === "ask" ? "Get an answer with sources" : effMode === "search" ? "Find matching passages" : "Create a project, bill codes, people"}</span>
      </div>

      <div className={`flex-1 min-h-0 bg-paper ${effMode === "setup" ? "flex flex-col" : "hidden"}`}>
        <SetupAssistantPanel isSuperuser={isSuperuser} />
      </div>

      <div ref={listRef} className={`flex-1 overflow-y-auto px-3 py-3 space-y-3 bg-paper ${effMode === "setup" ? "hidden" : ""}`} aria-live="polite">
        {!ready && status && (
          <div role="alert" className="rounded-md border border-warning/40 bg-warning-bg text-warning text-xs px-3 py-2">
            Document search isn't available right now. {status?.message}
          </div>
        )}
        {ready && status && msgs.length === 0 && (
          <div className="text-sm text-ink-soft px-1 pt-2">
            {status.documents > 0
              ? "Ask about the policies, sheets and files your admin has added. Answers show the passages they come from."
              : status.needs_reindex > 0
              ? "The documents are being refreshed for a new search model. An admin needs to re-index them from the Documents menu."
              : "Nothing has been added yet. Admins can upload PDF, Word, Excel and text files from the Documents menu."}
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <div className={`max-w-[92%] rounded-lg px-3 py-2 text-sm ${m.role === "user" ? "bg-primary text-primary-foreground" : "bg-surface border border-line text-ink"}`}>
              {m.role === "user" ? <p className="whitespace-pre-wrap break-words">{m.text}</p> : <Answer m={m} />}
            </div>
          </div>
        ))}
        {pending && (
          <div className="flex justify-start">
            <div className="rounded-lg px-3 py-2 bg-surface border border-line text-ink-soft text-sm" aria-label="Working on it">
              <span className="inline-flex gap-1">
                {[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 rounded-full bg-ink-faint animate-pulse" style={{ animationDelay: `${i * 150}ms` }} />)}
              </span>
            </div>
          </div>
        )}
      </div>

      <form onSubmit={(e) => { e.preventDefault(); void send(); }} className={`border-t border-line bg-surface p-2.5 items-end gap-2 ${effMode === "setup" ? "hidden" : "flex"}`}>
        <textarea ref={inputRef} value={input} rows={1} maxLength={1000} disabled={!ready} aria-label={placeholder} placeholder={placeholder}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }}
          className="flex-1 resize-none max-h-28 min-h-10 rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink disabled:opacity-60"
          style={{ fieldSizing: "content" } as React.CSSProperties} />
        <button type="submit" disabled={!ready || pending || !input.trim()} aria-label="Send"
          className="h-10 w-10 rounded-md bg-primary text-primary-foreground flex items-center justify-center disabled:opacity-50">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M22 2 11 13M22 2l-7 20-4-9-9-4 20-7z" /></svg>
        </button>
      </form>
    </div>
    </>
  );
}
