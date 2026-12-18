# ARKANOS ENERGY OS — v5.0-ENTERPRISE

Enterprise financial upgrade and production delivery package of **ARKANOS ENERGY OS** (v4.3 → v5.0-ENTERPRISE), preserving all existing v4.3 operational capabilities while delivering full payment accounts, voucher-backed payment workflows, executive approvals, immutable reversal counter-entries, Decimal financial precision, historical FX snapshots, idempotency, real-time 9-rule alerts, structured logging, health monitoring, and SHA-256 audit log verification.

## Project Files

- `arkanos_energy_os_v5_0.py` — Upgraded ARKANOS ENERGY OS v5.0-ENTERPRISE application (FastAPI + SQLite + responsive Arabic RTL UI)
- `migrate_v4_3_to_v5_0.py` — Backup-first, transactional, idempotent v4.3 → v5.0 SQLite migration CLI & library
- `test_arkanos_v5_0.py` — Comprehensive 17-test automated pytest suite (functional, RBAC, E2E workflows, security, concurrency, migration, performance)
- `arkanos_energy_os_v4_3.py` & `test_arkanos_v4_3.py` — Preserved v4.3 baseline application & regression tests
- `requirements.txt` — Python dependencies
- `.env.example` — Documented environment variable configuration template (no secrets)
- `ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip` — Clean verified delivery archive

## Documentation (`docs/`)

- `docs/FINAL_HANDOVER_REPORT.md` — Final 16-section executive & technical handover report (Gates 1–7)
- `docs/PROJECT_AUDIT.md` — Independent technical audit
- `docs/PROJECT_STRUCTURE.md` — Complete repository & module map
- `docs/DELIVERY_GAP_ANALYSIS.md` — Gate-by-gate gap analysis
- `docs/PROJECT_DELIVERY_PLAN.md` — Requirement-by-requirement delivery plan
- `docs/PHASE0_AUDIT_AND_INVENTORY.md` — Baseline v4.3 inventory & reference script defect audit
- `docs/FUNCTIONAL_COMPLETENESS_MATRIX.md` — Full requirement traceability matrix (`34/34 IMPLEMENTED_AND_TESTED`)
- `docs/API_DOCUMENTATION.md` — Complete REST API & role permission reference
- `docs/DATABASE_DOCUMENTATION.md` — Schema, constraints, minor-unit precision & indexes
- `docs/ARCHITECTURE.md` — System architecture & financial integrity invariants
- `docs/MIGRATION_REPORT.md` — v4.3 → v5.0 migration verification report
- `docs/SECURITY_REPORT.md` — Security architecture & threat-model disclosures
- `docs/SECURITY_VALIDATION_REPORT.md` — Executed security validation evidence
- `docs/TEST_EXECUTION_REPORT.md` — Executed automated test & performance results
- `docs/USER_ACCEPTANCE_TEST_REPORT.md` — Live desktop & mobile browser UAT report
- `docs/KNOWN_ISSUES_AND_DEVIATIONS.md` — Repaired defects, engineering corrections, scope boundaries & business decisions
- `docs/DEPLOYMENT_AND_BACKUP_GUIDE.md` — Deployment, logging, backup/restore & troubleshooting runbook

## Quickstart

```bash
python -m pip install -r requirements.txt
# Configure environment variables from .env.example first
python -m pytest -v test_arkanos_v5_0.py
uvicorn arkanos_energy_os_v5_0:app --host 127.0.0.1 --port 8000 --workers 1
```
