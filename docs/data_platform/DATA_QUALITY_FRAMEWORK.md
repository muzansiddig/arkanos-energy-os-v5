# ARKANOS ENERGY OS — Data Quality Framework

Implemented in `ingest_external_record()` (`data_platform.py`) and `GET /api/data/quality`.

## Automated Validation Checks
- Required fields & schema bounds, finite positive numeric checks, supported currency domain checks (`USD`, `SAR`, `AED`, `SDG`), SSRF URL validation, untrusted text directive sanitization, duplicate content-hash detection, and `>50%` single-source historical outlier jump detection (`SUSPECT`).

## Quality States & Quarantine Policy
- States: `VALID`, `VALID_WITH_WARNINGS`, `SUSPECT`, `INVALID`, `UNVERIFIED`.
- **Zero Silent Loss**: Invalid incoming records are preserved in `raw_ingestions`, logged in `quarantined_records` (with `validation_rule`, `error_category`, `error_description`), and recorded in `data_events (DEAD_LETTER)` — never entering `canonical_market_data` or contaminating business calculations (`test_ent_05`).
