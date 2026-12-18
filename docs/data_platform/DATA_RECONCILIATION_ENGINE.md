# ARKANOS ENERGY OS — Multi-Source Reconciliation Engine

Implemented in `reconcile_metric()` (`data_platform.py`) and table `reconciliation_decisions` (`GET /api/data/reconciliations`).

## Conflict Resolution Policy (`PRIORITY_VERIFICATION_THEN_RELIABILITY`)
1. Preserves ALL original source values in `raw_ingestions` and `canonical_market_data`.
2. Ranks latest non-invalid candidates per source by: (a) non-suspect quality, (b) verification tier (`OFFICIAL_BENCHMARK` > `VERIFIED_API` > `SOURCE_REPORTED` > `INDICATIVE`), (c) `reliability_score`, (d) newest `published_at`.
3. **Never blindly averages conflicting values** and never lets an unreliable newer feed override an official benchmark.
4. Calculates exact `spread_pct = (max - min) / min * 100` in `Decimal`; spreads `> 2.0%` set `requires_manual_review = 1` and preserve all rejected alternatives in `alternatives_json` (verified in `test_ent_05`: `$75.00` official benchmark beat `$79.00` indicative feed with `5.33%` spread flagged for review).
