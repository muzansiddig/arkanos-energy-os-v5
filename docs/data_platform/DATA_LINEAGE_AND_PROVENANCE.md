# ARKANOS ENERGY OS — Data Lineage & Provenance

## End-to-End Traceability Chain

`data_sources` → `raw_ingestions` (immutable original payload + SHA-256 `content_hash`) → `data_events` (event lifecycle + `correlation_id`) → `canonical_market_data` (normalized value + `data_version` + `transformation_history_json`) → `reconciliation_decisions` (selected vs rejected alternatives) → Business Modules / AI Query / Reports.

## Financial FX Provenance
- Every FX update inserts a NEW immutable row in `fx_snapshots` (never overwriting prior rates).
- Every `payments` row stores `fx_snapshot_id`, `fx_snapshot_json`, `fx_rate_used`, `fx_rate_source`, `fx_effective_at`, and `usd_equivalent_minor`.
- Inspectable via `GET /api/fx/snapshots`, `GET /api/payments/{pid}`, and `GET /api/data/lineage/{record_id}` (verified in `test_10` and `test_ent_05`).
