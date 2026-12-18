# ARKANOS ENERGY OS — Data Source Registry

Implemented in SQLite (`data_platform.py`) and PostgreSQL (`migrations/001_v5_enterprise_postgres.sql`) table `data_sources`, exposed via:
- `GET /api/data/sources` (roles with `data_platform.view`) — returns all registered sources with dynamically computed `freshness` state.
- `POST /api/data/sources` (`holding_ceo` / `data_platform.manage`) — registers or updates sources with SSRF URL validation (`validate_outbound_url`).

## Registered Schema Fields
`source_id`, `name`, `provider`, `category`, `base_url`, `endpoint`, `access_method`, `auth_method`, `data_types_json`, `geo_coverage`, `expected_interval_sec`, `observed_interval_sec`, `last_success_at`, `last_failure_at`, `source_published_at`, `latency_ms`, `reliability_score`, `verification_status`, `licensing`, `quota_limit`, `quota_used`, `cost_tier`, `status`, `fallback_source_id`, `created_at`.

## Supported Source Statuses
`ACTIVE` · `DEGRADED` · `UNAVAILABLE` · `EXPIRED` · `DISABLED` · `PENDING_VERIFICATION`.
