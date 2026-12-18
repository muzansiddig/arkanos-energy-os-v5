# ARKANOS ENERGY OS — Data Platform Test Report

## Executed Verification (`test_arkanos_enterprise.py` + `test_arkanos_v5_0.py`)

**Command Executed**: `python -m pytest -v test_arkanos_v5_0.py test_arkanos_enterprise.py`  
**Result**: **23 passed, 0 failed** in `77.49s` (plus `test_arkanos_v4_3.py`: `ALL TESTS PASSED`).

## Simulated Fixture vs Live External Source Distinction (Mandatory Disclosure)

- **Verified Against Live Local Engine**: Internal PostgreSQL DDL/translator, SQLite WAL, immutable `fx_snapshots`, `data_sources` registry, SSRF URL blocker, controlled ingestion (`raw_ingestions` → `data_events` → `canonical_market_data`), invalid record quarantine + dead-letter replay, multi-source reconciliation (`SIM_OFFICIAL_BRENT` `$75.00` beating `SIM_INDICATIVE_BRENT` `$79.00` with `5.33%` spread review flag), freshness/staleness detection (`FRESH` vs `STALE`/`EXPIRED`), lineage inspection (`/api/data/lineage/{id}`), real-time permission-filtered SSE (`/api/events/stream?once=true`), and AI prompt-injection blocking (`test_ent_05`).
- **NOT Live-Tested Against Paid/Public Internet Providers**: Live polling against `api.eia.gov`, `api.worldbank.org`, `open.er-api.com`, `api.marinetraffic.com`, or `marine-api.open-meteo.com` was NOT executed in this offline sandbox; all external providers remain transparently marked `PENDING_VERIFICATION` or `DISABLED` in the registry until credentials and network access are provisioned.
