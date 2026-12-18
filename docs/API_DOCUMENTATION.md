# ARKANOS ENERGY OS v5.0-ENTERPRISE — API Documentation

Base URL (local default): `http://127.0.0.1:8000`
Application Version: `5.0-ENTERPRISE`

## Authentication, CSRF & Idempotency

- **Authentication**: Cookie `arkanos_energy_session` (HttpOnly, SameSite=Strict, Secure when `ARKANOS_COOKIE_SECURE=1`) or `Authorization: Bearer <token>`.
- **CSRF Header**: All `POST`, `PUT`, `PATCH`, and `DELETE` requests (except `/webhook/*`) MUST include header:
  - `X-Requested-With: arkanos`
- **Idempotency Header (Optional, Recommended for Financial Mutations)**:
  - `Idempotency-Key: <unique-client-uuid>` (max 128 chars)
  - Supported on: `POST /api/payments`, `POST /api/payments/{pid}/approve`, `POST /api/payments/{pid}/reject`, `POST /api/payments/{pid}/reverse`, `POST /api/accounts`, `POST /api/holding/transfer`.
  - Exact replay returns original response with header `X-Idempotent-Replay: true`.
  - Reusing the same key with a different payload/endpoint/user returns `409 Conflict`.

## Roles

| Role | Scope |
|---|---|
| `holding_ceo` | Full operational, financial, account management, approval, rejection, reversal, FX, backup, audit verification, holding transfer |
| `accountant` | View finance dashboard, payment accounts, payment history, receivables, cash flow; create payments (over-threshold -> `PENDING`); print vouchers/statements; export `payments.csv`; read-only deals/trips/suppliers |
| `broker` | Manage suppliers & deals (no direct payment edits), view FCO & customer statements, export `deals.csv`, non-financial trip visibility |
| `dispatcher` | Manage trucks, trips, deliveries, cancellations, maintenance, waybills, export `trips.csv` |

---

## 1. Authentication & System Endpoints

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/health` | Public (read-only) | Liveness & DB readiness check (`status`, `service`, `version`, `schema_version`, `db`) — exposes no secrets |
| `POST` | `/api/auth/login` | Public | Authenticates user, sets session cookie, rate-limited (5 attempts / 300s), logs `LOGIN_FAILED` on failure |
| `POST` | `/api/auth/logout` | Any | Invalidates session cookie |
| `GET` | `/api/auth/me` | Authenticated | Returns `{id, username, role}` |
| `POST` | `/api/auth/change-password` | Authenticated | Verifies old password, sets new password (min 10 chars), revokes other sessions |
| `POST` | `/api/system/backup` | `holding_ceo` | Creates online SQLite backup via `sqlite3.backup()`, audit-logged |

---

## 2. Payment Accounts Endpoints (v5.0)

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/accounts` | `holding_ceo`, `accountant` | Lists accounts with `balance` (confirmed), `pending_out_reserved`, `available_balance`, `masked_account_ref`. Query params: `active_only`, `currency`, `account_type` |
| `POST` | `/api/accounts` | `holding_ceo` | Creates a payment account (`CASH`, `BANK`, `MOBILE_WALLET`, `LC_FACILITY`; `USD`, `SAR`, `AED`, `SDG`). Enforces `account_ref` max 6 digits (last 4 digits only) |
| `POST` | `/api/accounts/{account_id}/toggle` | `holding_ceo` | Activates or deactivates an account without deleting history |

---

## 3. Payment Management, Approval & Reversal Endpoints (v5.0)

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/payments` | `holding_ceo`, `accountant` | Paginated & filtered payment history. Params: `q`, `status`, `direction`, `category`, `currency`, `account_id`, `deal_id`, `trip_id`, `supplier_id`, `date_from`, `date_to`, `limit` (default `200`, max `1000`), `offset` (default `0`). Returns `{payments, total, limit, offset}` |
| `GET` | `/api/payments/{pid}` | `holding_ceo`, `accountant` | Full payment detail including account info, masked reference, FX snapshot metadata, and linked reversal entry |
| `POST` | `/api/payments` | `holding_ceo`, `accountant` | Creates payment (`RV-xxxxxx` for `IN`, `PV-xxxxxx` for `OUT`). Validates direction/category, entity linkage, active account, currency match, method/type compatibility, deal/trip collectible caps, available balance (with pending reservation), and approval threshold (`ARKANOS_APPROVAL_THRESHOLD_USD`, default `5000` USD) |
| `POST` | `/api/payments/{pid}/approve` | `holding_ceo` | Approves `PENDING` payment. Enforces Segregation of Duties (`created_by != approver`), active account, confirmed balance, and deal/trip cap inside `BEGIN IMMEDIATE` |
| `POST` | `/api/payments/{pid}/reject` | `holding_ceo` | Rejects `PENDING` payment with optional reason (`{reason}`). Preserves original record, releases pending reservation |
| `POST` | `/api/payments/{pid}/reverse` | `holding_ceo` | Reverses `CONFIRMED` non-reversal payment (`{reason}`, min 3 chars). Marks original `REVERSED`, inserts independent counter-entry `REV-xxxxxx` (`CONFIRMED`, opposite direction), prevents overdraft on `IN` reversal, recalculates linked deal/trip |

---

## 4. Finance Dashboard, Audit Verification & Alerts Endpoints (v5.0)

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/finance?display=USD` | `holding_ceo`, `accountant` | Full finance dashboard payload: `display`, `accounts` (with confirmed/reserved/available balances), `payments` (up to `PAGE_LIMIT=200`), `total_payments_count`, `balances`, `balances_total`, `receivables` (with `due_date`, `due_date_source`, `age_days`, `days_past_due`, `bucket`, `overdue`), `receivables_by_cur`, `receivables_total`, `cashflow` (monthly `in`/`out`/`net` per currency), `pending_count`, `approval_threshold_usd`, `summary` |
| `GET` | `/api/audit/verify` | `holding_ceo` | Verifies SHA-256 hash chain across `audit_logs`. Returns `{ok, checked, total_rows, broken_at, unhashed_legacy_count, missing_hash_ids, reason}` |
| `GET` | `/api/alerts` | Authenticated (role-scoped) | Evaluates all 9 real-time alert rules (Pending Payments, Excessive Trip Loss, Delayed Transit >72h, Maintenance Due, Overdue Receivables >30d/due_date, Deal Margin Override 7d, Reversed Payments 7d, Failed Logins >=3 in 24h, Missing FX Rates). Each alert includes `severity`, `type`, `message`, `entity`, `entity_id` |

---

## 5. Financial & Operational Documents + Exports

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/docs/voucher/{pid}` | `holding_ceo`, `accountant` | Printable HTML Receipt Voucher (`RV`), Payment Voucher (`PV`), or Reversal Voucher (`REV`); clearly marks non-confirmed statuses |
| `GET` | `/api/docs/statement?client=...` | `holding_ceo`, `accountant`, `broker` | Printable Customer Statement with deals, due dates, confirmed payments, separated non-confirmed notices, and remaining balances per currency |
| `GET` | `/api/docs/waybill/{trip_id}` | `holding_ceo`, `dispatcher` | Printable HTML Waybill (v4.3 preserved) |
| `GET` | `/api/docs/fco/{deal_id}` | `holding_ceo`, `broker` | Printable HTML FCO Offer (v4.3 preserved) |
| `GET` | `/api/export/{report}.csv` | Role-scoped | CSV exports with Excel formula-injection neutralization (`csv_safe`). Reports: `trips` (`holding_ceo`, `dispatcher`), `deals` (`holding_ceo`, `broker`), `payments` (`holding_ceo`, `accountant` — supports all payment filters, exports ALL matching rows without 200-row cap), `audit` (`holding_ceo`) |

---

## 6. Operational Endpoints (v4.3 Preserved)

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/dashboard-data?display=USD` | Authenticated (role-scoped) | Operational KPIs, deals, trips, suppliers, trucks, holding transfers, audit logs, WhatsApp leads, FX rates |
| `POST` | `/api/suppliers` | `holding_ceo`, `broker` | Create supplier |
| `POST` | `/api/deals` | `holding_ceo`, `broker` | Create & qualify deal (supports optional `due_date`; blocks `paid_amount > 0` or `settlement_status != 'PENDING'`) |
| `PATCH` | `/api/deals/{deal_id}` | `holding_ceo`, `broker` | Update `docs_stage` and/or `due_date` (blocks direct `paid_amount` / `settlement_status` edits) |
| `POST` | `/api/trucks` | `holding_ceo`, `dispatcher` | Register truck |
| `POST` | `/api/trips` | `holding_ceo`, `dispatcher` | Create trip (blocks `payment_collected > 0`) |
| `POST` | `/api/trips/{trip_id}/deliver` | `holding_ceo`, `dispatcher` | Confirm delivery, compute loss, increment truck operating hours (blocks manual `payment_collected`) |
| `POST` | `/api/trips/{trip_id}/cancel` | `holding_ceo`, `dispatcher` | Cancel `IN_TRANSIT` trip |
| `POST` | `/api/maintenance` | `holding_ceo`, `dispatcher` | Record maintenance log; resets `last_service_hours` on `OIL_CHANGE` |
| `POST` | `/api/holding/transfer` | `holding_ceo` | Record holding transfer (`GOLD_RESERVE`, `WORKING_CAPITAL`, `EXPANSION`) |
| `GET` / `POST` | `/api/fx` | Read: all; Write: `holding_ceo` | Retrieve or update FX rates (`per_usd`; `USD` fixed at `1.0`) |
| `POST` | `/webhook/whatsapp` | `X-Webhook-Secret` | Receive & classify WhatsApp leads (`VESSEL`, `TRANSPORT`, `OTHER`) |
