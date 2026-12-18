# ARKANOS ENERGY OS — Real-Time Data Processing Engine

## Controlled Event Lifecycle (`data_events` & `data_platform.py`)

`RECEIVED` → `AUTHENTICATED` → `VALIDATED` → `DEDUPLICATED` → `NORMALIZED` → `STORED` → `PROCESSED` → `DISTRIBUTED` (or `FAILED` / `DEAD_LETTER`).

- **Unique Event IDs**: `evt-<16hex>` with `correlation_id`, `schema_version`, `idempotency_key`, `retry_count`, `event_time`, `ingested_at`, `processed_at`.
- **Deduplication**: Enforced via both `idempotency_key UNIQUE` and `(source_id, content_hash)` lookup against `raw_ingestions`.
- **Dead-Letter & Replay**: Invalid/failed events move to `DEAD_LETTER` alongside `quarantined_records`; operators can replay via `POST /api/data/events/{event_id}/replay` (`test_ent_05`).
- **Timestamp Distinction**: Separately records `published_at` (source time), `event_time`, `retrieved_at` (ingestion time), and `processed_at`.
- **Graceful Degradation**: Provider outages preserve last valid canonical records and mark them `STALE`/`EXPIRED` rather than fabricating data or halting operational transactions.
