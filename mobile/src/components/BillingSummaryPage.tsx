// Billing summary + Razorpay checkout.
//
// Reached from PricingPage after "Get Started" / "Upgrade to Premium" is
// clicked. Shows what's about to be paid for, then a "Pay" button that
// opens Razorpay's Checkout widget. The amount is never taken from this
// page's own state — /licensing/checkout re-looks-up the price server-side
// (seats included) and hands back a signed Razorpay Order, and
// /licensing/checkout/verify re-checks the payment's signature server-side
// before treating it as real. See app/services/razorpay_client.py and
// licensing_service.create_checkout_order for why both of those matter.
//
// Individual vs. Enterprise and Monthly vs. Yearly are both still editable
// here (not just back on PricingPage) — Enterprise additionally asks for a
// user count, since those billing types are priced per user. Everything
// recalculates live so there's never a "wait, what am I actually paying?"
// moment before the Pay button.
//
// There's no "Payment received" screen here on purpose: once
// /checkout/verify confirms the payment, this page hands the result
// straight to `onPaymentSuccess` and PricingPage takes it from there — it
// unmounts this page (back to the plan grid) and shows the success status
// + reference IDs itself, so there's one redirect, not a screen the person
// has to notice and click through.
import { useEffect, useState } from "react";
import { FilterTabs, Panel } from "../lib/ui";
import { ApiError, licensingApi, type BillingType, type PaymentVerifiedOut, type PlanOut } from "../lib/api";
import { formatCurrency } from "../lib/format";

const RAZORPAY_SCRIPT_URL = "https://checkout.razorpay.com/v1/checkout.js";

function loadRazorpayScript(): Promise<void> {
  if ((window as any).Razorpay) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${RAZORPAY_SCRIPT_URL}"]`);
    if (existing) {
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () => reject(new Error("Couldn't load Razorpay's checkout script.")));
      return;
    }
    const script = document.createElement("script");
    script.src = RAZORPAY_SCRIPT_URL;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Couldn't load Razorpay's checkout script."));
    document.body.appendChild(script);
  });
}

type Audience = "Individual" | "Enterprise";
type Cycle = "Monthly" | "Yearly";

function billingType(audience: Audience, cycle: Cycle): BillingType {
  const a = audience === "Individual" ? "individual" : "enterprise";
  const c = cycle === "Monthly" ? "monthly" : "yearly";
  return `${a}_${c}` as BillingType;
}

function splitBillingType(bt: BillingType): { audience: Audience; cycle: Cycle } {
  return {
    audience: bt.startsWith("enterprise") ? "Enterprise" : "Individual",
    cycle: bt.endsWith("yearly") ? "Yearly" : "Monthly",
  };
}

const DEFAULT_MIN_USERS = 25;

interface BillingSummaryPageProps {
  plan: PlanOut;
  /** Whichever Audience/Cycle combo was selected on PricingPage before
   * "Get Started" was clicked — just the starting point, both stay
   * editable on this page. */
  billingType: BillingType;
  /** The organization being bought for (the superuser picks it; an admin's own is filled in server-side). */
  organizationId?: string;
  onBack: () => void;
  /** Fired once /checkout/verify confirms the payment — PricingPage uses
   * this to navigate back to the plan grid and show the success banner
   * with the reference IDs. */
  onPaymentSuccess: (result: PaymentVerifiedOut) => void;
}

type PayState = "idle" | "opening" | "paying" | "verifying" | "error";

export default function BillingSummaryPage({
  plan,
  billingType: initialBillingType,
  organizationId,
  onBack,
  onPaymentSuccess,
}: BillingSummaryPageProps) {
  const initial = splitBillingType(initialBillingType);
  const [audience, setAudience] = useState<Audience>(initial.audience);
  const [cycle, setCycle] = useState<Cycle>(initial.cycle);
  const bt = billingType(audience, cycle);
  const price = plan.prices.find((p) => p.billing_type === bt) ?? null;
  const isEnterprise = audience === "Enterprise";
  const minUsers = price?.min_users ?? DEFAULT_MIN_USERS;

  const [seatsInput, setSeatsInput] = useState(String(minUsers));
  const seats = Number.parseInt(seatsInput, 10);
  const seatsValid = Number.isFinite(seats) && seats >= 1;
  const belowMinimum = isEnterprise && (!seatsValid || seats < minUsers);

  const [state, setState] = useState<PayState>("idle");
  const [error, setError] = useState<string | null>(null);

  // Reset the seat count to this price's minimum whenever the audience
  // (or the minimum itself) changes, so switching from Individual to
  // Enterprise — or between plans with different minimums — never leaves
  // a stale, possibly-too-low number sitting in the box.
  useEffect(() => {
    if (isEnterprise) setSeatsInput(String(minUsers));
  }, [isEnterprise, minUsers]);

  useEffect(() => {
    // Warm the checkout script up front so the Pay button opens instantly.
    loadRazorpayScript().catch(() => {
      // Non-fatal — handlePay will surface the error when actually clicked.
    });
  }, []);

  const total = price ? price.price * (isEnterprise ? (seatsValid ? seats : 0) : 1) : null;

  async function handlePay() {
    if (!price || belowMinimum) return;
    setError(null);
    setState("opening");
    try {
      await loadRazorpayScript();
      const order = await licensingApi.createCheckout(plan.id, bt, isEnterprise ? seats : undefined, organizationId);

      const Razorpay = (window as any).Razorpay;
      const rzp = new Razorpay({
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        order_id: order.order_id,
        name: "Tsheet",
        description: isEnterprise
          ? `${order.plan_name} — ${cycle} — ${order.seats} users`
          : `${order.plan_name} — ${cycle}`,
        theme: { color: "#23345A" },
        handler: async (response: any) => {
          setState("verifying");
          try {
            const result = await licensingApi.verifyCheckout(
              response.razorpay_order_id,
              response.razorpay_payment_id,
              response.razorpay_signature
            );
            // Hand off to PricingPage immediately — it owns what happens
            // after a successful payment (redirect + success banner).
            onPaymentSuccess(result);
          } catch (e) {
            setError(e instanceof ApiError ? e.message : "We couldn't verify that payment. Please contact support before retrying.");
            setState("error");
          }
        },
        modal: {
          ondismiss: () => setState("idle"),
        },
      });
      rzp.on("payment.failed", () => {
        setError("Payment failed or was cancelled.");
        setState("error");
      });
      setState("paying");
      rzp.open();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't start checkout.");
      setState("error");
    }
  }

  const busy = state === "opening" || state === "paying" || state === "verifying";

  return (
    <div className="max-w-md space-y-3">
      <button onClick={onBack} className="text-xs text-ink-soft hover:text-ink transition-colors">
        ← Back to plans
      </button>
      <Panel title="Billing Summary" subtitle={plan.name}>
        <div className="p-5 space-y-5">
          {/* Audience / cycle — still adjustable here, so a wrong pick on
              PricingPage doesn't mean a trip back to fix it. */}
          <div className="space-y-2">
            <FilterTabs options={["Individual", "Enterprise"]} value={audience} onChange={(v) => setAudience(v as Audience)} />
            <FilterTabs options={["Monthly", "Yearly"]} value={cycle} onChange={(v) => setCycle(v as Cycle)} />
          </div>

          {/* Line-item breakdown */}
          <div className="rounded-md border border-line divide-y divide-line text-sm">
            <div className="flex items-center justify-between px-4 py-2.5">
              <span className="text-ink-soft">Plan</span>
              <span className="font-medium text-ink">{plan.name}</span>
            </div>
            <div className="flex items-center justify-between px-4 py-2.5">
              <span className="text-ink-soft">License type</span>
              <span className="font-medium text-ink">{audience}</span>
            </div>
            <div className="flex items-center justify-between px-4 py-2.5">
              <span className="text-ink-soft">Billing cycle</span>
              <span className="font-medium text-ink">{cycle}</span>
            </div>
            <div className="flex items-center justify-between px-4 py-2.5">
              <span className="text-ink-soft">{isEnterprise ? "Price per user" : "Price"}</span>
              <span className="font-medium text-ink">{price ? formatCurrency(price.price, price.currency) : "—"}</span>
            </div>

            {isEnterprise && (
              <div className="px-4 py-3 space-y-1.5">
                <div className="flex items-center justify-between gap-3">
                  <label htmlFor="seats" className="text-ink-soft">
                    Number of users
                  </label>
                  <input
                    id="seats"
                    type="number"
                    min={1}
                    value={seatsInput}
                    onChange={(e) => setSeatsInput(e.target.value)}
                    className={`w-24 border rounded-md px-2.5 py-1.5 text-right text-sm text-ink bg-surface ${
                      belowMinimum ? "border-danger" : "border-line"
                    }`}
                  />
                </div>
                <p className={`text-[11px] ${belowMinimum ? "text-danger" : "text-ink-faint"}`}>
                  Minimum {minUsers} users for an Enterprise license.
                </p>
              </div>
            )}

            <div className="flex items-center justify-between px-4 py-3 bg-paper">
              <span className="font-semibold text-ink">Total {isEnterprise && seatsValid ? `(${seats} users)` : ""}</span>
              <span className="text-xl font-bold text-ink">{total !== null && price ? formatCurrency(total, price.currency) : "—"}</span>
            </div>
          </div>

          {error && <div className="px-3 py-2 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">{error}</div>}

          <button
            onClick={handlePay}
            disabled={!price || belowMinimum || busy}
            className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {state === "opening" && "Opening secure checkout…"}
            {state === "verifying" && "Verifying payment…"}
            {(state === "idle" || state === "paying" || state === "error") &&
              (price && total !== null ? `Pay ${formatCurrency(total, price.currency)}` : "Pay")}
          </button>
          <p className="text-[11px] text-ink-faint text-center">Payments are processed securely by Razorpay.</p>
        </div>
      </Panel>
    </div>
  );
}
