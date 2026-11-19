import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, orgSettingsApi, organizationsApi, type FxRate, type HolidayImportPreview, type OrganizationOut, type OrgSettings } from "../lib/api";
import { Panel } from "../lib/ui";

const regionName = (code: string) => {
  try {
    return new Intl.DisplayNames(["en"], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
};

/** Superuser: settings that belong to one organization: its country (national holidays on its Leave Calendars)
 *  and its default currency. Pick the organization first. */
export default function OrgSettingsPage({ isSuperuser = false }: { isSuperuser?: boolean }) {
  const thisYear = new Date().getFullYear();
  const [orgs, setOrgs] = useState<OrganizationOut[] | null>(null);
  const [orgId, setOrgId] = useState("");
  const [year, setYear] = useState(thisYear);
  const [data, setData] = useState<OrgSettings | null>(null);
  const [country, setCountry] = useState("");
  const [currency, setCurrency] = useState("");
  const [idle, setIdle] = useState(""); // idle timeout in minutes, "" = never
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState("");
  const [name, setName] = useState("");
  // editing one holiday
  const [editId, setEditId] = useState<string | null>(null);
  const [editDate, setEditDate] = useState("");
  const [editName, setEditName] = useState("");
  // .xlsx import: the chosen file and its preview
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<HolidayImportPreview | null>(null);

  async function chooseFile(f: File | null) {
    setFile(f);
    setPreview(null);
    if (!f) return;
    setBusy(true);
    setMsg(null);
    try {
      setPreview(await orgSettingsApi.previewHolidays(orgId, f));
    } catch (e) {
      setFile(null);
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't read that file." });
    } finally {
      setBusy(false);
    }
  }

  async function downloadTemplate() {
    const blob = await orgSettingsApi.holidayTemplate(orgId, year);
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: `holidays-template-${year}.xlsx` });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  useEffect(() => {
    // the superuser sees every organization; an admin only the one they belong to
    organizationsApi.list(!isSuperuser).then((o) => { setOrgs(o); if (o[0]) setOrgId(o[0].id); })
      .catch(() => setMsg({ ok: false, text: "Couldn't load organizations." }));
  }, []);

  const load = useCallback(() => {
    if (!orgId) return Promise.resolve();
    return orgSettingsApi.get(orgId, year).then((d) => {
      setData(d);
      setCountry(d.country ?? "");
      setCurrency(d.currency ?? "");
      setIdle(d.idle_timeout_minutes ? String(d.idle_timeout_minutes) : "");
    }).catch((e) => setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Couldn't load settings." }));
  }, [orgId, year]);
  useEffect(() => { setData(null); void load(); }, [load]);

  const countries = useMemo(
    () => (data?.countries ?? []).map((c) => ({ code: c, name: regionName(c) })).sort((a, b) => a.name.localeCompare(b.name)),
    [data]
  );

  async function run(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg({ ok: true, text: ok });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  }

  const fmt = (iso: string) =>
    new Date(iso + "T00:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  const idleNum = idle.trim() === "" ? null : Number(idle);
  const idleValid = idleNum === null || (Number.isInteger(idleNum) && idleNum >= 5 && idleNum <= 1440);
  const dirty = !!data && idleValid && (country !== (data.country ?? "") || currency !== (data.currency ?? "") || idleNum !== (data.idle_timeout_minutes ?? null));
  const field = "rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink";

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      {isSuperuser && (
        <p className="text-sm text-ink-soft">
          Settings are kept per organization: its country decides which national holidays appear on its Leave Calendars,
          and its currency is the default for its projects' billing.
        </p>
      )}
      {msg && <p className={`text-sm ${msg.ok ? "text-success" : "text-danger"}`}>{msg.text}</p>}
      {orgs && orgs.length === 0 && <p className="text-sm text-ink-soft">No organization is set up for you yet.</p>}

      {orgs && orgs.length > 1 && (
        <Panel title="Organization">
          <div className="p-5">
            <select aria-label="Organization" value={orgId} onChange={(e) => { setOrgId(e.target.value); setMsg(null); }} className={`${field} min-w-64`}>
              {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          </div>
        </Panel>
      )}

      {data && (
        <>
          <Panel title={`${data.organization_name}: country and currency`}>
            <div className="p-5 space-y-4">
              <div className="grid sm:grid-cols-2 gap-4">
                <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft">
                  Country (holidays)
                  <select value={country} onChange={(e) => setCountry(e.target.value)} className={`${field} mt-1 w-full normal-case font-normal`}>
                    <option value="">None (no holidays shown)</option>
                    {countries.map((c) => <option key={c.code} value={c.code}>{c.name} ({c.code})</option>)}
                  </select>
                </label>
                <label className="block text-xs font-semibold uppercase tracking-wide text-ink-soft">
                  Currency
                  <select value={currency} onChange={(e) => setCurrency(e.target.value)} className={`${field} mt-1 w-full normal-case font-normal`}>
                    <option value="">Default (INR)</option>
                    {[...new Set([...(currency ? [currency] : []), ...data.currencies])].map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
              </div>
              <label className="block max-w-xs text-xs font-semibold uppercase tracking-wide text-ink-soft">
                Idle timeout (minutes)
                <input
                  type="number" min={5} max={1440} step={1} inputMode="numeric"
                  value={idle} onChange={(e) => setIdle(e.target.value)}
                  placeholder="Never"
                  className={`${field} mt-1 w-full normal-case font-normal`}
                />
                <span className={`mt-1 block normal-case font-normal tracking-normal ${idleValid ? "text-ink-faint" : "text-danger"}`}>
                  {idleValid
                    ? "People of this organization are signed out after this long without activity (a warning shows for the last minute). Leave empty for no timeout."
                    : "Enter a whole number from 5 to 1440, or leave empty."}
                </span>
              </label>
              <FxCard orgId={orgId} currency={currency || "INR"} />
              {countries.length === 0 && (
                <p className="text-xs text-warning">The server's holiday calendar isn't installed (pip install holidays).</p>
              )}
              <button
                disabled={busy || !dirty}
                onClick={() => void run(() => orgSettingsApi.save(orgId, country || null, currency || null, idleNum), "Settings saved.")}
                className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
              >
                Save settings
              </button>
            </div>
          </Panel>

          {data.country && (
            <Panel
              title={`${data.organization_name}: ${regionName(data.country)} holidays`}
              right={
                <div className="flex flex-wrap items-center gap-2">
                  <select aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
                    {[thisYear - 1, thisYear, thisYear + 1, thisYear + 2].map((y) => <option key={y} value={y}>{y}</option>)}
                  </select>
                  <button
                    disabled={busy}
                    onClick={() => void run(async () => { const r = await orgSettingsApi.loadYear(orgId, year); setMsg({ ok: true, text: `${r.added} holidays added for ${year}.` }); }, "")}
                    className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
                  >
                    Load {year} holidays
                  </button>
                  <label className={`cursor-pointer rounded-md border border-line bg-surface px-3 py-1.5 text-sm font-medium text-ink hover:bg-paper ${busy ? "opacity-50 pointer-events-none" : ""}`}>
                    Import .xlsx
                    <input type="file" accept=".xlsx" className="hidden" disabled={busy}
                      onChange={(e) => { void chooseFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
                  </label>
                </div>
              }
            >
              <div className="p-5 space-y-4">
                <p className="text-xs text-ink-soft">
                  <span className="font-medium text-ink">Load</span> adds the official national holidays for the year (save the country first if you just changed it).{" "}
                  <span className="font-medium text-ink">Import .xlsx</span> adds or renames holidays from a spreadsheet with the columns Date and Holiday Name.{" "}
                  <button type="button" onClick={() => void downloadTemplate()} className="font-medium text-ink underline hover:text-primary">
                    Download the {year} template
                  </button>{" "}
                  (pre-filled with this organization's {year} holidays, ready to edit and upload). You'll see a preview before anything is saved.
                </p>
                {preview && file && (
                  <div className="rounded-md border border-line p-4 space-y-3">
                    <p className="text-sm text-ink">
                      <span className="font-medium">{file.name}</span>: {preview.new} new, {preview.update} to rename
                      {preview.problems > 0 && <span className="text-danger">, {preview.problems} with problems (skipped)</span>}
                    </p>
                    {preview.problems > 0 && (
                      <ul className="text-xs text-danger space-y-0.5">
                        {preview.rows.filter((r) => r.status === "error").slice(0, 10).map((r) => (
                          <li key={r.row}>Row {r.row}: {r.error}</li>
                        ))}
                      </ul>
                    )}
                    <div className="flex gap-2">
                      <button
                        disabled={busy || preview.new + preview.update === 0}
                        onClick={() => void run(async () => {
                          const r = await orgSettingsApi.importHolidays(orgId, file);
                          setMsg({ ok: true, text: `${r.added} added, ${r.updated} renamed${r.skipped ? `, ${r.skipped} skipped` : ""}.` });
                          setFile(null); setPreview(null);
                        }, "")}
                        className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
                      >
                        Import {preview.new + preview.update} holidays
                      </button>
                      <button onClick={() => { setFile(null); setPreview(null); }} className="text-sm text-ink-soft">Cancel</button>
                    </div>
                  </div>
                )}
                <form
                  className="flex flex-wrap gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!date || !name.trim()) return;
                    void run(() => orgSettingsApi.addHoliday(orgId, date, name.trim()), "Holiday added.").then(() => { setDate(""); setName(""); });
                  }}
                >
                  <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-1.5 text-sm" />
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
                      <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                        {editId === h.id ? (
                          <>
                            <span className="flex flex-wrap gap-2">
                              <input type="date" value={editDate} onChange={(e) => setEditDate(e.target.value)}
                                className="rounded-md border border-line bg-surface px-2 py-1 text-sm" />
                              <input value={editName} onChange={(e) => setEditName(e.target.value)} maxLength={150}
                                className="min-w-48 rounded-md border border-line bg-surface px-2 py-1 text-sm" />
                            </span>
                            <span className="flex gap-3 text-xs">
                              <button disabled={busy || !editDate || !editName.trim()}
                                onClick={() => void run(() => orgSettingsApi.editHoliday(orgId, h.id, { date: editDate, name: editName.trim() }), "Holiday updated.").then(() => setEditId(null))}
                                className="font-medium text-primary hover:underline disabled:opacity-50">Save</button>
                              <button onClick={() => setEditId(null)} className="text-ink-soft hover:underline">Cancel</button>
                            </span>
                          </>
                        ) : (
                          <>
                            <span><span className="font-mono text-ink-soft mr-3">{fmt(h.date)}</span>{h.name}</span>
                            <span className="flex gap-3 text-xs">
                              <button disabled={busy} onClick={() => { setEditId(h.id); setEditDate(h.date); setEditName(h.name); }}
                                className="text-primary hover:underline">Edit</button>
                              <button disabled={busy} onClick={() => void run(() => orgSettingsApi.removeHoliday(orgId, h.id), "Holiday removed.")}
                                className="text-danger hover:underline">Remove</button>
                            </span>
                          </>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}


const REFRESH_MS = 10 * 60 * 1000;

/** Live USD exchange rate for the selected currency. The provider publishes once a day; the server caches it for an hour. */
function FxCard({ orgId, currency }: { orgId: string; currency: string }) {
  const [fx, setFx] = useState<FxRate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const fetchRate = useCallback(async () => {
    if (!orgId || !currency) return;
    setLoading(true);
    try {
      setFx(await orgSettingsApi.fxRate(orgId, currency));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load the exchange rate.");
    } finally {
      setLoading(false);
    }
  }, [orgId, currency]);

  useEffect(() => {
    setFx(null);
    void fetchRate();
    const t = window.setInterval(() => void fetchRate(), REFRESH_MS);
    return () => window.clearInterval(t);
  }, [fetchRate]);

  const num = (n: number, max: number) => new Intl.NumberFormat(undefined, { maximumFractionDigits: max, minimumFractionDigits: 2 }).format(n);
  const small = (n: number) => new Intl.NumberFormat(undefined, { maximumSignificantDigits: 4 }).format(n);
  const asOf = fx?.as_of ? new Date(fx.as_of) : null;
  const isUsd = currency === "USD";

  return (
    <div className="rounded-md border border-line bg-paper px-4 py-3" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-soft">
          Live rate <span className="font-normal normal-case">· {currency} against the US dollar</span>
        </p>
        <button type="button" onClick={() => void fetchRate()} disabled={loading} className="text-xs text-primary hover:underline disabled:opacity-50">
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {error && !fx && <p className="mt-2 text-sm text-danger">{error}</p>}
      {!fx && !error && <p className="mt-2 text-sm text-ink-soft">Loading rate…</p>}
      {fx && (
        <>
          {isUsd ? (
            <p className="mt-2 text-sm text-ink-soft">USD is the reference currency, so there is nothing to convert.</p>
          ) : (
            <div className="mt-2 flex flex-wrap items-baseline gap-x-6 gap-y-1">
              <p className="text-lg font-semibold text-ink tabular-nums">1 USD = {num(fx.per_usd, 4)} {fx.currency}</p>
              <p className="text-sm text-ink-soft tabular-nums">1 {fx.currency} = {small(fx.usd_per_unit)} USD</p>
            </div>
          )}
          <p className="mt-1.5 text-[11px] text-ink-faint">
            {asOf ? `Rate of ${asOf.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })}. ` : ""}
            Published once a day, checked again every 10 minutes.{" "}
            <a href={fx.source_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-ink-soft">Rates By {fx.source}</a>
          </p>
          {fx.stale && <p className="mt-1 text-[11px] text-warning">The rate provider couldn't be reached just now, so this is the last known rate.</p>}
        </>
      )}
    </div>
  );
}
