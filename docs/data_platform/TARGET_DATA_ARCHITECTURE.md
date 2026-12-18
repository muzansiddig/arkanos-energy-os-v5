# ARKANOS ENERGY OS — Target Enterprise Data Architecture

## 7-Layer Integrated Architecture (Implemented in `data_platform.py` & `db_layer.py`)

1. **Layer 1 — Data Sources**: Internal operational/financial tables + registered external sources (`data_sources`: EIA, World Bank, FX, Maritime AIS, Port Weather).
2. **Layer 2 — Data Ingestion**: Controlled `POST /api/data/ingest` + WhatsApp webhook + extensible REST/Polling adapters guarded by `validate_outbound_url()` SSRF validation.
3. **Layer 3 — Raw Data Storage**: Immutable `raw_ingestions` storing original JSON payload, SHA-256 `content_hash`, source URL, retrieval/publication/event timestamps, and schema version.
4. **Layer 4 — Validation & Normalization**: Type/null/range/currency/outlier validation + prompt-injection text sanitization (`sanitize_untrusted_text`). Invalid records route to `quarantined_records` + `data_events (DEAD_LETTER)`.
5. **Layer 5 — Canonical Data Platform**: Shared canonical operational tables + `fx_snapshots` + `canonical_market_data` with explicit versions and provenance links.
6. **Layer 6 — Processing & Intelligence**: Freshness evaluation, multi-source reconciliation (`reconciliation_decisions`), 9 operational alerts, 5 fraud anomaly rules, and read-only grounded AI query engine (`run_ai_intelligence_query`).
7. **Layer 7 — Data Distribution**: Role-scoped REST APIs, real-time SSE (`/api/events/stream`), CSV exports, printable vouchers/statements, and `#pnl_intel` UI dashboard.

**Hard Boundary Rule**: External data NEVER directly mutates confirmed financial payments or account balances; it informs decisions while financial state transitions pass strictly through RBAC + approval controls.
