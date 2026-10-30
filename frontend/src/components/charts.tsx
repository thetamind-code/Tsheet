// Small dependency-free SVG/HTML chart kit for the admin Reports tab: horizontal
// bars, columns, line/area, and donut. Each chart has a hover tooltip, a legend
// whenever there is more than one series, and a table view (ChartCard's toggle).
// Colors: one brand hue for single-series charts; a fixed-order categorical set
// (validated for colour-blind separation) when identity matters.
import { useRef, useState, type ReactNode } from "react";
import { Panel } from "../lib/ui";

export const SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#4a3aa7"];
export const BRAND = "var(--color-primary)";
const GRID = "var(--color-line)";

export interface Datum {
  label: string;
  value: number;
}

const fmt = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

// ----------------------------------------------------------------- tooltip --
function useTip() {
  const ref = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ x: number; y: number; text: ReactNode } | null>(null);
  const show = (e: React.MouseEvent, text: ReactNode) => {
    const box = ref.current?.getBoundingClientRect();
    if (!box) return;
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, text });
  };
  const hide = () => setTip(null);
  const node = tip && (
    <div
      className="pointer-events-none absolute z-10 rounded-md bg-sidebar px-2.5 py-1.5 text-[11px] leading-tight text-sidebar-fg shadow-lg whitespace-nowrap"
      style={{ left: Math.min(tip.x + 12, 9999), top: Math.max(tip.y - 38, 0) }}
    >
      {tip.text}
    </div>
  );
  return { ref, show, hide, node };
}

// -------------------------------------------------------------- card chrome --
export function ChartCard({
  title,
  subtitle,
  data,
  columns,
  rows,
  empty,
  children,
}: {
  title: string;
  subtitle?: string;
  /** Table view: column headings and rows (strings) mirroring the chart's data. */
  columns: string[];
  rows: (string | number)[][];
  empty?: boolean;
  children: ReactNode;
  data?: unknown;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <Panel
      title={title}
      subtitle={subtitle}
      right={
        !empty && (
          <button
            onClick={() => setAsTable((v) => !v)}
            className="text-[11px] font-medium text-ink-soft hover:text-ink border border-line rounded-md px-2 h-6"
          >
            {asTable ? "Chart" : "Table"}
          </button>
        )
      }
    >
      <div className="p-5">
        {empty ? (
          <p className="text-sm text-ink-soft py-6 text-center">No data yet.</p>
        ) : asTable ? (
          <div className="max-h-64 overflow-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-[11px] text-ink-faint border-b border-line">
                  {columns.map((c) => (
                    <th key={c} className="pb-1.5 font-medium">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-b border-line last:border-0 text-ink">
                    {r.map((cell, j) => (
                      <td key={j} className={`py-1.5 ${j > 0 ? "font-mono tabular-nums" : ""}`}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          children
        )}
      </div>
    </Panel>
  );
}

// --------------------------------------------------------- horizontal bars --
export function HBarChart({ data, unit = "", color = BRAND }: { data: Datum[]; unit?: string; color?: string }) {
  const { ref, show, hide, node } = useTip();
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div ref={ref} className="relative space-y-2" onMouseLeave={hide}>
      {data.map((d) => (
        <div
          key={d.label}
          className="grid grid-cols-[minmax(0,9rem)_1fr_3.5rem] items-center gap-3"
          onMouseMove={(e) => show(e, `${d.label}: ${fmt(d.value)}${unit}`)}
        >
          <span className="text-xs text-ink-soft truncate" title={d.label}>
            {d.label}
          </span>
          <div className="h-2.5 rounded-r-[4px] bg-paper">
            <div className="h-full rounded-r-[4px]" style={{ width: `${(d.value / max) * 100}%`, background: color, minWidth: d.value > 0 ? 3 : 0 }} />
          </div>
          <span className="text-xs font-mono tabular-nums text-ink text-right">
            {fmt(d.value)}
            {unit}
          </span>
        </div>
      ))}
      {node}
    </div>
  );
}

// ----------------------------------------------------------------- columns --
export function ColumnChart({ data, unit = "", color = BRAND }: { data: Datum[]; unit?: string; color?: string }) {
  const { ref, show, hide, node } = useTip();
  const W = 520;
  const H = 180;
  const padL = 32;
  const padB = 22;
  const max = Math.max(1, ...data.map((d) => d.value));
  const slot = (W - padL) / Math.max(1, data.length);
  const bw = Math.min(28, slot * 0.6);
  const ticks = [0, 0.5, 1].map((t) => Math.round(max * t));
  return (
    <div ref={ref} className="relative" onMouseLeave={hide}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
        {ticks.map((t) => {
          const y = H - padB - (t / max) * (H - padB - 8);
          return (
            <g key={t}>
              <line x1={padL} x2={W} y1={y} y2={y} stroke={GRID} strokeWidth={1} />
              <text x={padL - 6} y={y + 3} textAnchor="end" fontSize={10} fill="var(--color-ink-faint)">
                {t}
              </text>
            </g>
          );
        })}
        {data.map((d, i) => {
          const h = (d.value / max) * (H - padB - 8);
          const x = padL + slot * i + (slot - bw) / 2;
          return (
            <g key={d.label} onMouseMove={(e) => show(e, `${d.label}: ${fmt(d.value)}${unit}`)}>
              <rect x={padL + slot * i} y={0} width={slot} height={H - padB} fill="transparent" />
              <path
                d={`M${x},${H - padB} V${H - padB - h + 4} Q${x},${H - padB - h} ${x + 4},${H - padB - h} H${x + bw - 4} Q${x + bw},${H - padB - h} ${x + bw},${H - padB - h + 4} V${H - padB} Z`}
                fill={color}
              />
              <text x={x + bw / 2} y={H - 6} textAnchor="middle" fontSize={10} fill="var(--color-ink-soft)">
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>
      {node}
    </div>
  );
}

// -------------------------------------------------------------------- line --
export interface LineSeries {
  name: string;
  color: string;
  values: number[];
}

export function LineChart({ labels, series, unit = "" }: { labels: string[]; series: LineSeries[]; unit?: string }) {
  const { ref, show, hide, node } = useTip();
  const [hover, setHover] = useState<number | null>(null);
  const W = 520;
  const H = 190;
  const padL = 32;
  const padB = 22;
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const x = (i: number) => padL + (labels.length <= 1 ? 0 : (i / (labels.length - 1)) * (W - padL - 24));
  const y = (v: number) => H - padB - (v / max) * (H - padB - 10);
  const ticks = [0, 0.5, 1].map((t) => Math.round(max * t));
  const step = Math.ceil(labels.length / 6);

  return (
    <div ref={ref} className="relative" onMouseLeave={() => (hide(), setHover(null))}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full h-auto"
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const px = ((e.clientX - box.left) / box.width) * W;
          const i = Math.max(0, Math.min(labels.length - 1, Math.round(((px - padL) / (W - padL - 24)) * (labels.length - 1))));
          setHover(i);
          show(
            e,
            <div>
              <div className="font-semibold mb-0.5">{labels[i]}</div>
              {series.map((s) => (
                <div key={s.name}>
                  <span className="inline-block w-2 h-2 rounded-full mr-1.5" style={{ background: s.color }} />
                  {s.name}: {fmt(s.values[i])}
                  {unit}
                </div>
              ))}
            </div>
          );
        }}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} x2={W} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
            <text x={padL - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="var(--color-ink-faint)">
              {t}
            </text>
          </g>
        ))}
        {labels.map((l, i) =>
          i % step === 0 ? (
            <text key={l + i} x={x(i)} y={H - 6} textAnchor="middle" fontSize={10} fill="var(--color-ink-soft)">
              {l}
            </text>
          ) : null
        )}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={8} y2={H - padB} stroke="var(--color-ink-faint)" strokeWidth={1} strokeDasharray="3 3" />}
        {series.map((s) => (
          <g key={s.name}>
            <polyline
              points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")}
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {hover !== null && <circle cx={x(hover)} cy={y(s.values[hover])} r={4} fill={s.color} stroke="var(--color-surface)" strokeWidth={2} />}
          </g>
        ))}
      </svg>
      {series.length > 1 && <Legend items={series.map((s) => ({ label: s.name, color: s.color }))} />}
      {node}
    </div>
  );
}

// ------------------------------------------------------------------- donut --
export function Legend({ items }: { items: { label: string; color: string; value?: string }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2">
      {items.map((it) => (
        <span key={it.label} className="flex items-center gap-1.5 text-xs text-ink-soft">
          <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ background: it.color }} />
          {it.label}
          {it.value && <span className="font-mono tabular-nums text-ink">{it.value}</span>}
        </span>
      ))}
    </div>
  );
}

export function DonutChart({ data, centerLabel = "Total" }: { data: Datum[]; centerLabel?: string }) {
  const { ref, show, hide, node } = useTip();
  const total = data.reduce((s, d) => s + d.value, 0) || 1;
  const R = 54;
  const r = 34;
  let acc = 0;
  const arcs = data.map((d, i) => {
    const a0 = (acc / total) * Math.PI * 2 - Math.PI / 2;
    acc += d.value;
    const a1 = (acc / total) * Math.PI * 2 - Math.PI / 2;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const p = (rad: number, a: number) => `${60 + rad * Math.cos(a)},${60 + rad * Math.sin(a)}`;
    const full = data.length === 1;
    const path = full
      ? `M60,${60 - R} A${R},${R} 0 1 1 59.99,${60 - R} L59.99,${60 - r} A${r},${r} 0 1 0 60,${60 - r} Z`
      : `M${p(R, a0)} A${R},${R} 0 ${large} 1 ${p(R, a1)} L${p(r, a1)} A${r},${r} 0 ${large} 0 ${p(r, a0)} Z`;
    return { path, color: SERIES[i % SERIES.length], d };
  });
  return (
    <div ref={ref} className="relative flex flex-wrap items-center gap-6" onMouseLeave={hide}>
      <svg viewBox="0 0 120 120" className="w-36 h-36 flex-shrink-0">
        {arcs.map((a) => (
          <path
            key={a.d.label}
            d={a.path}
            fill={a.color}
            stroke="var(--color-surface)"
            strokeWidth={2}
            onMouseMove={(e) => show(e, `${a.d.label}: ${fmt(a.d.value)} (${Math.round((a.d.value / total) * 100)}%)`)}
          />
        ))}
        <text x={60} y={58} textAnchor="middle" fontSize={16} fontWeight={600} fill="var(--color-ink)">
          {fmt(data.reduce((s, d) => s + d.value, 0))}
        </text>
        <text x={60} y={72} textAnchor="middle" fontSize={8} fill="var(--color-ink-soft)">
          {centerLabel}
        </text>
      </svg>
      <div className="flex-1 min-w-[8rem] space-y-1.5">
        {arcs.map((a) => (
          <div key={a.d.label} className="flex items-center gap-2 text-xs">
            <span className="inline-block w-2.5 h-2.5 rounded-full flex-shrink-0" style={{ background: a.color }} />
            <span className="text-ink-soft flex-1 truncate">{a.d.label}</span>
            <span className="font-mono tabular-nums text-ink">{fmt(a.d.value)}</span>
          </div>
        ))}
      </div>
      {node}
    </div>
  );
}
