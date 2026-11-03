#!/usr/bin/env bash
# Loads the starting data a brand-new database needs: license plans + prices, and the feature catalogue per plan.
# (schema_mysql.sql only creates empty tables.) bootstrap.sh runs this for you; run it by hand if the Buy License
# page shows no plans. Safe to repeat: existing plans/features are left alone; only set_pricing overwrites prices.
#
#   bash ./scripts/seed.sh            seed + apply the prices in backend/scripts/set_pricing.py
#   bash ./scripts/seed.sh --no-prices   seed only (keep prices you have already set)
. "$(dirname "$0")/_lib.sh"

run() { dc run --rm --no-deps backend python -m "scripts.$1" "${@:2}"; }
dc up -d mysql
wait_healthy mysql 240
echo "== License plans, prices and features"
run migrate_licensing
run migrate_feature_management
run migrate_feature_overrides
if [ "${1:-}" != "--no-prices" ]; then
  echo "== Prices (from scripts/set_pricing.py)"
  run set_pricing
fi
echo "Done. Reload Buy License."
