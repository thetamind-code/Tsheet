// Setup assistant: a chat that sets up a project step by step (project, positions, bill codes, approvers, people).
// It lives as the "Setup" tab of the Document assistant bubble. The assistant proposes; nothing is created until the user
// clicks Create, and creation goes through the normal APIs as the signed-in user.
import { Fragment, useEffect, useRef, useState } from "react";
import { ApiError } from "../lib/api";
import { bodyWithEdits, loadContext, proposalProblem, setupAssistantApi, type SetupContext, type SetupEvent, type SetupProposal, type SetupTurn } from "../lib/setupAssistantApi";

interface Msg {
  from: "bot" | "me" | "note";
  text: string;
}

const RELOAD_AFTER = new Set(["project", "position", "bill_code", "user"]);

function Rich({ text }: { text: string }) {
  // **bold** only; everything else is plain text.
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : <Fragment key={i}>{part}</Fragment>
      )}
    </>
  );
}

export default function SetupAssistantPanel({ isSuperuser = false }: { isSuperuser?: boolean }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [proposal, setProposal] = useState<SetupProposal | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [quick, setQuick] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [finished, setFinished] = useState(false);
  const stateRef = useRef<Record<string, unknown> | null>(null);
  const ctxRef = useRef<SetupContext | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const push = (m: Msg) => setMsgs((prev) => [...prev, m]);

  function apply(t: SetupTurn) {
    stateRef.current = t.state;
    push({ from: "bot", text: t.reply });
    setProposal(t.proposal);
    setEdits({});
    setQuick(t.quick_replies);
    setFinished(t.finished);
  }

  async function turn(message: string, event?: SetupEvent): Promise<SetupTurn | null> {
    try {
      if (!ctxRef.current) ctxRef.current = await loadContext(isSuperuser);
      const t = await setupAssistantApi.turn({ message, state: stateRef.current, event, context: ctxRef.current });
      apply(t);
      return t;
    } catch (e) {
      push({ from: "note", text: e instanceof ApiError ? e.message : "I couldn't reach the server. Try again in a moment." });
      return null;
    }
  }

  async function run(p: SetupProposal, values: Record<string, string> = {}) {
    setBusy(true);
    setProposal(null);
    setQuick([]);
    let event: SetupEvent;
    try {
      const sent = bodyWithEdits(p, values);
      const result = await setupAssistantApi.run(p, sent);
      event = { type: "created", kind: p.kind, result, request_body: sent };
      push({ from: "note", text: `✓ ${p.title.replace(/\?$/, "").replace(/^Create /, "Created ").replace(/^Add /, "Added ").replace(/^Set /, "Set ").replace(/^Save /, "Saved ")}` });
      const tp = (result as { temporary_password?: string } | null)?.temporary_password;
      if (p.kind === "user" && tp) push({ from: "note", text: `Temporary password (shown once): ${tp}` });
      if (RELOAD_AFTER.has(p.kind)) ctxRef.current = await loadContext(isSuperuser);
      // Tell the app so the page the user has open (Project Position, Projects, ...) refreshes its list.
      try {
        window.dispatchEvent(new window.CustomEvent("tsheet:data-changed", { detail: { kind: p.kind } }));
      } catch {
        /* a refresh hint must never turn a successful create into an error */
      }
    } catch (e) {
      event = { type: "failed", kind: p.kind, error: e instanceof ApiError ? e.message : "Something went wrong." };
    }
    await turn("", event);
    setBusy(false);
  }

  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setBusy(true);
    setQuick([]);
    push({ from: "me", text: message });
    const t = await turn(message);
    setBusy(false);
    if (t?.execute && t.proposal) await run(t.proposal, edits);
  }

  async function cancel() {
    if (busy) return;
    setBusy(true);
    setProposal(null);
    await turn("", { type: "cancelled" });
    setBusy(false);
  }

  function restart() {
    stateRef.current = null;
    ctxRef.current = null;
    setMsgs([]);
    setProposal(null);
    setFinished(false);
    setBusy(true);
    turn("").finally(() => setBusy(false));
  }

  useEffect(() => {
    restart();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [msgs, proposal, busy]);

  const problem = proposal ? proposalProblem(proposal, edits) : null;

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2.5" aria-live="polite">
        {msgs.map((m, i) =>
          m.from === "note" ? (
            <p key={i} className="text-[11.5px] text-ink-soft px-1">{m.text}</p>
          ) : (
            <div key={i} className={`flex ${m.from === "me" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[88%] rounded-lg px-3 py-2 text-[13px] leading-relaxed whitespace-pre-wrap ${m.from === "me" ? "bg-primary text-primary-foreground" : "bg-paper text-ink border border-line"}`}>
                <Rich text={m.text} />
              </div>
            </div>
          )
        )}
        {proposal && (
          <div className="border border-line rounded-lg bg-surface">
            <p className="px-3 py-2 text-xs font-semibold text-ink border-b border-line">{proposal.title}</p>
            {proposal.summary.length > 0 && (
              <dl className="px-3 pt-2 text-xs space-y-1">
                {proposal.summary.map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3">
                    <dt className="text-ink-soft">{k}</dt>
                    <dd className="text-ink font-medium text-right break-words">{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            {(proposal.fields ?? []).length > 0 && (
              <div className="px-3 py-2 space-y-2">
                {proposal.fields.map((f) => {
                  const id = `sa-${proposal.kind}-${f.key}`;
                  const val = edits[f.key] ?? String(f.value ?? "");
                  const cls = "w-full h-8 rounded-md border border-line bg-paper px-2 text-xs text-ink focus:outline-none focus:border-primary";
                  return (
                    <div key={f.key}>
                      <label htmlFor={id} className="block text-[11px] text-ink-soft mb-0.5">
                        {f.label}
                        {f.required && " *"}
                      </label>
                      {f.type === "select" ? (
                        <select id={id} value={val} disabled={busy} onChange={(e) => setEdits({ ...edits, [f.key]: e.target.value })} className={cls}>
                          {(f.options ?? []).map(([v, l]) => (
                            <option key={v} value={v}>{l}</option>
                          ))}
                        </select>
                      ) : (
                        <input
                          id={id}
                          type={f.type === "number" ? "number" : f.type === "date" ? "date" : "text"}
                          step={f.type === "number" ? "any" : undefined}
                          min={f.type === "number" ? 0 : undefined}
                          value={val}
                          disabled={busy}
                          onChange={(e) => setEdits({ ...edits, [f.key]: e.target.value })}
                          className={cls}
                        />
                      )}
                    </div>
                  );
                })}
                {problem && <p className="text-[11px] text-danger">{problem}</p>}
              </div>
            )}
            <div className="flex gap-2 px-3 py-2 border-t border-line">
              <button type="button" disabled={busy || !!problem} onClick={() => run(proposal, edits)} className="h-8 px-4 rounded-md bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50">
                Create
              </button>
              <button type="button" disabled={busy} onClick={cancel} className="h-8 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper disabled:opacity-50">
                Skip
              </button>
            </div>
          </div>
        )}
        {busy && <p className="text-[11.5px] text-ink-soft px-1">Working…</p>}
        <div ref={endRef} />
      </div>
      <div className="border-t border-line px-3 pt-2 pb-3 space-y-2">
        {quick.length > 0 && !busy && (
          <div className="flex flex-wrap gap-1.5">
            {quick
              .filter((q) => !(proposal && /^(create|skip)$/i.test(q)))
              .map((q) => (
                <button key={q} type="button" onClick={() => send(q)} className="px-2.5 h-7 rounded-full border border-line text-xs text-ink hover:bg-paper">
                  {q}
                </button>
              ))}
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
          className="flex gap-2"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={busy}
            placeholder={finished ? "Say “start over” to set up another project" : "Type your answer…"}
            aria-label="Your answer"
            className="flex-1 h-9 rounded-md border border-line bg-paper px-3 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:border-primary disabled:opacity-60"
          />
          <button type="submit" disabled={busy || !input.trim()} className="h-9 px-3 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-50">
            Send
          </button>
        </form>
        <button type="button" onClick={restart} disabled={busy} className="text-[11px] text-ink-soft hover:underline disabled:opacity-50">
          Start over
        </button>
      </div>
    </div>
  );
}
