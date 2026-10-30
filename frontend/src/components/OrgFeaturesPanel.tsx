// Feature Management, per customer: pick an organization and see every feature as that customer
// gets it - what the plan says, whether the superuser overrode it for this organization, and the
// result. Override = force On or Off; "Plan" removes the override and follows the plan again.
// Up to 25 users an organization shares an installation (this screen decides what it sees);
// larger customers get their own deployment, where the same screen applies to their organization.
import { useEffect, useState } from "react";
import { Panel } from "../lib/ui";
import { ApiError, featureManagementApi, type OrgFeature, type OrgFeatureSummary } from "../lib/api";

type Choice = "plan" | "on" | "off";
const choiceOf = (f: OrgFeature): Choice => (f.override === null ? "plan" : f.override ? "on" : "off");

function Badge({ on }: { on: boolean }) {
  return (
    <span className={`inline-flex items-center rounded-sm px-2 py-0.5 text-xs font-medium ${on ? "bg-success-bg text-success" : "bg-paper border border-line text-ink-faint"}`}>
      {on ? "On" : "Off"}
    </span>
  );
}

export default function OrgFeaturesPanel() {
  const [orgs, setOrgs] = useState<OrgFeatureSummary[] | null>(null);
  const [orgId, setOrgId] = useState("");
  const [features, setFeatures] = useState<OrgFeature[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  function loadOrgs() {
    featureManagementApi
      .listOrganizations()
      .then((o) => {
        setOrgs(o);
        setOrgId((cur) => cur || o[0]?.id || "");
      })
      .catch(() => setError("Couldn't load organizations."));
  }
  useEffect(loadOrgs, []);

  useEffect(() => {
    setFeatures(null);
    if (!orgId) return;
    let cancelled = false;
    featureManagementApi
      .organizationFeatures(orgId)
      .then((f) => !cancelled && setFeatures(f))
      .catch(() => !cancelled && setError("Couldn't load that organization's features."));
    return () => {
      cancelled = true;
    };
  }, [orgId]);

  async function choose(f: OrgFeature, next: Choice) {
    if (next === choiceOf(f)) return;
    setBusy(f.feature_id);
    setError(null);
    try {
      setFeatures(await featureManagementApi.setOrganizationFeature(orgId, f.feature_id, next === "plan" ? null : next === "on"));
      loadOrgs(); // refresh the override counts
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save that change.");
    } finally {
      setBusy(null);
    }
  }

  const org = orgs?.find((o) => o.id === orgId);
  const seg = (active: boolean) =>
    `h-7 px-2.5 text-xs font-medium border border-line first:rounded-l-md last:rounded-r-md -ml-px first:ml-0 disabled:opacity-50 ${
      active ? "bg-primary text-primary-foreground border-primary relative z-10" : "bg-surface text-ink-soft hover:bg-paper"
    }`;

  return (
    <Panel
      title="Per-customer features"
      subtitle="Switch a feature on or off for one organization. With no override, the organization follows its plan."
    >
      <div className="p-5 space-y-4">
        {error && <p className="text-sm text-danger">{error}</p>}
        {!orgs ? (
          !error && <p className="text-sm text-ink-soft">Loading…</p>
        ) : orgs.length === 0 ? (
          <p className="text-sm text-ink-soft">No organizations yet - add one under Organizations first.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-72 max-w-full">
                <label className="text-[11px] font-medium text-ink-soft">Organization</label>
                <select value={orgId} onChange={(e) => setOrgId(e.target.value)} className="mt-1 w-full h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface">
                  {orgs.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} ({o.user_count} user{o.user_count === 1 ? "" : "s"})
                    </option>
                  ))}
                </select>
              </div>
              {org && (
                <p className="text-xs text-ink-soft pb-2">
                  {org.override_count > 0 ? `${org.override_count} override${org.override_count === 1 ? "" : "s"}` : "No overrides"} ·{" "}
                  {org.suggested_deployment === "shared"
                    ? "Fits a shared installation (up to 25 users)."
                    : "Over 25 users - a dedicated deployment is suggested."}
                </p>
              )}
            </div>

            {!features ? (
              !error && <p className="text-sm text-ink-soft">Loading…</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-ink-faint border-b border-line">
                      <th className="pb-2 font-medium">Feature</th>
                      <th className="pb-2 font-medium px-3 w-24">Plan says</th>
                      <th className="pb-2 font-medium px-3 w-52">This customer</th>
                      <th className="pb-2 font-medium px-3 w-24">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {features.map((f) => {
                      const choice = choiceOf(f);
                      return (
                        <tr key={f.feature_id} className="border-b border-line last:border-0">
                          <td className="py-3 pr-3 align-top">
                            <p className="font-medium text-ink">
                              {f.name}
                              {f.override !== null && <span className="ml-2 text-[10px] font-semibold uppercase tracking-wide text-brass">Overridden</span>}
                            </p>
                            <p className="text-[11px] text-ink-faint font-mono">{f.key}</p>
                          </td>
                          <td className="py-3 px-3 align-top">
                            <Badge on={f.plan_enabled} />
                          </td>
                          <td className="py-3 px-3 align-top">
                            <div className="inline-flex" role="group" aria-label={`${f.name} for this customer`}>
                              {(["plan", "on", "off"] as Choice[]).map((c) => (
                                <button key={c} disabled={busy === f.feature_id} onClick={() => choose(f, c)} aria-pressed={choice === c} className={seg(choice === c)}>
                                  {c === "plan" ? "Plan" : c === "on" ? "On" : "Off"}
                                </button>
                              ))}
                            </div>
                          </td>
                          <td className="py-3 px-3 align-top">
                            <Badge on={f.effective} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </Panel>
  );
}
