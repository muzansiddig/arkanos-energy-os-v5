# PHASE 0 — Complete Source Code Audit & Implementation Inventory

## 1. Repository Audit Summary

Audited workspace: `c:\Users\muzan\Downloads\a`
Baseline v4.3 files inspected in full:
- `arkanos_energy_os_v4_3.py` (1,326 lines, single-file FastAPI + SQLite + embedded Arabic RTL Web UI)
- `test_arkanos_v4_3.py` (125 lines, end-to-end `TestClient` integration tests)

Reference v5.0 upgrade specification inspected in full:
- `arkanos_energy_os_v5_0_fixed.py` (user-supplied v5.0 specification script)
- `test_arkanos_v5_0_fixed.py` (user-supplied v5.0 test specification)
- `requirements.txt` & v5.0 README notes
- Master Engineering Execution Prompt (Sections 1–25)

---

## 2. Existing v4.3 Feature Inventory

| Feature | Implementation Location (`arkanos_energy_os_v4_3.py`) | Backend Function | API Endpoint | DB Tables | Frontend Components | Permissions | Existing Tests (`test_arkanos_v4_3.py`) | Dependencies | Upgrade Impact / Conflicts |
|---|---|---|---|---|---|---|---|---|---|
| Authentication (Login / Logout / Me / Change Password) | L235–262, L426–475 | `login`, `logout`, `me`, `change_password`, `get_current_user`, `require_role`, `_check_rate_limit` | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/auth/change-password` | `users`, `audit_logs` | `#login_box`, `login()`, `logout()`, `changePassword()` | Public login; authenticated for me/change-password | L35–42, L99–105 | `SESSIONS` in-memory dict, `LOGIN_ATTEMPTS`, PBKDF2-SHA256 (600k iters, 120k legacy) | Add `accountant` seed user; preserve all 3 v4.3 roles (`holding_ceo`, `broker`, `dispatcher`); hash-chain audit entries |
| Security Middleware & Headers | L409–424 | `security_middleware` | All HTTP routes | None | `req()` sends `X-Requested-With: arkanos` | All | L35, L120 | FastAPI middleware | Preserve CSRF header check (except `/webhook/*`) and CSP/X-Frame-Options/nosniff/Referrer-Policy headers |
| Database Backup | L126–137, L477–483 | `create_db_backup`, `backup_db` | `POST /api/system/backup` | All SQLite tables | `#btn_backup`, `backup()` | `holding_ceo` | None in v4.3 (added in v5.0) | `sqlite3.backup()` | Preserve; add backup/restore test & WAL checkpoint safety |
| Supplier Management | L168–171, L272–279, L485–495 | `add_supplier` | `POST /api/suppliers` | `suppliers`, `audit_logs` | `#pnl_fleet_sup`, `#pnl_sup`, `#tb_sup`, `#d_sup`, `addSupplier()` | `holding_ceo`, `broker` | Implicit via dashboard | None | Link `payments.supplier_id` for `SUPPLIER_PAYMENT`; preserve v4.3 CRUD |
| Deal Management (B2B Vessel, B2C Truck, B2C Drum) | L172–180, L281–303, L354–363, L497–549 | `qualify_deal`, `add_deal`, `patch_deal` | `POST /api/deals`, `PATCH /api/deals/{deal_id}` | `deals`, `suppliers`, `audit_logs` | `#pnl_deal`, `#pnl_deals_tbl`, `#tb_deals`, `addDeal()`, `nextDoc()`, `cancelDeal()`, `payDeal()` | `holding_ceo`, `broker` | L70–81 | `MARGIN_FLOORS`, `notify_ntfy` | **Conflict (intentional v5.0 rule):** Direct manual edits to `paid_amount` / `settlement_status` in `POST /api/deals` and `PATCH /api/deals/{id}` are blocked (400) so all financial changes pass through `/api/payments`. Add optional `due_date` column. Update `payDeal()` to open payment entry workflow. |
| Fleet / Truck Management | L181–185, L305–310, L551–564 | `add_truck` | `POST /api/trucks` | `trucks`, `audit_logs` | `#pnl_fleet_sup`, `#pnl_trucks`, `#tb_trucks`, `addTruck()` | `holding_ceo`, `dispatcher` | L45, L50, L55 | Unique `plate_number` | Preserve; integrate service-due alerts |
| Trip Management (Create, Deliver, Cancel) | L186–194, L312–329, L566–626 | `add_trip`, `deliver_trip`, `cancel_trip` | `POST /api/trips`, `POST /api/trips/{trip_id}/deliver`, `POST /api/trips/{trip_id}/cancel` | `trips`, `trucks`, `audit_logs` | `#pnl_trip`, `#tb_trips`, `addTrip()`, `deliver()`, `cancelTrip()` | `holding_ceo`, `dispatcher` | L46–61 | `LOSS_TOLERANCE_PCT`, 25% default reserve | **Conflict (intentional v5.0 rule):** Direct manual `payment_collected` entry blocked on `POST /api/trips` (>0) and `POST /api/trips/{id}/deliver` (not None); removed from trip HTML form; populated via `FREIGHT_RECEIPT` payment workflow. Use `Decimal` for profit/reserve/loss calculations. |
| Maintenance Logs | L195–197, L212–214, L331–337, L628–646 | `add_maintenance` | `POST /api/maintenance` | `maintenance_logs`, `trucks`, `audit_logs` | `#pnl_maint`, `addMaint()` | `holding_ceo`, `dispatcher` | L64–67 | `trucks.plate_number` | Preserve; use `Decimal` for reserve balance calculations |
| Holding Transfers | L198–201, L339–344, L648–658 | `transfer_holding` | `POST /api/holding/transfer` | `holding_transfers`, `audit_logs` | `#pnl_hold`, `#pnl_transfers`, `#tb_transfers`, `addHoldingTransfer()` | `holding_ceo` | None in v4.3 (added in v5.0) | `AllocTarget` (`GOLD_RESERVE`, `WORKING_CAPITAL`, `EXPANSION`) | Preserve; add `allow_inf_nan=False` and optional idempotency support |
| WhatsApp Leads Webhook | L202–204, L346–349, L365–384, L660–673 | `wa_bot`, `whatsapp_webhook` | `POST /webhook/whatsapp` | `whatsapp_leads` | `#pnl_leads`, `#tb_leads` | Shared secret `X-Webhook-Secret` | L94–96 | `WEBHOOK_SECRET`, `notify_ntfy` | Preserve 100% |
| FX Rates & Conversion | L209–211, L675–721 | `load_rates`, `convert`, `total_in`, `get_fx`, `set_fx` | `GET /api/fx`, `POST /api/fx` | `fx_rates`, `audit_logs` | `#pnl_fx`, `#tb_fx`, `setFx()`, `#display_cur` | Read: all auth; Write: `holding_ceo` | L108–117 | Default USD=1.0, SAR=3.75, AED=3.6725 | Upgrade arithmetic to `Decimal`; store FX snapshot + rate metadata on every payment |
| Dashboard Data & Role Isolation | L723–810 | `dashboard_data` | `GET /api/dashboard-data` | All operational tables | `refresh()`, KPI cards, all tables | All authenticated roles (scoped by role) | L49–55, L60–67, L83–86, L108–117 | `PAGE_LIMIT=200`, `TRIP_FINANCIAL_FIELDS` | Extend role scoping cleanly for `accountant` (`total_trip_profit=None`, `reserve_balance=None`, `expected_commission=None`, etc.); keep `broker`, `dispatcher`, `holding_ceo` views intact |
| CSV Exports | L386–391, L812–838 | `csv_safe`, `export_csv` | `GET /api/export/{report}.csv` | `trips`, `deals`, `audit_logs` | `#btn_trips_csv`, `#btn_deals_csv`, `#btn_audit_csv`, `dl()` | `trips`: ceo/ops; `deals`: ceo/broker; `audit`: ceo | L87–88 | Excel formula injection guard | Add `payments` CSV export (`holding_ceo`, `accountant`) with full filter support and no 200-row truncation |
| Printable Operational Docs | L840–879 | `waybill_doc`, `fco_doc` | `GET /api/docs/waybill/{trip_id}`, `GET /api/docs/fco/{deal_id}` | `trips`, `deals` | Links in `#tb_trips`, `#tb_deals` | `waybill`: ceo/ops; `fco`: ceo/broker | L91 (XSS escaping) | `esc()` HTML escaping | Preserve; add `voucher_doc` and `statement_doc` |
| Audit Trail | L119–124, L205–208 | `log_audit` | Displayed in `/api/dashboard-data` & `/api/export/audit.csv` | `audit_logs` | `#pnl_audit`, `#tb_audit` | `holding_ceo` | L104–105, L117 | `json.dumps` | Upgrade with SHA-256 hash chain (`prev_hash`, `row_hash`) + `GET /api/audit/verify` |

---

## 3. Critical Defects Identified in the Reference v5.0 Script (Mandatory Fixes)

During Phase 0 audit of the supplied `arkanos_energy_os_v5_0_fixed.py` and `test_arkanos_v5_0_fixed.py`, the following critical engineering defects and gaps against the Master Execution Prompt were identified:

1. **CRITICAL ACCOUNTING DEFECT — Double-Subtraction on Payment Reversal (`account_balance` vs `reverse_payment`)**:
   - In the reference script, `reverse_payment()` BOTH updates the original payment's `status` from `'CONFIRMED'` to `'REVERSED'` AND inserts a separate counter-entry row with `status = 'CONFIRMED'` and opposite direction.
   - However, `account_balance()` filtered `WHERE status = 'CONFIRMED'` only!
   - Consequence: When a confirmed `IN` payment of `3,000` (on an account with balance `8,000`) was reversed, excluding the original row subtracted `3,000` AND including the counter-entry subtracted another `3,000`, resulting in a corrupt balance of `2,000` instead of the mathematically correct `5,000` (`+6,000 - 1,000 = 5,000`). Meanwhile `cashflow` included `status IN ('CONFIRMED', 'REVERSED')` and reported net `5,000` — a `3,000` discrepancy between account balance and cash flow!
   - Furthermore, reversing a reversal entry (`reversal_of IS NOT NULL`) was not blocked.
   - **Resolution**: Count `'CONFIRMED'` rows plus `'REVERSED'` rows that have a linked confirmed counter-entry (`EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = payments.id AND r.status = 'CONFIRMED')`) in `account_balance()`. This produces exact net zero for reversed pairs (`+3,000 + (-3,000) = 0`, final balance `5,000`), matches `cashflow` net (`5,000`), remains backward-compatible with any legacy `REVERSED` row without a counter-entry, and blocks reversing a reversal row.

2. **Floating-Point Financial Arithmetic (Section 19.1)**:
   - Reference script used Python `float` and SQLite `REAL` for all monetary sums, conversions, and balances.
   - **Resolution**: Use `decimal.Decimal` with `ROUND_HALF_UP` (2 decimal places for currency amounts, 6 decimal places for FX ratios) across all backend financial calculations, store exact integer minor units (`amount_minor INTEGER`) in SQLite alongside `amount`, and add `allow_inf_nan=False` to all numeric Pydantic input fields.

3. **Historical FX Metadata (Section 19.2)**:
   - Reference script stored only `fx_snapshot_json` (`{"USD": 1.0, ...}`) without source, effective date, or frozen USD equivalent.
   - **Resolution**: Add `fx_rate_used`, `fx_rate_source`, `fx_effective_at`, and `usd_equivalent_minor` columns to `payments` alongside `fx_snapshot_json`, and use historical snapshots consistently.

4. **Missing Pending Outgoing Balance Reservation (Section 8.6 & 19.5)**:
   - Reference script checked funds only on confirmed payments and approval, without tracking reserved pending outgoing payments in available balance calculations.
   - **Resolution**: Compute `confirmed_balance`, `pending_out_reserved`, and `available_balance = confirmed_balance - pending_out_reserved` per account. Enforce available balance on confirmed outgoing payments (and on approval excluding the payment being approved), while still allowing over-threshold outgoing requests to enter the `PENDING` approval queue (preserving original test behavior where executive rejects/blocks insufficient-balance approval).

5. **Missing Idempotency Protection (Section 19.6)**:
   - Reference script had no idempotency protection for repeated API calls.
   - **Resolution**: Add `idempotency_keys` table and optional `Idempotency-Key` header handling inside the `BEGIN IMMEDIATE` transaction for payment creation/approval/rejection/reversal, account creation, and holding transfers, returning cached response on exact replay and `409 Conflict` on payload mismatch.

6. **Missing Database Integrity Constraints & Indexes (Section 5.5 & 19.8)**:
   - Reference script omitted foreign keys, `UNIQUE` on `voucher_no`, `CHECK` constraints, and query indexes on `payments` and `payment_accounts`, and did not configure SQLite WAL mode or `busy_timeout`.
   - **Resolution**: Enforce `FOREIGN KEY (... ON DELETE RESTRICT)`, `UNIQUE(voucher_no)`, `CHECK` constraints on enums and `amount > 0`, indexes on common filters, `PRAGMA journal_mode=WAL`, and `PRAGMA busy_timeout=5000`.

7. **Missing Payment History Filtering / Search / Detail Endpoint & Filtered CSV Export (Section 7.7 & 18.5)**:
   - Reference script only exposed payments via `/api/finance` (`LIMIT 200`) with no search/filter query parameters, no single-payment detail endpoint, and unfiltered CSV export.
   - **Resolution**: Keep `/api/finance` contract intact; add `GET /api/payments` (with search, status, direction, category, currency, account_id, deal_id, trip_id, supplier_id, date_from, date_to, limit, offset), `GET /api/payments/{pid}`, `GET /api/accounts`, filtered `GET /api/export/payments.csv` (no 200-row cap on exports), and corresponding frontend UI controls.

8. **Audit Hash Chain Missing-Hash Detection Gap (Section 16 & 20.13)**:
   - Reference script filtered `WHERE row_hash IS NOT NULL`, which could miss a `NULL` hash on the tail row or fail to report missing hashes explicitly.
   - **Resolution**: Scan all `audit_logs` in `id` order, track pre-v5 legacy unhashed prefix (`unhashed_legacy_count`), detect and fail verification on any missing hash after chain start (`missing_hash_ids`), validate SHA-256 hex format, and preserve `ok`, `checked`, `broken_at` fields.

9. **Alerts Entity Links & JSON Override Detection (Section 17)**:
   - Reference script did not attach entity type/ID metadata to alerts and used `LIKE '%"override": true%'` string matching.
   - **Resolution**: Attach `entity` and `entity_id`/`entity_ids` to every alert while keeping `severity`, `type`, `message`; parse `details_json` safely for margin override detection.

10. **Safe Default Account Initialization & Migration Tooling (Section 5.2 & 19.7)**:
    - Reference script only checked `SELECT 1 FROM payment_accounts` without tracking initialization state.
    - **Resolution**: Add `schema_migrations` / `schema_meta` tracking, idempotent default account seeding (`ensure_default_accounts`), and a dedicated standalone migration script (`migrate_v4_3_to_v5_0.py`) with automatic pre-migration backup and verification.

---

## 4. Target v5.0 Implementation Map

- `arkanos_energy_os_v5_0.py`: Complete upgraded ARKANOS ENERGY OS v5.0-ENTERPRISE application
- `migrate_v4_3_to_v5_0.py`: Safe, backup-first v4.3 → v5.0 SQLite migration utility
- `test_arkanos_v5_0.py`: Comprehensive test suite covering all 15 categories in Section 20
- `requirements.txt`: Python dependencies
- `.env.example`: Complete documented environment variable configuration template
- `docs/`: Full engineering, API, database, architecture, migration, security, test, completeness matrix, known issues, and deployment/backup documentation
