# ARKANOS ENERGY OS v5.0-ENTERPRISE — Database Documentation

## Engine & Connection Settings

- **Database**: SQLite 3
- **PRAGMAs enforced**:
  - `PRAGMA foreign_keys = ON;` (on every connection)
  - `PRAGMA journal_mode = WAL;` (Write-Ahead Logging for improved concurrency)
  - `PRAGMA busy_timeout = 5000;` (5s lock wait before timeout)
- **Write Serialization**: All financial state transitions (`add_payment`, `approve_payment`, `reject_payment`, `reverse_payment`, `add_account`, `toggle_account`, `transfer_holding`, `log_audit`) execute inside `BEGIN IMMEDIATE` atomic transactions.

---

## Financial Precision & Representation

- All backend monetary calculations use Python `decimal.Decimal` with `ROUND_HALF_UP` to 2 decimal places (`0.01`) for currency amounts and 6 decimal places (`0.000001`) for FX ratios.
- In `payments`, every transaction stores exact integer minor units (`amount_minor INTEGER NOT NULL CHECK(amount_minor > 0)`, representing cents/halalas/fils = `Decimal * 100`) alongside `amount REAL` for backward compatibility.
- All ledger balances, pending outgoing reservations, available balances, deal/trip recalculations, and monthly cash flow sums aggregate `amount_minor` integers and convert via `Decimal`.

---

## v5.0 New & Modified Tables

### 1. `payment_accounts` (NEW)

| Column | Type & Constraints | Description |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Account ID |
| `name` | `TEXT NOT NULL CHECK(length(trim(name)) >= 2)` | Account display name |
| `type` | `TEXT NOT NULL CHECK(type IN ('CASH','BANK','MOBILE_WALLET','LC_FACILITY'))` | Account type |
| `currency` | `TEXT NOT NULL CHECK(currency IN ('USD','SAR','AED','SDG'))` | Account currency |
| `bank_name` | `TEXT NOT NULL DEFAULT ''` | Bank / institution name |
| `account_ref` | `TEXT NOT NULL DEFAULT ''` | Short suffix (max 6 digits; API prompts last 4 digits only) |
| `is_active` | `INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1))` | Active flag; inactive accounts cannot be used for new payments or approvals |
| `created_at` | `TEXT NOT NULL` | Creation timestamp (`YYYY-MM-DD HH:MM`) |
| `system_code` | `TEXT UNIQUE` | Optional system identifier for default seeded accounts (`DEFAULT_CASH_USD`, etc.) |

**Default Account Initialization**:
When `schema_meta['default_accounts_initialized']` is not set and `payment_accounts` is empty (or missing default currency cash accounts on first v5 migration), 4 default `CASH` accounts (`USD`, `SAR`, `AED`, `SDG`) are created once and `default_accounts_initialized = '1'` is persisted so restarts never duplicate or overwrite manually configured accounts.

### 2. `payments` (NEW)

| Column | Type & Constraints | Description |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Unique payment ID |
| `voucher_no` | `TEXT UNIQUE` | Auto-generated `RV-000001` (receipt), `PV-000001` (payment), `REV-000001` (reversal counter-entry) |
| `direction` | `TEXT NOT NULL CHECK(direction IN ('IN','OUT'))` | Cash movement direction |
| `category` | `TEXT NOT NULL CHECK(category IN ('DEAL_RECEIPT','FREIGHT_RECEIPT','SUPPLIER_PAYMENT','FUEL','DRIVER_ALLOWANCE','MAINTENANCE','SALARY','OTHER_EXPENSE'))` | Financial category |
| `amount` | `REAL NOT NULL CHECK(amount > 0)` | Backward-compatible decimal value |
| `amount_minor` | `INTEGER NOT NULL CHECK(amount_minor > 0)` | Exact minor units (`amount * 100`) |
| `currency` | `TEXT NOT NULL CHECK(currency IN ('USD','SAR','AED','SDG'))` | Must match `payment_accounts.currency` |
| `method` | `TEXT NOT NULL CHECK(method IN ('CASH','BANK_TRANSFER','MOBILE_WALLET','CHEQUE','LC','SBLC'))` | Payment channel |
| `account_id` | `INTEGER NOT NULL REFERENCES payment_accounts(id) ON DELETE RESTRICT` | Target payment account |
| `deal_id` | `INTEGER REFERENCES deals(id) ON DELETE RESTRICT` | Linked deal (`DEAL_RECEIPT` only) |
| `trip_id` | `INTEGER REFERENCES trips(id) ON DELETE RESTRICT` | Linked trip (`FREIGHT_RECEIPT` only) |
| `supplier_id` | `INTEGER REFERENCES suppliers(id) ON DELETE RESTRICT` | Linked supplier (required for `SUPPLIER_PAYMENT`) |
| `counterparty` | `TEXT NOT NULL DEFAULT ''` | Payer / payee name |
| `reference` | `TEXT NOT NULL DEFAULT ''` | External bank/receipt reference |
| `note` | `TEXT NOT NULL DEFAULT ''` | Free-text note |
| `status` | `TEXT NOT NULL CHECK(status IN ('PENDING','CONFIRMED','REJECTED','REVERSED'))` | Workflow status |
| `created_by` | `TEXT NOT NULL` | Creator username |
| `created_at` | `TEXT NOT NULL` | Creation timestamp (`YYYY-MM-DD HH:MM`) |
| `approved_by` | `TEXT` | Approver username (`AUTO` or executive username) |
| `approved_at` | `TEXT` | Approval timestamp |
| `decided_by` | `TEXT` | Rejecting/reversing executive username |
| `decided_at` | `TEXT` | Decision timestamp |
| `decision_note` | `TEXT` | Rejection or reversal reason |
| `reversal_of` | `INTEGER REFERENCES payments(id) ON DELETE RESTRICT` | Original payment ID if this row is a reversal counter-entry (unique partial index prevents duplicate reversals) |
| `fx_snapshot_json` | `TEXT` | Full JSON snapshot of FX rates + metadata at transaction time |
| `fx_rate_used` | `TEXT` | Exact `per_usd` Decimal string used at transaction time |
| `fx_rate_source` | `TEXT` | Rate source (`updated_by`) |
| `fx_effective_at` | `TEXT` | Effective timestamp (`fx_rates.updated_at`) |
| `usd_equivalent_minor` | `INTEGER` | Frozen USD equivalent in minor units at transaction time |

### 3. `idempotency_keys` (NEW)

| Column | Type & Constraints | Description |
|---|---|---|
| `idempotency_key` | `TEXT PRIMARY KEY` | Client-supplied `Idempotency-Key` |
| `user_id` | `INTEGER NOT NULL` | Authenticated user ID |
| `endpoint` | `TEXT NOT NULL` | Route identifier (e.g., `POST:/api/payments`) |
| `request_hash` | `TEXT NOT NULL` | SHA-256 of canonical request JSON |
| `status_code` | `INTEGER NOT NULL` | Cached HTTP status code |
| `response_json` | `TEXT NOT NULL` | Cached JSON response body |
| `created_at` | `TEXT NOT NULL` | Timestamp |

### 4. `schema_meta` (NEW)

Stores migration state (`schema_version = 5.0.0`, `default_accounts_initialized = 1`).

### 5. Modified Existing v4.3 Tables

- `deals`: Added `due_date TEXT` (nullable ISO `YYYY-MM-DD` contractual due date).
- `audit_logs`: Added `prev_hash TEXT` and `row_hash TEXT` for SHA-256 chaining.
- `maintenance_logs`: Preserves `currency TEXT NOT NULL DEFAULT 'USD'`.

### 6. Preserved Unchanged v4.3 Tables

`users`, `suppliers`, `trucks`, `trips`, `holding_transfers`, `whatsapp_leads`, `fx_rates`.

---

## Indexes

- `ux_payments_voucher_no` (`UNIQUE` on `payments(voucher_no) WHERE voucher_no IS NOT NULL`)
- `ux_payments_reversal_of` (`UNIQUE` on `payments(reversal_of) WHERE reversal_of IS NOT NULL`)
- `ux_payment_accounts_system_code` (`UNIQUE` on `payment_accounts(system_code) WHERE system_code IS NOT NULL`)
- `ix_payments_account_status` (`payments(account_id, status)`)
- `ix_payments_deal_id`, `ix_payments_trip_id`, `ix_payments_supplier_id`, `ix_payments_status`, `ix_payments_created_at`
- `ix_audit_logs_action_created`, `ix_idempotency_created`
