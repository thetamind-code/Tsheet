import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, orgSettingsApi, organizationsApi, type OrganizationOut, type OrgSettings } from "../lib/api";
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
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState("");
  const [name, setName] = useState("");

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
  const dirty = !!data && (country !== (data.country ?? "") || currency !== (data.currency ?? ""));
  const field = "rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink";

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      <p className="text-sm text-ink-soft">
        Settings are kept per organization: its country decides which national holidays appear on its Leave Calendars,
        and its currency is the default for its projects' billing.
      </p>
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
              {countries.length === 0 && (
                <p className="text-xs text-warning">The server's holiday calendar isn't installed (pip install holidays).</p>
              )}
              <button
                disabled={busy || !dirty}
                onClick={() => void run(() => orgSettingsApi.save(orgId, country || null, currency || null), "Settings saved.")}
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
                <div className="flex items-center gap-2">
                  <select value={year} onChange={(e) => setYear(Number(e.target.value))} className="rounded-md border border-line bg-surface px-2 py-1 text-sm">
                    {[thisYear - 1, thisYear, thisYear + 1, thisYear + 2].map((y) => <option key={y} value={y}>{y}</option>)}
                  </select>
                  <button
                    disabled={busy}
                    onClick={() => void run(async () => { const r = await orgSettingsApi.loadYear(orgId, year); setMsg({ ok: true, text: `${r.added} holidays added for ${year}.` }); }, "")}
                    className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
                  >
                    Load {year} holidays
                  </button>
                </div>
              }
            >
              <div className="p-5 space-y-4">
                <p className="text-xs text-ink-soft">
                  "Load" fills in the official national holidays for the year (save the country first if you just changed it).
                  Remove ones this organization doesn't observe, or add its own.
                </p>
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
                      <li key={h.id} className="flex items-center justify-between px-4 py-2 text-sm">
                        <span><span className="font-mono text-ink-soft mr-3">{fmt(h.date)}</span>{h.name}</span>
                        <button disabled={busy} onClick={() => void run(() => orgSettingsApi.removeHoliday(orgId, h.id), "Holiday removed.")}
                          className="text-xs text-danger hover:underline">Remove</button>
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
