# ARKANOS ENERGY OS — Data Observability Framework

Implemented via `GET /api/data/observability`, `GET /api/data/quality`, `GET /api/data/sources`, and `GET /api/health`.

## Live Operational Metrics Exposed
1. **Data Source Health**: `sources_by_status` (`ACTIVE`, `DEGRADED`, `UNAVAILABLE`, `DISABLED`, `PENDING_VERIFICATION`), `last_success_at`, `last_failure_at`, `quota_used` / `quota_limit`, per-source `freshness`.
2. **Ingestion & Event Pipeline**: `events_by_status` (`DISTRIBUTED`, `DEDUPLICATED`, `DEAD_LETTER`), `raw_ingestions`, `canonical_records`, `quarantined_records`.
3. **Real-Time Delivery & Security**: `sse_active_connections`, `external_actions_logged`, `open_security_anomalies`, `database_backend`, and `X-Correlation-ID` on every HTTP response.
