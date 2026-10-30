// Admin "Feature Management" section for the Pricing page — lets a
// superuser view the global feature catalog, add/remove features, and
// control per-plan assignment (Standard / Premium), enabled-vs-disabled,
// and default-vs-optional, including moving a feature from one plan to
// the other. Only rendered for superusers (gated by PricingPage's
// `isAdmin` prop, which is already `true` only for superusers — see
// App.tsx).
//
// This is a real feature-gating system, separate from the plan "features"
// bullet list PlanCard/FeatureList manage above on this same page (that's
// just marketing copy shown on the pricing card). See
// backend/app/models/features.py's docstring for the full rationale.
import { useEffect, useState } from "react";
import { Panel, PlusIcon, XIcon } from "../lib/ui";
import { ApiError, featureManagementApi, licensingApi, type AppFeatureOut, type OrgFeature, type OrgFeatureSummary, type PlanOut } from "../lib/api";

// One control per plan column collapses "assign + enabled + default" into a
// single choice:
//   none     → no assignment row for this plan at all
//   default  → assigned, enabled, available by default
//   optional → assigned, enabled, but not on by default (an add-on)
//   disabled → assigned but turned off for this plan
type CellState = "none" | "default" | "optional" | "disabled";

function cellStateFor(feature: AppFeatureOut, planId: string): CellState {
  const a = feature.assignments.find((x) => x.plan_id === planId);
  if (!a) return "none";
  if (!a.enabled) return "disabled";
  return a.is_default ? "default" : "optional";
}

const CELL_LABEL: Record<CellState, string> = {
  none: "Not assigned",
  default: "Default",
  optional: "Optional",
  disabled: "Disabled",
};

export default function FeatureManagementPanel() {
  const [plans, setPlans] = useState<PlanOut[] | null>(null);
  const [features, setFeatures] = useState<AppFeatureOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  function reload() {
    Promise.all([licensingApi.listPlans(), featureManagementApi.list()])
      .then(([p, f]) => {
        setPlans(p);
        setFeatures(f);
      })
      .catch(() => setError("Couldn't load feature management."));
  }

  useEffect(reload, []);

  async function handleCellChange(feature: AppFeatureOut, planId: string, next: CellState) {
    setBusyId(feature.id);
    setError(null);
    try {
      if (next === "none") {
        await featureManagementApi.removeAssignment(feature.id, planId);
      } else {
        const enabled = next !== "disabled";
        const isDefault = next === "default";
        await featureManagementApi.setAssignment(feature.id, planId, enabled, isDefault);
      }
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update that assignment.");
    } finally {
      setBusyId(null);
    }
  }

  async function removeFeature(feature: AppFeatureOut) {
    if (!confirm(`Remove "${feature.name}" from the feature catalog? This also removes it from every plan.`)) return;
    setBusyId(feature.id);
    setError(null);
    try {
      await featureManagementApi.remove(feature.id);
      reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't remove that feature.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
    <Panel title="Feature Management" subtitle="Control which features are available on Standard and Premium.">
      <div className="p-5 space-y-4">
        {error && <p className="text-sm text-danger">{error}</p>}
        {!plans || !features ? (
          !error && <p className="text-sm text-ink-soft">Loading features…</p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-ink-faint border-b border-line">
                    <th className="pb-2 font-medium">Feature</th>
                    {plans.map((p) => (
                      <th key={p.id} className="pb-2 font-medium px-3 w-40">
                        {p.name}
                      </th>
                    ))}
                    <th className="pb-2 font-medium w-8" />
                  </tr>
                </thead>
                <tbody>
                  {features.map((f) => (
                    <tr key={f.id} className="border-b border-line last:border-0">
                      <td className="py-3 pr-3 align-top">
                        <p className="font-medium text-ink">{f.name}</p>
                        <p className="text-[11px] text-ink-faint font-mono">{f.key}</p>
                        {f.description && <p className="text-xs text-ink-soft mt-0.5">{f.description}</p>}
                      </td>
                      {plans.map((p) => {
                        const state = cellStateFor(f, p.id);
                        return (
                          <td key={p.id} className="py-3 px-3 align-top">
                            <select
                              value={state}
                              disabled={busyId === f.id}
                              onChange={(e) => handleCellChange(f, p.id, e.target.value as CellState)}
                              className="w-full border border-line rounded-md px-2 py-1.5 text-xs text-ink bg-surface disabled:opacity-50"
                            >
                              {(Object.keys(CELL_LABEL) as CellState[]).map((s) => (
                                <option key={s} value={s}>
                                  {CELL_LABEL[s]}
                                </option>
                              ))}
                            </select>
                          </td>
                        );
                      })}
                      <td className="py-3 align-top">
                        <button
                          onClick={() => removeFeature(f)}
                          disabled={busyId === f.id}
                          className="text-ink-faint hover:text-danger p-1"
                          aria-label={`Remove ${f.name}`}
                        >
                          <XIcon size={12} />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {features.length === 0 && (
                    <tr>
                      <td colSpan={plans.length + 2} className="py-4 text-xs text-ink-faint">
                        No features in the catalog yet — add one below.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <NewFeatureForm onAdded={reload} />
          </>
        )}
      </div>
    </Panel>
    <OrgFeaturesPanel />
    </div>
  );
}

function NewFeatureForm({ onAdded }: { onAdded: () => void }) {
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const keyValid = /^[a-z0-9_]+$/.test(key.trim());

  async function addFeature() {
    if (!keyValid || !name.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await featureManagementApi.create(key.trim(), name.trim(), description.trim() || undefined);
      setKey("");
      setName("");
      setDescription("");
      onAdded();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't add feature.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border-t border-line pt-4">
      <p className="text-xs font-medium text-ink-soft mb-2">Add a feature</p>
      <div className="grid sm:grid-cols-[1fr_1fr_2fr_auto] gap-2 items-start">
        <div>
          <input
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder="key (e.g. mobile_app_access)"
            className="w-full border border-line rounded-md px-2 py-1.5 text-xs text-ink bg-surface"
          />
          {key.trim() && !keyValid && <p className="text-[10px] text-danger mt-1">lowercase letters, numbers, underscores only</p>}
        </div>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Display name"
          className="border border-line rounded-md px-2 py-1.5 text-xs text-ink bg-surface"
        />
        <input
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Description (optional)"
          className="border border-line rounded-md px-2 py-1.5 text-xs text-ink bg-surface"
        />
        <button
          onClick={addFeature}
          disabled={busy || !keyValid || !name.trim()}
          className="h-7 px-3 flex-shrink-0 flex items-center justify-center gap-1 rounded-md bg-primary text-primary-foreground text-xs font-medium disabled:opacity-40"
        >
          <PlusIcon size={12} />
          Add
        </button>
      </div>
      {err && <p className="text-[11px] text-danger mt-2">{err}</p>}
    </div>
  );
}


// ---- Per-customer features: pick an organization, see each feature as that customer gets it
// (plan setting, override, result). Plan = follow the plan; On / Off = override for this organization.
type Choice = "plan" | "on" | "off";
const choiceOf = (f: OrgFeature): Choice => (f.override === null ? "plan" : f.override ? "on" : "off");

function Badge({ on }: { on: boolean }) {
  return (
    <span className={`inline-flex items-center rounded-sm px-2 py-0.5 text-xs font-medium ${on ? "bg-success-bg text-success" : "bg-paper border border-line text-ink-faint"}`}>
      {on ? "On" : "Off"}
    </span>
  );
}

function OrgFeaturesPanel() {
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
