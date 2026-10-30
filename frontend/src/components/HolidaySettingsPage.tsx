import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, holidaysApi, type HolidaySettings } from "../lib/api";
import { Panel } from "../lib/ui";

const regionName = (code: string) => {
  try {
    return new Intl.DisplayNames(["en"], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
};

/** Superuser: pick the country whose national holidays show on every Leave Calendar, and edit the list. */
export default function HolidaySettingsPage() {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [data, setData] = useState<HolidaySettings | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState("");
  const [name, setName] = useState("");

  const load = useCallback(() => holidaysApi.settings(year).then(setData).catch((e) =>
    setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't load holiday settings." })), [year]);
  useEffect(() => { void load(); }, [load]);

  const countries = useMemo(
    () => (data?.countries ?? []).map((c) => ({ code: c, name: regionName(c) })).sort((a, b) => a.name.localeCompare(b.name)),
    [data]
  );

  async function run(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, text: ok });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <p className="max-w-3xl mx-auto text-sm text-ink-soft">{msg ? msg.text : "Loading…"}</p>;
  const fmt = (iso: string) =>
    new Date(iso + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      <p className="text-sm text-ink-soft">
        National holidays of the country you choose appear on everyone's Leave Calendar (My Calendar and Team Calendar).
      </p>
      {msg && <p className={`text-sm ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</p>}

      <Panel title="Country">
        <div className="p-5 flex flex-wrap items-center gap-3">
          <select
            aria-label="Country"
            value={data.country ?? ""}
            disabled={busy}
            onChange={(e) => void run(() => holidaysApi.setCountry(e.target.value || null), "Country updated.")}
            className="rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink min-w-64"
          >
            <option value="">None (no holidays shown)</option>
            {countries.map((c) => (
              <option key={c.code} value={c.code}>{c.name} ({c.code})</option>
            ))}
          </select>
          {countries.length === 0 && (
            <span className="text-xs text-warning">The server's holiday calendar isn't installed (pip install holidays).</span>
          )}
        </div>
      </Panel>

      {data.country && (
        <Panel
          title={`${regionName(data.country)} holidays`}
          right={
            <div className="flex items-center gap-2">
              <select value={year} onChange={(e) => setYear(Number(e.target.value))}
                className="rounded-md border border-line bg-surface px-2 py-1 text-sm">
                {[thisYear - 1, thisYear, thisYear + 1, thisYear + 2].map((y) => <option key={y} value={y}>{y}</option>)}
              </select>
              <button
                disabled={busy}
                onClick={() => void run(async () => { const r = await holidaysApi.loadYear(year); setMsg({ ok: true, text: `${r.added} holidays added for ${year}.` }); }, "")}
                className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                Load {year} holidays
              </button>
            </div>
          }
        >
          <div className="p-5 space-y-4">
            <p className="text-xs text-ink-soft">
              "Load" fills in the official national holidays for the year. Remove ones your company doesn't observe, or add your own.
            </p>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!date || !name.trim()) return;
                void run(() => holidaysApi.add(date, name.trim()), "Holiday added.").then(() => { setDate(""); setName(""); });
              }}
            >
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)}
                className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm" />
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Holiday name" maxLength={150}
                className="flex-1 min-w-48 rounded-md border border-line bg-surface px-3 py-1.5 text-sm" />
              <button disabled={busy || !date || !name.trim()}
                className="rounded-md border border-line px-3 py-1.5 text-sm font-medium text-ink hover:bg-paper disabled:opacity-50">Add</button>
            </form>
            {data.holidays.length === 0 ? (
              <p className="text-sm text-ink-soft">No holidays for {year} yet.</p>
            ) : (
              <ul className="divide-y divide-line border border-line rounded-md">
                {data.holidays.map((h) => (
                  <li key={h.id} className="flex items-center justify-between px-4 py-2 text-sm">
                    <span><span className="font-mono text-ink-soft mr-3">{fmt(h.date)}</span>{h.name}</span>
                    <button disabled={busy} onClick={() => void run(() => holidaysApi.remove(h.id), "Holiday removed.")}
                      className="text-xs text-danger hover:underline">Remove</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Panel>
      )}
    </div>
  );
}
