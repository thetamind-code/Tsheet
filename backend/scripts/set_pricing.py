"""
Sets license prices — this is the ONLY sanctioned way to change what a
plan costs. The admin UI can edit a plan's name, its features, and a
price's minimum-seat count, but never the amount (see
app/models/licensing.py:PriceUpdate for why) — pricing is a business
decision, made here by editing PRICING below and re-running this script,
not an in-app edit anyone signed in as a superuser can make.

Unlike scripts/migrate_licensing.py (which only seeds a plan the first
time it's created and never touches it again), this script is meant to be
re-run: every time it runs, it OVERWRITES each listed price's amount,
currency and minimum-seat count to match PRICING below. Run it after
editing this file to push a price change live.

Usage:
    python -m scripts.set_pricing            # apply PRICING below
    python -m scripts.set_pricing --dry-run   # show what would change, write nothing

Currency: amounts are in INR. The starting figures were computed from the
module's original USD prices at a placeholder rate of 1 USD = ₹85 — e.g.
Standard's enterprise-monthly $2,500 -> ₹2,12,500 — purely so the page
doesn't launch showing zeroes. Edit the numbers below to your actual INR
price list; the conversion was never meant to be the final word on price.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.db.database import get_connection
from app.repositories import licensing_repo

CURRENCY = "INR"

# billing_type -> (amount in INR, min_users or None)
PRICING = {
    "standard": {
        "individual_monthly": (50, None),
        "individual_yearly": (600, None),
        "enterprise_monthly": (40, 25),
        "enterprise_yearly": (480, 25),
    },
    "premium": {
        "individual_monthly": (100, None),
        "individual_yearly": (1200, None),
        "enterprise_monthly": (90, 25),
        "enterprise_yearly": (1080, 25),
    },
}


def apply_pricing(db, *, dry_run: bool) -> None:
    for plan_key, prices in PRICING.items():
        plan = licensing_repo.get_plan_by_key(db, plan_key)
        if not plan:
            print(f"  Skipping '{plan_key}' — no such plan yet (run scripts.migrate_licensing first).")
            continue

        for billing_type, (amount, min_users) in prices.items():
            existing = licensing_repo.get_price(db, plan["id"], billing_type)
            # Overwriting on every run is deliberate (see module docstring) —
            # but the optional manual fallback link is left alone either way,
            # since that's not a pricing decision this script makes.
            payment_url = existing["payment_url"] if existing else None
            action = "would update" if existing else "would create"
            if dry_run:
                print(f"  [{plan_key}] {billing_type}: {action} -> {CURRENCY} {amount:,} (min_users={min_users})")
                continue
            licensing_repo.upsert_price(
                db,
                plan_id=plan["id"],
                billing_type=billing_type,
                price=amount,
                currency=CURRENCY,
                min_users=min_users,
                payment_url=payment_url,
            )
            print(f"  [{plan_key}] {billing_type}: set to {CURRENCY} {amount:,} (min_users={min_users})")


def main():
    dry_run = "--dry-run" in sys.argv[1:]
    print(f"Setting license prices for DB_ENGINE={settings.DB_ENGINE}{' (dry run)' if dry_run else ''}...")
    with get_connection() as db:
        apply_pricing(db, dry_run=dry_run)
    print("Done." if not dry_run else "Dry run complete — nothing written.")


if __name__ == "__main__":
    main()
