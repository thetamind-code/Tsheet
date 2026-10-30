// Advanced Insights — a chat box where the admin describes a chart in plain language. The backend asks the
// AI model for a chart spec (or falls back to keyword matching), runs it as a safe query and returns the data;
// the chart components below draw it. Follow-ups such as "make it a pie chart" change the chart on screen.
import { useEffect, useRef, useState } from "react";
import { ApiError, insightsApi, type InsightsChartResult, type InsightsStatus } from "../lib/api";
import { XIcon } from "../lib/ui";
import { ChartCard, ColumnChart, DonutChart, HBarChart, LineChart, SERIES, type Datum } from "./charts";

interface Message {
  id: number;
  from: "user" | "assistant";
  text: string;
  tone?: "error";
}

interface ChartItem {
  id: number;
  prompt: string;
  result: InsightsChartResult;
}

const EXAMPLES = [
  "Bar chart of logged hours by project for the last 90 days",
  "Weekly approved vs. submitted hours as a line chart",
  "Pie chart of users by role",
  "Top 10 employees by hours this quarter",
  "Assignments per project role as a column chart",
  "Overdue tasks by owner",
  "How many people are on project Apollo?",
  "Total invoiced this year",
];

function toCsv(columns: string[], rows: (string | number)[][]): string {
  const q = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`;
  return [columns, ...rows].map((r) => r.map(q).join(",")).join("\n");
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Pie charts only have six distinguishable colours: keep the biggest five slices and fold the rest into "Other". */
function pieData(labels: string[], values: number[]): Datum[] {
  const items = labels.map((label, i) => ({ label, value: values[i] })).filter((d) => d.value > 0).sort((a, b) => b.value - a.value);
  if (items.length <= 6) return items;
  return [...items.slice(0, 5), { label: "Other", value: items.slice(5).reduce((s, d) => s + d.value, 0) }];
}

function ChartBody({ r }: { r: InsightsChartResult }) {
  const labels = r.labels ?? [];
  const series = r.series ?? [];
  if (r.chart === "metric") {
    return (
      <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${Math.min(series.length || 1, 3)}, minmax(0, 1fr))` }}>
        {series.map((s) => (
          <div key={s.key} className="rounded-lg border border-line bg-paper px-4 py-5 text-center">
            <p className="text-4xl font-semibold text-ink tabular-nums">
              {Number(s.values[0] ?? 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}
              <span className="text-xl font-medium text-ink-soft">{s.unit}</span>
            </p>
            <p className="mt-1.5 text-xs text-ink-faint">{s.name}</p>
          </div>
        ))}
      </div>
    );
  }
  if (r.chart === "line") {
    return (
      <LineChart labels={labels} series={series.map((s, i) => ({ name: s.name, color: SERIES[i % SERIES.length], values: s.values }))} unit={series[0]?.unit ?? ""} />
    );
  }
  if (r.chart === "pie") {
    return <DonutChart data={pieData(labels, series[0]?.values ?? [])} centerLabel={series[0]?.name ?? "Total"} />;
  }
  // bar / column: one chart per measure when several were asked for.
  const one = (s: (typeof series)[number], i: number) => {
    const data: Datum[] = labels.map((label, k) => ({ label, value: s.values[k] }));
    const color = series.length > 1 ? SERIES[i % SERIES.length] : undefined;
    return r.chart === "column" ? <ColumnChart data={data} unit={s.unit} color={color} /> : <HBarChart data={data} unit={s.unit} color={color} />;
  };
  return (
    <div className="space-y-5">
      {series.map((s, i) => (
        <div key={s.key}>
          {series.length > 1 && (
            <p className="text-xs font-medium text-ink mb-2 flex items-center gap-2">
              <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ background: SERIES[i % SERIES.length] }} />
              {s.name}
            </p>
          )}
          {one(s, i)}
        </div>
      ))}
    </div>
  );
}

function ResultCard({ item, onRemove }: { item: ChartItem; onRemove: () => void }) {
  const r = item.result;
  const columns = r.columns ?? [];
  const rows = r.rows ?? [];
  const sub = [r.dataset_label, r.period_label].filter(Boolean).join(" · ");
  const engine = r.engine
    ? r.engine.engine === "ai"
      ? `AI model ${r.engine.model ?? ""} · ${r.engine.seconds}s`
      : r.engine.engine === "examples"
        ? "Saved example"
        : "Keyword matching (no AI model)"
    : "";
  return (
    <div className="relative">
      <ChartCard title={r.title ?? "Chart"} subtitle={sub} columns={columns} rows={rows} empty={rows.length === 0}>
        {r.chart === "table" ? (
          <div className="max-h-72 overflow-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-[11px] text-ink-faint border-b border-line">
                  {columns.map((c) => (
                    <th key={c} className="pb-1.5 font-medium">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, i) => (
                  <tr key={i} className="border-b border-line last:border-0 text-ink">
                    {row.map((cell, j) => (
                      <td key={j} className={`py-1.5 ${j > 0 ? "font-mono tabular-nums" : ""}`}>{cell}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <ChartBody r={r} />
        )}
        <div className="mt-4 pt-3 border-t border-line flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-faint">
          <span title={`“${item.prompt}”`} className="truncate max-w-[60%]">“{item.prompt}” · {engine}</span>
          <span className="flex items-center gap-3">
            <button className="hover:text-ink" onClick={() => download(`${(r.title ?? "chart").replace(/[^\w]+/g, "-").toLowerCase()}.csv`, toCsv(columns, rows))}>
              Download CSV
            </button>
            <button className="hover:text-danger inline-flex items-center gap-1" onClick={onRemove}>
              <XIcon size={10} /> Remove
            </button>
          </span>
        </div>
      </ChartCard>
    </div>
  );
}

export default function AdvancedInsightsTab() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [waited, setWaited] = useState(0);
  const [charts, setCharts] = useState<ChartItem[]>([]);
  const [focusId, setFocusId] = useState<number | null>(null); // the chart a follow-up will change
  const [status, setStatus] = useState<InsightsStatus | null>(null);
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    insightsApi.status().then(setStatus).catch(() => setStatus(null));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  useEffect(() => {
    if (!busy) return setWaited(0);
    const t = setInterval(() => setWaited((w) => w + 1), 1000);
    return () => clearInterval(t);
  }, [busy]);

  const focus = charts.find((c) => c.id === focusId) ?? null;

  async function send(text: string) {
    const prompt = text.trim();
    if (!prompt || busy) return;
    setDraft("");
    setBusy(true);
    const userId = nextId.current++;
    setMessages((m) => [...m, { id: userId, from: "user", text: prompt }]);
    try {
      const result = await insightsApi.chart(prompt, focus?.result.spec ?? null);
      const extra = (result.warnings ?? []).map((w) => ({ id: nextId.current++, from: "assistant" as const, text: w, tone: "error" as const }));
      if (result.ok) {
        setCharts((c) => [{ id: userId, prompt, result }, ...c]);
        setFocusId(userId);
      }
      setMessages((m) => [...m, ...extra, { id: nextId.current++, from: "assistant", text: result.ok ? result.message : result.message, tone: result.ok ? undefined : "error" }]);
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : "Something went wrong while building the chart.";
      setMessages((m) => [...m, { id: nextId.current++, from: "assistant", text: msg, tone: "error" }]);
    } finally {
      setBusy(false);
    }
  }

  const dot = !status ? "bg-ink-faint" : !status.configured ? "bg-ink-faint" : status.reachable ? "bg-success" : "bg-danger";
  const statusText = !status
    ? "Model status unknown"
    : !status.configured
    ? "Keyword matching (no AI model configured)"
    : status.reachable
    ? `AI model: ${status.model}`
    : "AI model unreachable — using keyword matching";

  return (
    <div className="grid lg:grid-cols-[minmax(0,26rem)_1fr] gap-5 items-start">
      {/* Chat */}
      <div className="bg-surface border border-line rounded-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-line">
          <h3 className="text-sm font-semibold text-ink">Describe a chart</h3>
          <p className="text-xs text-ink-soft mt-0.5">Ask in plain language — e.g. “hours by project, last 90 days, as a bar chart”. Then refine it: “make it a pie chart”.</p>
          <p className="text-[11px] text-ink-faint mt-2 flex items-center gap-1.5">
            <span className={`inline-block w-1.5 h-1.5 rounded-full ${dot}`} /> {statusText}
          </p>
        </div>
        <div className="flex flex-col" style={{ height: "calc(100vh - 400px)", minHeight: 420 }}>
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {messages.length === 0 && (
              <div>
                <p className="text-xs text-ink-soft mb-2">Try one of these:</p>
                <div className="flex flex-col gap-2">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} onClick={() => send(ex)} className="text-left text-xs text-ink border border-line rounded-md px-3 py-2 hover:bg-paper transition-colors">
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => (
              <div key={m.id} className={`flex ${m.from === "user" ? "justify-end" : "justify-start"}`}>
                <div
                  className={`max-w-[85%] rounded-lg px-3 py-2 text-sm leading-relaxed ${
                    m.from === "user"
                      ? "bg-primary text-primary-foreground"
                      : m.tone === "error"
                      ? "bg-danger-bg text-danger border border-line"
                      : "bg-paper text-ink border border-line"
                  }`}
                >
                  {m.text}
                </div>
              </div>
            ))}
            {busy && (
              <p className="text-xs text-ink-faint">
                Thinking… {waited > 0 && `${waited}s`} {waited > 8 && "(a small model on a CPU can take up to a minute)"}
              </p>
            )}
            <div ref={endRef} />
          </div>
          {focus && (
            <div className="px-3 pt-2 flex items-center justify-between gap-2 text-[11px] text-ink-soft border-t border-line">
              <span className="truncate">Changing: <b className="text-ink">{focus.result.title}</b></span>
              <button className="text-primary hover:text-primary-hover shrink-0" onClick={() => setFocusId(null)}>New chart instead</button>
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              send(draft);
            }}
            className={`${focus ? "" : "border-t border-line"} p-3 flex items-end gap-2`}
          >
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(draft);
                }
              }}
              rows={2}
              maxLength={500}
              placeholder={focus ? "Change it… e.g. “as a pie chart”, “last month”" : "Describe the chart you want…"}
              className="flex-1 resize-none rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-faint outline-none focus:border-primary"
            />
            <button type="submit" disabled={!draft.trim() || busy} className="h-9 px-4 rounded-md bg-primary text-primary-foreground text-sm font-semibold disabled:opacity-40">
              Send
            </button>
          </form>
        </div>
      </div>

      {/* Canvas */}
      <div className="space-y-4">
        {charts.length === 0 && (
          <div className="rounded-lg border border-dashed border-line-strong bg-surface px-6 py-16 text-center">
            <p className="text-sm font-medium text-ink">Your charts will appear here</p>
            <p className="text-xs text-ink-soft mt-1">Describe a chart in the chat to get started.</p>
          </div>
        )}
        {charts.map((c) => (
          <ResultCard
            key={c.id}
            item={c}
            onRemove={() => {
              setCharts((all) => all.filter((x) => x.id !== c.id));
              if (focusId === c.id) setFocusId(null);
            }}
          />
        ))}
      </div>
    </div>
  );
}
