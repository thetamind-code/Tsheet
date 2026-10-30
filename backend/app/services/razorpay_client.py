"""
Thin wrapper around Razorpay's Orders API and payment-signature
verification — the two calls the licensing checkout flow needs.

Reuse note: this file has no dependency on anything else in the app except
`settings` (for the two API keys) and `AppError` (for a consistent error
envelope) — copy it as-is into another app alongside the rest of the
licensing module.

RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are placeholders (empty strings)
until real values are supplied — same pattern as the Google/Microsoft OAuth
settings in app/core/config.py. Get test keys from the Razorpay dashboard
(Settings -> API Keys, "Test Mode") and put them in `.env`:

    RAZORPAY_KEY_ID=rzp_test_xxxxxxxxxxxx
    RAZORPAY_KEY_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx

That's all that's needed to take real test-mode payments; swapping in live
keys (rzp_live_...) later is the only change needed to go live.
"""
import hashlib
import hmac

import httpx

from app.core.config import settings
from app.gateway.errors import AppError

RAZORPAY_BASE_URL = "https://api.razorpay.com/v1"


class RazorpayNotConfigured(AppError):
    def __init__(self):
        super().__init__(
            "Razorpay isn't configured yet. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in the "
            "backend's .env (test keys from the Razorpay dashboard to start) and restart the app.",
            code="RAZORPAY_NOT_CONFIGURED",
            status_code=503,
        )


def _require_configured() -> None:
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise RazorpayNotConfigured()


async def create_order(*, amount_paise: int, currency: str, receipt: str) -> dict:
    """Creates a Razorpay Order — the object Razorpay's Checkout widget
    needs client-side, and the thing a later payment gets matched against
    when verifying its signature. `amount_paise` must be an integer in the
    smallest currency unit (paise for INR: ₹1 = 100 paise)."""
    _require_configured()
    try:
        async with httpx.AsyncClient(
            timeout=10, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
        ) as client:
            resp = await client.post(
                f"{RAZORPAY_BASE_URL}/orders",
                json={
                    "amount": amount_paise,
                    "currency": currency,
                    "receipt": receipt,
                    "payment_capture": 1,
                },
            )
    except httpx.HTTPError as exc:
        # Network/proxy/timeout failures reaching Razorpay — surfaced as a
        # clean 502 rather than an unhandled 500, same as a non-2xx response
        # below.
        raise AppError(
            f"Couldn't reach Razorpay to create the order: {exc}",
            code="RAZORPAY_UNREACHABLE",
            status_code=502,
        )
    if resp.status_code >= 300:
        raise AppError(
            f"Razorpay order creation failed: {resp.text}",
            code="RAZORPAY_ERROR",
            status_code=502,
        )
    return resp.json()


def verify_payment_signature(*, order_id: str, payment_id: str, signature: str) -> bool:
    """Razorpay's documented verification: HMAC-SHA256 of
    "{order_id}|{payment_id}" using the key secret must equal the
    signature Checkout hands back client-side. This is what actually
    proves the payment happened — never trust the client's callback firing
    on its own; a compromised or buggy frontend could call it without a
    real payment behind it."""
    _require_configured()
    body = f"{order_id}|{payment_id}".encode()
    expected = hmac.new(settings.RAZORPAY_KEY_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
