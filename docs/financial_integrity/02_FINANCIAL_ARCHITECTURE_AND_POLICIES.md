# ARKANOS ENERGY OS v5.0-ENTERPRISE
# P0 Financial Integrity — Architecture, Posting Rules, Precision, Idempotency, Concurrency & Reversal Specifications

**Authoritative Modules:** [`accounting_gl.py`](../../accounting_gl.py), [`db_layer.py`](../../db_layer.py), [`arkanos_energy_os_v5_0.py`](../../arkanos_energy_os_v5_0.py), [`migrations/001_v5_enterprise_postgres.sql`](../../migrations/001_v5_enterprise_postgres.sql), [`migrations/002_v5_p0_financial_integrity_postgres.sql`](../../migrations/002_v5_p0_financial_integrity_postgres.sql)

---

## 1. Currency Precision & Rounding Policy

### 1.1 Centralized Currency Metadata Registry (`currency_registry` / `CURRENCY_REGISTRY`)
Binary floating-point arithmetic is eliminated from all financial paths (`Decimal` + integer minor units + PostgreSQL `NUMERIC(18,6)` / `BIGINT`). Minor-unit precision is **never** assumed to be 2 decimal places:

| ISO Code | Minor Units | Scale Factor | Supported | Rounding Policy | Functional Eligible | Operational Payment Currency |
|---|---:|---:|:---:|---|:---:|:---:|
| `USD` | `2` | `100` | Yes | `ROUND_HALF_UP` | **Yes (Primary)** | Yes |
| `SAR` | `2` | `100` | Yes | `ROUND_HALF_UP` | No | Yes |
| `AED` | `2` | `100` | Yes | `ROUND_HALF_UP` | No | Yes |
| `SDG` | `2` | `100` | Yes | `ROUND_HALF_UP` | No | Yes |
| `EUR` | `2` | `100` | Yes | `ROUND_HALF_UP` | Yes | GL/FX |
| `KWD` | `3` | `1000` | Yes | `ROUND_HALF_UP` | No | GL/FX |
| `BHD` | `3` | `1000` | Yes | `ROUND_HALF_UP` | No | GL/FX |
| `JPY` | `0` | `1` | Yes | `ROUND_HALF_UP` | No | GL/FX |

### 1.2 Precision Boundaries & Strict Validation (`validate_monetary_amount`)
1. **Input precision:** Parsed via `Decimal` only; rejects `None`, `bool`, `NaN`, `±Infinity`, non-numeric strings, unsupported currencies, negative/zero amounts, amounts exceeding `ARKANOS_MAX_FINANCIAL_AMOUNT` (default `10,000,000,000`), and **excess decimal places** (`> minor_units`, e.g., `10.123 USD`, `10.5 JPY`, `10.1234 KWD`). Invalid values are **never** silently coerced to zero.
2. **Internal calculation precision:** Full Python 28-digit `Decimal` intermediate precision; FX rates stored at `NUMERIC(18,6)` (`6` dp).
3. **Storage & Posting precision:** Integer minor units (`BIGINT`) scaled by `10 ** minor_units` plus `NUMERIC(18,2)` / `NUMERIC(18,6)` columns in PostgreSQL.
4. **Rounding boundary:** Rounded **only once** at the target posting currency's minor-unit boundary using `ROUND_HALF_UP`. Chained intermediate rounding is prohibited.
5. **Immutable FX Conversion Provenance:** Every conversion via `convert_currency()` preserves `original_amount`, `original_currency`, `converted_amount`, `target_currency`, `applied_rate`, `rate_source`, `rate_timestamp`, `fx_snapshot_id`, `rounding_policy`, and `calculation_ref`. Historical transactions are never recalculated with newer FX rates.

---

## 2. Double-Entry Accounting & Financial Posting Rules

### 2.1 Event Financial Recognition Matrix

| Business Event | Recognized Financially? | Operational State | GL Journal Entry Posted |
|---|:---:|---|---|
| Deal / Trip / Supplier creation | Operational only | `NEW` / `IN_TRANSIT` | None |
| Payment created above USD threshold by non-CEO | Pending approval | `PENDING` | **None** (funds reserved only; no GL posting) |
| Payment rejected by CEO | Rejected | `REJECTED` | **None** (reservation released) |
| Payment auto-confirmed or CEO-approved | **Yes (POSTED)** | `CONFIRMED` | Balanced JE (`posting_purpose = 'PAYMENT_POSTING'`) |
| Full payment reversal | **Yes (POSTED)** | Orig=`REVERSED`, Counter=`CONFIRMED` | Opposite balanced JE (`posting_purpose = 'FULL_REVERSAL'`) + `gl_reversal_allocations` |
| Partial payment reversal | **Yes (POSTED)** | Orig=`CONFIRMED` (until remaining=0), Counter=`CONFIRMED` | Proportional opposite balanced JE (`posting_purpose = 'PARTIAL_REVERSAL'`) + `gl_reversal_allocations` |
| Authorized Manual GL Journal (CEO) | **Yes (POSTED)** | `POSTED` | Balanced JE (`posting_purpose = 'MANUAL_POSTING'`) |

### 2.2 Category → GL Account Mapping & Multi-Currency Functional Accounting
- **Treasury Leg:** `1000` (Cash & Bank Treasury) for `CASH`/`BANK`/`MOBILE_WALLET`; `2100` (LC/SBLC Facility Payable) for `LC_FACILITY`.
- **Counter Leg:** `DEAL_RECEIPT → 1100`, `FREIGHT_RECEIPT → 4100`, `SUPPLIER_PAYMENT → 5000`, `FUEL → 5100`, `DRIVER_ALLOWANCE → 5200`, `MAINTENANCE → 5300`, `SALARY → 5400`, `OTHER_EXPENSE → 5500`, FX/rounding variance → `5900`.
- **Dual-Currency Balance Invariants (Enforced in Python AND PostgreSQL Deferred Trigger `trg_gl_entry_balance_check`):**
  - Transaction currency: `SUM(debit_minor) == SUM(credit_minor) > 0`
  - Functional currency (`USD`): `SUM(func_debit_minor) == SUM(func_credit_minor)`
  - Structural: `≥ 1` debit line, `≥ 1` credit line, all accounts `is_active = 1 AND is_postable = 1`, fiscal period `OPEN`.
- **Scoped Source-Event Deduplication:** Unique index `ux_gl_source_purpose` on `(source_type, source_id, posting_purpose)` prevents duplicate journal postings from retries, worker restarts, or concurrent workers while permitting distinct adjustment/partial-reversal purposes.
- **Database-Enforced Immutability:** Triggers `trg_gl_lines_immutable` and `trg_gl_entries_immutable` (on both PostgreSQL 16 and SQLite) abort any `UPDATE` or `DELETE` of posted journal lines or journal header financial fields.

---

## 3. Atomic Transaction Boundaries & Transactional Outbox

Every financially recognized mutation (`POST /api/payments`, `/approve`, `/reject`, `/reverse`) executes inside **ONE single ACID database transaction**:
1. Idempotency key reservation (`PROCESSING`)
2. Row locks (`SELECT ... FOR UPDATE` on PG / `BEGIN IMMEDIATE` on SQLite)
3. Business rule & fund/receivable validation
4. Operational table mutation (`payments`, `payment_state_transitions`, `deals`/`trips`)
5. Double-entry GL posting (`gl_journal_entries`, `gl_journal_lines`, `gl_reversal_allocations`)
6. Internal financial audit record (`audit_logs` SHA-256 hash chain)
7. Durable outbox persistence (`financial_outbox` with `status = 'PENDING'`)
8. Idempotency outcome completion (`COMPLETED`)

If **any** step fails, the entire transaction rolls back cleanly. External notifications (ntfy, SSE push) execute strictly **after** database commit (decoupled from DB atomicity).

---

## 4. Persistent Idempotency State Machine & Crash Recovery

- **Scoped Key:** `scope_key = "{user_id}:{operation_type}:{idempotency_key}"` with DB unique constraint (`ux_idem_scope_key`).
- **Canonical Request Fingerprint:** Deterministic SHA-256 over normalized business payload (strips transport noise and sensitive keys such as passwords/tokens/TOTP codes; normalizes `Decimal` representation).
- **States:** `PROCESSING` → `COMPLETED` | `FAILED`.
- **Execution Guarantees:**
  - First request: atomic `INSERT ... ON CONFLICT DO NOTHING` reserves `PROCESSING` with `lease_owner` and `lease_expires_at_utc`.
  - Identical retry (`COMPLETED` & unexpired & same authorized caller): returns stored response with `X-Idempotent-Replay: true` without re-executing.
  - Same key + different payload OR different actor: rejected with HTTP `409 Conflict` (zero cross-user leakage).
  - Concurrent duplicate while `PROCESSING` lease active: rejected with HTTP `409 Conflict` (single execution guaranteed).
  - **Crash Recovery & Uncertain Commit Resolution:** If a worker crashes leaving an expired `PROCESSING` lease, `reserve_idempotency_key()` invokes `uncertain_commit_lookup(conn, key)` **before** permitting re-execution. If the original transaction committed, the record transitions to `COMPLETED` and replays the original result; only if verified uncommitted is the lease reclaimed.

---

## 5. Concurrency Control Strategy

| Financial Operation | Locking / Concurrency Mechanism | Deadlock / Retry Handling |
|---|---|---|
| Payment creation & balance check | PostgreSQL `SELECT ... FOR UPDATE` on `payment_accounts`, `deals`/`trips`; SQLite `BEGIN IMMEDIATE` | `run_with_deadlock_retry()` handles PG `40P01` / `40001` & SQLite busy lock |
| Payment approval / rejection | Row lock (`SELECT ... FOR UPDATE`) on `payments` + atomic `WHERE status = 'PENDING'` conditional update (`rowcount == 1`) | Prevents double approval/rejection under concurrent executives |
| Full & partial reversals | Row lock on original `payments` row + `payment_accounts` row + atomic `gl_reversal_allocations` cumulative check | `CHECK (cumulative_reversed_minor <= original_amount_minor)` prevents over-reversal |
| Fiscal period closure vs posting | Row lock (`SELECT ... FOR UPDATE`) on `gl_fiscal_periods(period)` in both `assert_period_open()` and period close | Strictly serializes postings and period close |
| Webhook deduplication | Atomic `INSERT ... ON CONFLICT DO NOTHING` on `webhook_nonces(nonce)` checking `rowcount == 1` | Exactly-once acceptance under simultaneous duplicate webhooks |

---

## 6. Reversal Accounting Specification (Full, Partial & Closed-Period)

- **Original Record Preservation:** Original `payments` row and original `gl_journal_entries` / `gl_journal_lines` rows are **never deleted or financially edited**.
- **Full Reversal:** Posts an opposite-side balanced `REV-` payment and `FULL_REVERSAL` GL entry with identical currency, functional USD amount, and frozen FX context. Original payment transitions to `REVERSED`.
- **Partial Reversal:** Accepts optional `amount` (`0 < amount <= remaining_reversible`). Tracks `original_amount_minor`, `reversal_amount_minor`, `cumulative_reversed_minor`, and `remaining_reversible_minor` in `gl_reversal_allocations` with DB-enforced `cumulative_reversed_minor <= original_amount_minor`. Original payment stays `CONFIRMED` (netting partial reversals in account balances and deal/trip collections) until `remaining_reversible_minor == 0`, at which point it transitions to `REVERSED`.
- **Closed Fiscal Period Reversal:** A closed fiscal period is **never** reopened or modified. When the original payment's period is `CLOSED`, the executive supplies an authorized `posting_date` in an `OPEN` fiscal period. The reversal posts to the open period while preserving `original_posting_date` and referencing `original_entry_id` in `gl_reversal_allocations`.
