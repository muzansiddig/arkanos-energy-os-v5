# ARKANOS ENERGY OS v5.0-ENTERPRISE — Project Structure

## Repository Directory Map

```text
c:\Users\muzan\Downloads\a\
├── arkanos_energy_os_v5_0.py          # Primary v5.0-ENTERPRISE FastAPI app, financial engine & Arabic RTL UI
├── migrate_v4_3_to_v5_0.py            # Backup-first, transactional v4.3 -> v5.0 SQLite migration CLI & module
├── test_arkanos_v5_0.py               # Comprehensive pytest suite (functional, RBAC, UAT, security, concurrency, perf)
├── arkanos_energy_os_v4_3.py          # Preserved v4.3 baseline application (untouched)
├── test_arkanos_v4_3.py               # Preserved v4.3 baseline regression tests (untouched)
├── requirements.txt                   # Pinned runtime & test Python dependencies
├── .env.example                       # Complete environment configuration template (no real secrets)
├── README.md                          # Project overview & quickstart instructions
├── ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip  # Clean packaged final delivery archive
└── docs/
    ├── PROJECT_AUDIT.md               # Phase 1 independent technical audit
    ├── PROJECT_STRUCTURE.md           # Phase 1 repository & module inventory (this file)
    ├── DELIVERY_GAP_ANALYSIS.md       # Phase 1 gap analysis against all 7 acceptance gates
    ├── PROJECT_DELIVERY_PLAN.md       # Phase 2 requirement-by-requirement delivery plan
    ├── PHASE0_AUDIT_AND_INVENTORY.md  # Original v4.3 -> v5.0 feature & defect audit
    ├── FUNCTIONAL_COMPLETENESS_MATRIX.md  # Full requirement traceability matrix
    ├── API_DOCUMENTATION.md           # Complete REST API & role permission specification
    ├── DATABASE_DOCUMENTATION.md      # SQLite schema, constraints, minor units & indexes
    ├── ARCHITECTURE.md                # System architecture & financial invariants
    ├── MIGRATION_REPORT.md            # v4.3 -> v5.0 migration verification report
    ├── SECURITY_REPORT.md             # Security architecture & threat-model disclosures
    ├── SECURITY_VALIDATION_REPORT.md  # Executed security validation test evidence
    ├── TEST_EXECUTION_REPORT.md       # Executed test suite results & benchmarks
    ├── USER_ACCEPTANCE_TEST_REPORT.md # End-to-end UAT & live browser desktop/mobile report
    ├── KNOWN_ISSUES_AND_DEVIATIONS.md # Engineering corrections, scope boundaries & business decisions
    ├── DEPLOYMENT_AND_BACKUP_GUIDE.md # Deployment, logging, backup/restore & troubleshooting runbook
    └── FINAL_HANDOVER_REPORT.md       # Final 16-section handover report & gate sign-off
```

## Internal Structure of `arkanos_energy_os_v5_0.py`

| Section | Responsibility |
|---|---|
| `0. Logging & Financial Precision` | Structured logging (`ARKANOS_LOG_LEVEL`), `Decimal` helpers (`D`, `q2`, `q6`, `to_minor`, `from_minor`, `dec_f`) |
| `1. Security, DB, Backup, Audit, Idempotency` | PBKDF2-SHA256, SQLite WAL/`db()` context manager, SHA-256 `log_audit`, `create_db_backup`, `notify_ntfy`, `_check_idempotency`/`_save_idempotency`, `init_db`, auth & RBAC dependencies, rate limiter |
| `2. Pydantic Models` | Strict input schemas with `allow_inf_nan=False`, bounds, and literal enums |
| `3. Domain Rules & FX` | Deal qualification, WhatsApp bot, `csv_safe`, `Decimal` FX conversion & metadata loaders, CSRF/Security-Headers middleware |
| `4. Auth, Health & Core Operations (v4.3)` | `/api/health`, `/api/auth/*`, `/api/system/backup`, `/api/suppliers`, `/api/deals*`, `/api/trucks`, `/api/trips*`, `/api/maintenance`, `/api/holding/transfer`, `/webhook/whatsapp` |
| `5. Accounts, Payments, Approvals & Reversals (v5.0)` | `EFFECTIVE_LEDGER_FILTER`, balance & pending reservation engine, `/api/accounts*`, `/api/payments*`, approve/reject/reverse |
| `6. Financial Reporting & Documents` | `/api/finance`, receivables/aging (`due_date`), reconciled monthly cash flow, `/api/docs/voucher/{pid}`, `/api/docs/statement` |
| `7. Audit Verification & 9-Rule Alerts` | `/api/audit/verify`, `/api/alerts` |
| `8. FX, Operational Dashboard, Exports & Docs` | `/api/fx`, `/api/dashboard-data`, `/api/export/{report}.csv`, `/api/docs/waybill/{id}`, `/api/docs/fco/{id}` |
| `9. Embedded Web UI (v5.0-ENTERPRISE)` | Complete Arabic RTL SPA (`UI_HTML`) served at `GET /` |
