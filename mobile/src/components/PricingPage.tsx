// Licensing / pricing page.
//
// Reusability note: this component only depends on `licensingApi` (in
// lib/api.ts) and generic primitives from lib/ui.tsx / lib/format.ts — it
// knows nothing about timesheets, projects, or any other Tsheet concept.
// To reuse it in another app, copy this file plus BillingSummaryPage.tsx,
// the "Licensing API" section of lib/api.ts, and the matching backend
// module (see its own docstrings) and drop it in as a route.
//
// Prices are read-only here on purpose — see PriceUpdate's docstring on
// the backend; changing what a plan costs is scripts/set_pricing.py's job,
// not this page's. The in-app "Manage features" editor (add/remove a
// plan's feature bullets) has been removed from the UI — PlanCard still
// takes an `editMode` prop (always passed `false` now) rather than ripping
// that code out, so it's a one-line flip to bring back if that ever
// changes. On-prem/custom deployments aren't self-serve, so those get a
// plain "contact sales" note instead of a price.
import { useEffect, useState } from "react";
import { CheckIcon, FilterTabs, Panel, PlusIcon, XIcon } from "../lib/ui";
import {
  ApiError,
  featureManagementApi,
  licensingApi,
  organizationsApi,
  type AppFeatureOut,
  type BillingType,
  type OrganizationOut,
  type PaymentRecordOut,
  type PaymentVerifiedOut,
  type PlanOut,
} from "../lib/api";
import { formatCurrency } from "../lib/format";
import { formatDateTime } from "../lib/dates";
import BillingSummaryPage from "./BillingSummaryPage";

type Audience = "Individual" | "Enterprise";
type Cycle = "Monthly" | "Yearly";

function billingType(audience: Audience, cycle: Cycle): BillingType {
  const a = audience === "Individual" ? "individual" : "enterprise";
  const c = cycle === "Monthly" ? "monthly" : "yearly";
  return `${a}_${c}` as BillingType;
}

const YEARLY_DISCOUNT_HINT = "25% off vs. monthly";

interface PricingPageProps {
  /** Unused — kept so the host app's call sites don't need to change. */
  isAdmin: boolean;
  /** The superuser buys on behalf of an organization (and sees every organization's purchases); an organization's
   * admin buys for their own and sees only theirs. */
  isSuperuser?: boolean;
}

export default function PricingPage({ isAdmin: _isAdmin, isSuperuser = false }: PricingPageProps) {
  const [plans, setPlans] = useState<PlanOut[] | null>(null);
  // The plan-based feature catalog (managed on the Feature Management
  // page). Each plan card lists whatever is enabled for it here. `null`
  // until loaded or if loading fails — cards then fall back to the plan's
  // static bullet list.
  const [catalog, setCatalog] = useState<AppFeatureOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [audience, setAudience] = useState<Audience>("Individual");
  const [cycle, setCycle] = useState<Cycle>("Monthly");
  const [checkoutPlan, setCheckoutPlan] = useState<{ plan: PlanOut; billingType: BillingType } | null>(null);
  // Set either right after /checkout/verify confirms a payment (the
  // redirect back here from BillingSummaryPage is what unmounts that page
  // and lets this banner render), or from the fetch below on mount — so
  // it's a persisted record a superuser always sees on this page, not
  // something that only exists for the one browser tab that made the
  // payment and vanishes on the next refresh. Dismissing it only hides it
  // for this visit; it comes back next time the page loads.
  const [lastPayment, setLastPayment] = useState<PaymentVerifiedOut | null>(null);
  const [orgs, setOrgs] = useState<OrganizationOut[]>([]);
  const [buyForOrg, setBuyForOrg] = useState("");
  const [payments, setPayments] = useState<PaymentRecordOut[] | null>(null);
  const [historyOrg, setHistoryOrg] = useState("");

  function reload() {
    licensingApi
      .listPlans()
      .then(setPlans)
      .catch(() => setError("Couldn't load pricing."));
  }

  useEffect(reload, []);
  useEffect(() => {
    featureManagementApi
      .list()
      .then(setCatalog)
      .catch(() => setCatalog(null));
  }, []);
  useEffect(() => {
    if (isSuperuser)
      organizationsApi
        .list()
        .then((all) => setOrgs(all.filter((o) => o.is_active)))
        .catch(() => setOrgs([]));
  }, [isSuperuser]);
  function loadPayments() {
    licensingApi
      .listPayments(historyOrg || undefined)
      .then(setPayments)
      .catch(() => setPayments([]));
  }
  useEffect(loadPayments, [historyOrg, lastPayment]);
  useEffect(() => {
    licensingApi
      .getLatestPayment()
      .then((p) => {
        if (p) setLastPayment(p);
      })
      .catch(() => {
        // Non-fatal — the banner just doesn't appear until a new payment.
      });
  }, []);

  const bt = billingType(audience, cycle);

  if (checkoutPlan) {
    return (
      <BillingSummaryPage
        plan={checkoutPlan.plan}
        billingType={checkoutPlan.billingType}
        organizationId={isSuperuser ? buyForOrg : undefined}
        onBack={() => setCheckoutPlan(null)}
        onPaymentSuccess={(result) => {
          setCheckoutPlan(null);
          setLastPayment(result);
          reload();
        }}
      />
    );
  }

  return (
    <div className="space-y-5 max-w-5xl">
      {lastPayment && <PaymentSuccessBanner result={lastPayment} onDismiss={() => setLastPayment(null)} />}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <FilterTabs options={["Individual", "Enterprise"]} value={audience} onChange={(v) => setAudience(v as Audience)} />
          <FilterTabs options={["Monthly", "Yearly"]} value={cycle} onChange={(v) => setCycle(v as Cycle)} />
          {cycle === "Yearly" && <span className="text-xs text-success font-medium">{YEARLY_DISCOUNT_HINT}</span>}
        </div>
        {isSuperuser && (
          <div className="flex items-center gap-2">
            <label className="text-xs font-medium text-ink-soft">Buying for</label>
            <select
              value={buyForOrg}
              onChange={(e) => setBuyForOrg(e.target.value)}
              className="h-9 px-2.5 rounded-md border border-line text-sm text-ink bg-surface"
            >
              <option value="">Select organization…</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      {!plans && !error && <p className="text-sm text-ink-soft">Loading plans…</p>}

      {plans && (
        <div className="grid sm:grid-cols-2 gap-5">
          {plans.map((plan) => (
            <PlanCard
              key={plan.id}
              plan={plan}
              catalog={catalog}
              billingType={bt}
              audience={audience}
              editMode={false}
              onChanged={reload}
              onSelectPlan={() => {
                if (isSuperuser && !buyForOrg) {
                  setError("Choose the organization you're buying for first.");
                  return;
                }
                setError(null);
                setCheckoutPlan({ plan, billingType: bt });
              }}
            />
          ))}
        </div>
      )}

      <PaymentHistory payments={payments} isSuperuser={isSuperuser} orgs={orgs} orgFilter={historyOrg} onOrgFilter={setHistoryOrg} />

      <p className="text-xs font-medium text-brass bg-brass-soft border border-brass/30 rounded-md px-3 py-2 inline-block">
        Contact <a href="mailto:sales@thetamindlabs.com" className="underline">sales@thetamindlabs.com</a> for On-Prem deployment pricing.
      </p>
    </div>
  );
}

/** Every license purchase: the superuser sees all organizations (with a filter and a total per organization),
 * an organization's admin sees their own. */
function PaymentHistory({
  payments,
  isSuperuser,
  orgs,
  orgFilter,
  onOrgFilter,
}: {
  payments: PaymentRecordOut[] | null;
  isSuperuser: boolean;
  orgs: OrganizationOut[];
  orgFilter: string;
  onOrgFilter: (id: string) => void;
}) {
  const totals = new Map<string, { name: string; currency: string; amount: number; count: number }>();
  for (const p of payments ?? []) {
    const key = `${p.organization_name ?? "No organization"}|${p.currency}`;
    const t = totals.get(key) ?? { name: p.organization_name ?? "No organization", currency: p.currency, amount: 0, count: 0 };
    t.amount += p.amount;
    t.count += 1;
    totals.set(key, t);
  }
  const heads = ["Paid on", ...(isSuperuser ? ["Organization"] : []), "License", "Seats", "Amount", "Order ID", "Payment ID", "Bought by"];
  return (
    <Panel
      title="Purchase history"
      subtitle={isSuperuser ? "Every license payment, by organization." : "License payments made for your organization."}
      right={
        isSuperuser ? (
          <select
            value={orgFilter}
            onChange={(e) => onOrgFilter(e.target.value)}
            className="h-8 px-2 rounded-md border border-line text-xs text-ink bg-surface"
            aria-label="Filter by organization"
          >
            <option value="">All organizations</option>
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        ) : undefined
      }
    >
      {!payments ? (
        <p className="px-5 py-6 text-sm text-ink-soft">Loading…</p>
      ) : payments.length === 0 ? (
        <p className="px-5 py-8 text-center text-sm text-ink-soft">No license has been purchased yet.</p>
      ) : (
        <>
          {isSuperuser && totals.size > 0 && (
            <div className="px-5 pt-4 flex flex-wrap gap-2">
              {Array.from(totals.values()).map((t) => (
                <span key={`${t.name}|${t.currency}`} className="text-[11px] text-ink bg-paper border border-line rounded-full px-2.5 py-1">
                  <span className="font-semibold">{t.name}</span> · {formatCurrency(t.amount, t.currency)} · {t.count} payment{t.count === 1 ? "" : "s"}
                </span>
              ))}
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full mt-2">
              <thead>
                <tr className="border-b border-line bg-paper">
                  {heads.map((h) => (
                    <th key={h} className="text-left text-[11px] font-semibold text-ink-soft px-5 py-3 uppercase tracking-wide whitespace-nowrap">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {payments.map((p) => (
                  <tr key={p.razorpay_payment_id}>
                    <td className="px-5 py-3 text-xs text-ink whitespace-nowrap">{formatDateTime(p.paid_at)}</td>
                    {isSuperuser && <td className="px-5 py-3 text-sm font-medium text-ink">{p.organization_name ?? <span className="text-ink-faint">—</span>}</td>}
                    <td className="px-5 py-3 text-xs text-ink">
                      {p.plan_name}
                      <span className="block text-ink-soft">{BILLING_TYPE_LABEL[p.billing_type]}</span>
                    </td>
                    <td className="px-5 py-3 text-xs text-ink">{p.seats}</td>
                    <td className="px-5 py-3 text-sm font-semibold text-ink whitespace-nowrap">{formatCurrency(p.amount, p.currency)}</td>
                    <td className="px-5 py-3 text-[11px] font-mono text-ink-soft">{p.razorpay_order_id}</td>
                    <td className="px-5 py-3 text-[11px] font-mono text-ink-soft">{p.razorpay_payment_id}</td>
                    <td className="px-5 py-3 text-xs text-ink-soft">{p.buyer_name ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
  );
}

function PlanCard({
  plan,
  catalog,
  billingType: bt,
  audience,
  editMode,
  onChanged,
  onSelectPlan,
}: {
  plan: PlanOut;
  catalog: AppFeatureOut[] | null;
  billingType: BillingType;
  audience: Audience;
  editMode: boolean;
  onChanged: () => void;
  onSelectPlan: () => void;
}) {
  const price = plan.prices.find((p) => p.billing_type === bt) ?? null;
  const isPremium = plan.key === "premium";

  return (
    <Panel
      className={isPremium ? "border-brass/60 ring-1 ring-brass/20" : ""}
      title={plan.name}
      right={isPremium ? <span className="text-[10px] font-semibold bg-brass-soft text-brass px-2 py-0.5 rounded-sm">POPULAR</span> : undefined}
    >
      <div className="p-5 space-y-5">
        <PriceBlock plan={plan} price={price} audience={audience} onSelectPlan={onSelectPlan} />
        <PlanFeatureList plan={plan} catalog={catalog} editMode={editMode} onChanged={onChanged} />
      </div>
    </Panel>
  );
}

function PriceBlock({
  plan,
  price,
  audience,
  onSelectPlan,
}: {
  plan: PlanOut;
  price: PlanOut["prices"][number] | null;
  audience: Audience;
  onSelectPlan: () => void;
}) {
  const isMonthly = price?.billing_type.endsWith("monthly") ?? true;
  const suffix = audience === "Individual" ? (isMonthly ? "/month" : "/year") : isMonthly ? "/user/month" : "/user/year";

  return (
    <div>
      <div className="flex items-baseline gap-1.5">
        <span className="text-3xl font-bold text-ink">{price ? formatCurrency(price.price, price.currency) : "—"}</span>
        <span className="text-xs text-ink-soft">{suffix}</span>
      </div>
      {audience === "Enterprise" && (
        <p className="text-[11px] text-ink-soft mt-1">minimum {price?.min_users ?? 25} users</p>
      )}

      <button
        onClick={onSelectPlan}
        disabled={!price}
        className="mt-4 inline-flex w-full items-center justify-center h-10 rounded-md text-sm font-semibold transition-colors bg-primary text-primary-foreground hover:bg-primary-hover disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {plan.key === "premium" ? "Upgrade to Premium" : "Get Started"}
      </button>
    </div>
  );
}

/** What a plan card lists: the features currently enabled for this plan in
 * the Feature Management catalog (default ones plain, optional ones tagged).
 * Falls back to the plan's static bullet list (FeatureList) when the catalog
 * couldn't be loaded or has nothing at all. */
function PlanFeatureList({
  plan,
  catalog,
  editMode,
  onChanged,
}: {
  plan: PlanOut;
  catalog: AppFeatureOut[] | null;
  editMode: boolean;
  onChanged: () => void;
}) {
  if (!catalog || catalog.length === 0) return <FeatureList plan={plan} editMode={editMode} onChanged={onChanged} />;

  const rows = catalog
    .map((f) => ({ f, a: f.assignments.find((x) => x.plan_id === plan.id) }))
    .filter((r) => r.a && r.a.enabled);

  return (
    <div className="border-t border-line pt-4">
      <ul className="space-y-2">
        {rows.map(({ f, a }) => (
          <li key={f.id} className="flex items-center gap-2 text-sm text-ink">
            <span className="w-1.5 h-1.5 rounded-full bg-brass flex-shrink-0" />
            {f.name}
            {a && !a.is_default && (
              <span className="text-[10px] font-medium text-ink-soft border border-line rounded-sm px-1.5 py-0.5">Optional</span>
            )}
          </li>
        ))}
        {rows.length === 0 && <li className="text-xs text-ink-faint">No features enabled for this plan.</li>}
      </ul>
    </div>
  );
}

function FeatureList({
  plan,
  editMode,
  onChanged,
}: {
  plan: PlanOut;
  editMode: boolean;
  onChanged: () => void;
}) {
  const [newText, setNewText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function addFeature() {
    if (!newText.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await licensingApi.addFeature(plan.id, newText.trim(), plan.features.length);
      setNewText("");
      onChanged();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't add feature.");
    } finally {
      setBusy(false);
    }
  }

  async function removeFeature(featureId: string) {
    setBusy(true);
    setErr(null);
    try {
      await licensingApi.deleteFeature(plan.id, featureId);
      onChanged();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Couldn't remove feature.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border-t border-line pt-4">
      <ul className="space-y-2">
        {plan.features.map((f) => (
          <li key={f.id} className="flex items-center justify-between gap-2 text-sm text-ink">
            <span className="flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-brass flex-shrink-0" />
              {f.text}
            </span>
            {editMode && (
              <button
                onClick={() => removeFeature(f.id)}
                disabled={busy}
                className="text-ink-faint hover:text-danger p-0.5"
                aria-label={`Remove ${f.text}`}
              >
                <XIcon size={12} />
              </button>
            )}
          </li>
        ))}
        {plan.features.length === 0 && <li className="text-xs text-ink-faint">No features listed yet.</li>}
      </ul>

      {editMode && (
        <div className="mt-3 flex items-center gap-2">
          <input
            value={newText}
            onChange={(e) => setNewText(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addFeature()}
            placeholder="Add a feature…"
            className="flex-1 border border-line rounded-md px-2 py-1.5 text-xs text-ink bg-surface"
          />
          <button
            onClick={addFeature}
            disabled={busy || !newText.trim()}
            className="w-7 h-7 flex-shrink-0 flex items-center justify-center rounded-md bg-primary text-primary-foreground disabled:opacity-40"
          >
            <PlusIcon size={12} />
          </button>
        </div>
      )}
      {err && <p className="text-[11px] text-danger mt-2">{err}</p>}
    </div>
  );
}

const BILLING_TYPE_LABEL: Record<BillingType, string> = {
  individual_monthly: "Individual — Monthly",
  individual_yearly: "Individual — Yearly",
  enterprise_monthly: "Enterprise — Monthly",
  enterprise_yearly: "Enterprise — Yearly",
};

/** Shown right after a Razorpay payment is verified — status, the
 * reference IDs (what you'd quote to Razorpay support or finance), and
 * what was actually bought. Dismissible since it has to sit at the top of
 * the plan grid rather than take over the page. */
function PaymentSuccessBanner({ result, onDismiss }: { result: PaymentVerifiedOut; onDismiss: () => void }) {
  const isEnterprise = result.billing_type.startsWith("enterprise");
  return (
    <div className="rounded-lg border border-success/30 bg-success-bg text-ink">
      <div className="flex items-start gap-3 px-4 py-3">
        <div className="w-7 h-7 rounded-full bg-success flex items-center justify-center text-white flex-shrink-0 mt-0.5">
          <CheckIcon size={14} />
        </div>
        <div className="flex-1 min-w-0 space-y-2">
          <div>
            <p className="text-sm font-semibold text-success">Payment successful</p>
            <p className="text-xs text-ink-soft">
              {result.plan_name} · {BILLING_TYPE_LABEL[result.billing_type]}
              {isEnterprise ? ` · ${result.seats} users` : ""} · {formatCurrency(result.amount, result.currency)}
              {result.organization_name ? ` · ${result.organization_name}` : ""}
            </p>
          </div>
          <dl className="grid grid-cols-1 sm:grid-cols-3 gap-x-4 gap-y-1 text-[11px]">
            <div>
              <dt className="text-ink-faint">Order ID</dt>
              <dd className="font-mono text-ink-soft break-all">{result.razorpay_order_id}</dd>
            </div>
            <div>
              <dt className="text-ink-faint">Payment ID</dt>
              <dd className="font-mono text-ink-soft break-all">{result.razorpay_payment_id}</dd>
            </div>
            <div>
              <dt className="text-ink-faint">Paid at</dt>
              <dd className="text-ink-soft">{formatDateTime(result.paid_at)}</dd>
            </div>
          </dl>
        </div>
        <button
          onClick={onDismiss}
          aria-label="Dismiss"
          className="text-ink-faint hover:text-ink p-0.5 flex-shrink-0"
        >
          <XIcon size={14} />
        </button>
      </div>
    </div>
  );
}
