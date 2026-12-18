# ARKANOS ENERGY OS v5.0-ENTERPRISE — Project Delivery Plan

## Delivery Status Legend
- `Completed and verified`
- `Implemented but unverified`
- `Partially implemented`
- `Missing`
- `Blocked`
- `Requires business approval`

## Requirement-by-Requirement Delivery Plan

| Req ID | Business Objective | Technical Implementation | Dependencies | Acceptance Criteria | Test Scenarios | Initial Status | Target Final Status |
|---|---|---|---|---|---|---|---|
| DEL-01 | Preserve all v4.3 operational modules (auth, deals, suppliers, trucks, trips, maintenance, holding, WhatsApp, FX, exports, audit) | `arkanos_energy_os_v5_0.py` preserving all v4.3 endpoints & tables + untouched v4.3 baseline files | SQLite DB, FastAPI | All v4.3 workflows operate without regression; v4.3 test suite passes | `test_01`, `test_arkanos_v4_3.py` | Completed and verified | Completed and verified |
| DEL-02 | Payment accounts management (4 types, 4 currencies, masked refs, active/inactive, safe defaults) | `payment_accounts` table, `/api/accounts*`, `ensure_default_accounts()` | `migrate_v4_3_to_v5_0.py` | Only CEO adds/toggles; max 6-digit ref; inactive blocked on new payments/approvals; no duplicate defaults | `test_07`, browser UAT | Completed and verified | Completed and verified |
| DEL-03 | Full payment lifecycle (IN/OUT, 8 categories, 6 methods, RV/PV vouchers, search/filter/pagination, non-truncated CSV) | `payments` table, `/api/payments*`, `/api/export/payments.csv` | DEL-02 | Valid payments persist & link; invalid combos rejected; filters & >200 CSV export complete | `test_03`, `test_04`, `test_09`, `test_12`, `test_16`, browser UAT | Completed and verified | Completed and verified |
| DEL-04 | Financial controls (approval threshold, SoD, rejection, immutable reversals, pending reservations, idempotency, concurrency, Decimal precision, historical FX) | `BEGIN IMMEDIATE`, WAL, `Decimal`/`amount_minor`, `EFFECTIVE_LEDGER_FILTER`, `idempotency_keys`, FX snapshot metadata | DEL-03 | Threshold & SoD enforced; reversal reconciles balance == cashflow net; concurrent withdrawals/approvals/collections never overspend; exact Decimal math | `test_05_and_06`, `test_08`, `test_10`, `test_11`, `test_16`, `test_17` | Completed and verified | Completed and verified |
| DEL-05 | Financial reporting, documents, 9-rule alerts & SHA-256 audit verification | `/api/finance`, `/api/docs/voucher/*`, `/api/docs/statement`, `/api/alerts`, `/api/audit/verify` | DEL-03, DEL-04 | Multi-currency separation; contractual `due_date` aging; all 9 alerts trigger with entity links; tamper & missing-hash detected | `test_12`, `test_13`, `test_14` | Completed and verified | Completed and verified |
| DEL-06 | End-to-end cross-module business workflow integration (6 Phase 5 workflows) | Full workflow tests spanning suppliers, deals, trips, receipts, approvals, rejections, reservations, reversals, historical FX | DEL-01..DEL-05 | All 6 multi-module workflows maintain 100% cross-table consistency | `test_17_end_to_end_business_workflows` + live browser UAT | Partially implemented | Completed and verified |
| DEL-07 | Frontend v5.0 UI delivery & real browser verification (desktop & mobile) | `UI_HTML` in `arkanos_energy_os_v5_0.py` + responsive polish if needed | DEL-01..DEL-05 | Real browser click-through passes for all roles, forms, actions, modals, reports, alerts, audit verify on desktop (1280×800) & mobile (390×844) with 0 JS errors | Live browser UAT (`USER_ACCEPTANCE_TEST_REPORT.md`) | Implemented but unverified | Completed and verified |
| DEL-08 | Security validation & operational readiness (logging, `/api/health`, SQLi/XSS/rate-limit/session TTL tests, troubleshooting guide) | Structured `logging`, `GET /api/health`, security validation tests, updated runbook | DEL-01..DEL-05 | SQLi/XSS/CSRF/RBAC/429/TTL tests pass; logs emit zero secrets; `/api/health` returns OK | `test_18_security_validation_and_performance` | Partially implemented | Completed and verified |
| DEL-09 | Safe v4.3 → v5.0 migration, rollback, backup & restore | `migrate_v4_3_to_v5_0.py`, `POST /api/system/backup` | SQLite | Dry-run, live migration + backup, idempotent re-run, rollback on error, restore verified | `test_15` | Completed and verified | Completed and verified |
| DEL-10 | Final handover documentation & clean ZIP delivery package | All 16+ required docs + verified clean ZIP archive | DEL-01..DEL-09 | Every required file present; zero secrets or temp DBs in ZIP; all gates evidenced | ZIP inspection & checklist | Missing | Completed and verified |
| BIZ-01 | Deal cancellation policy when confirmed payments exist; holding transfer account debit policy; CEO dual-control policy; legacy deal due-date backfill | Isolated in `KNOWN_ISSUES_AND_DEVIATIONS.md` & `FINAL_HANDOVER_REPORT.md` | Stakeholder sign-off | Explicit decision recorded without inventing unauthorized business rules | N/A | Requires business approval | Requires business approval |
