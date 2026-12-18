# ARKANOS ENERGY OS — Data Gap Analysis

| Gap Identified in Baseline v4.3/v5.0 | Impact | Resolution Implemented in Enterprise Data Platform |
|---|---|---|
| No immutable `fx_snapshots` table separating historical rate versions & provenance | Historical FX audits relied solely on JSON blobs | Added `fx_snapshots` table + `payments.fx_snapshot_id` + `GET /api/fx/snapshots` (`test_ent_05`) |
| No external Data Source Registry or reliability tracking | External integrations had no health/quota/licensing metadata | Added `data_sources` table + `/api/data/sources` with honest `PENDING_VERIFICATION`/`DISABLED` states |
| No raw evidence archive, lineage, or quarantine for external data | Invalid external payloads could corrupt analytics or vanish silently | Added `raw_ingestions`, `quarantined_records`, `canonical_market_data`, `/api/data/lineage/{id}`, `/api/data/quality` |
| No freshness/staleness indicators | Stale data risked being treated as live | Added `compute_freshness()` (`FRESH`/`RECENTLY_UPDATED`/`DELAYED`/`STALE`/`EXPIRED`/`UNVERIFIED`) in API & UI |
| No multi-source conflict resolution | Conflicting feeds lacked explicit selection & auditability | Added `reconcile_metric()` + `reconciliation_decisions` (verification tier > reliability > recency + spread flag) |
| No real-time UI push or event replay | Dashboard required manual page reloads | Added `LiveEventBus` + `GET /api/events/stream` SSE + `Last-Event-ID` replay + live UI `#sse_badge` |
| No PostgreSQL production support | SQLite single-writer bottleneck for multi-user scale | Added `db_layer.py` + `migrations/001_v5_enterprise_postgres.sql` + `docker-compose.yml` |
| **Remaining External Dependency Gap** | Live commercial API keys (EIA, AIS, FX) are not provisioned in this offline workspace | Documented honestly as `PENDING_VERIFICATION`/`DISABLED`; verified via controlled simulated fixtures in `test_ent_05` |
