# ARKANOS ENERGY OS v5.0-ENTERPRISE
## Master Financial Engine Engineering, Architecture & Integrity Report (12-Part Deliverable)

**Organization:** ARKANOS HOLDING  
**Platform:** ARKANOS ENERGY OS `v5.0-ENTERPRISE`  
**Release Date:** 2026-12-18  
**Core Source Modules:** [accounting_gl.py](file:///c:/Users/muzan/Downloads/a/accounting_gl.py) · [arkanos_energy_os_v5_0.py](file:///c:/Users/muzan/Downloads/a/arkanos_energy_os_v5_0.py) · [db_layer.py](file:///c:/Users/muzan/Downloads/a/db_layer.py) · [migrations/003_v5_financial_engine_hardening_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/003_v5_financial_engine_hardening_postgres.sql)  
**Test Evidence:** `test_arkanos_v4_3.py` (**ALL TESTS PASSED**) · **55 / 55 pytest tests PASSED** (`0` failed, `0` skipped across SQLite WAL + **Live PostgreSQL 16** with `migrations/001 + 002 + 003`).

---

## 0. Baseline Audit Classification & Remediation Matrix (Section 17)

| Section | Requirement | Pre-Hardening Baseline Status | Action Taken (Single Unified Engine — Zero Duplication) | Post-Hardening Status |
|---|---|---|---|---|
| **§2** | Decimal Precision & Currency Registry | PARTIALLY IMPLEMENTED | Upgraded Pydantic inputs (`FxIn`, `HoldingTransferIn`, `JournalLineIn`, `BankReconIn`, `AccountIn`) from `float` to `Decimal`; added `symbol` & `display_format` to `CURRENCY_REGISTRY` & `currency_registry` table. | **IMPLEMENTED AND VERIFIED** |
| **§3** | Multi-Currency Engine & FX Snapshots | IMPLEMENTED AND VERIFIED | Extended with cross-currency inter-account transfer conversion (`5900` FX Clearing), conversion fee (`5500`), and immutable FX snapshot metadata. | **IMPLEMENTED AND VERIFIED** |
| **§4** | Multi-Account & Multi-Wallet Management | PARTIALLY IMPLEMENTED | Added `owner_scope`, `gl_account_code`, `allow_negative_balance`, `overdraft_limit_minor`, `opening_balance_policy` to `payment_accounts` + atomic `POST /api/accounts/transfer`. | **IMPLEMENTED AND VERIFIED** |
| **§5** | 4-Balance Architecture (Ledger, Available, Reserved, Pending) | PARTIALLY IMPLEMENTED | Added `gl_journal_lines.payment_account_id`, `account_reservations`, `account_balance_projections`, and authoritative `compute_account_balances()`. | **IMPLEMENTED AND VERIFIED** |
| **§6** | Configurable Negative Balance & Overdraft Policy | PARTIALLY IMPLEMENTED | Replaced hardcoded `LC_FACILITY` bypass with configurable `enforce_account_debit_policy()` honoring `allow_negative_balance`, `overdraft_limit_minor`, active holds, and suspension status. | **IMPLEMENTED AND VERIFIED** |
| **§7** | Controlled Transaction Lifecycle | IMPLEMENTED AND VERIFIED | Preserved `VALID_PAYMENT_TRANSITIONS` + `payment_state_transitions` audit ledger; synced projections atomically on every state transition. | **IMPLEMENTED AND VERIFIED** |
| **§8** | Double-Entry Accounting Enforcement | IMPLEMENTED AND VERIFIED | Preserved immutability triggers & deferred balance trigger on PG16; added `payment_account_id` per-account GL attribution on cash/bank/LC lines. | **IMPLEMENTED AND VERIFIED** |
| **§9** | Automatic Idempotent Settlements | PARTIALLY IMPLEMENTED | Added persistent `financial_settlements` ledger + idempotent `POST /api/finance/settlements` supporting partial/full settlements, fees (`5500`), and FX differences (`5900`). | **IMPLEMENTED AND VERIFIED** |
| **§10** | Account Reconciliation & Discrepancy Detection | PARTIALLY IMPLEMENTED | Added persistent `reconciliation_runs` & `reconciliation_discrepancies` tables + `run_persisted_reconciliation()` detecting `PROJECTION_DRIFT` vs authoritative GL. | **IMPLEMENTED AND VERIFIED** |
| **§11** | Concurrency & Transaction Safety | IMPLEMENTED AND VERIFIED | Verified on live PG16 across simultaneous debits against holds & overdraft caps, and opposing `A->B`/`B->A` transfers using deterministic ascending lock order (`sorted((from_id, to_id))`). | **IMPLEMENTED AND VERIFIED** |
| **§12** | Financial Data Model & PG16 Schema Integrity | PARTIALLY IMPLEMENTED | Delivered idempotent [003_v5_financial_engine_hardening_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/003_v5_financial_engine_hardening_postgres.sql) verified live on PG16 (`ON_ERROR_STOP=1`, idempotent re-run exit `0`). | **IMPLEMENTED AND VERIFIED** |
| **§13** | Balance Reconstruction & Audited Projection Repair | MISSING | Implemented `reconstruct_account_balances_from_gl()` + `POST /api/gl/reconstruct-balances` detecting earliest inconsistent GL entry and repairing ONLY derived projections under audit. | **IMPLEMENTED AND VERIFIED** |
| **§14** | Security & Authorization | IMPLEMENTED AND VERIFIED | Enforced strict RBAC on all 10 new endpoints (`holding_ceo` for policy, transfers, projection repair; `holding_ceo`/`accountant` for balances, holds, settlements, recon runs); swept by `test_ops_01`. | **IMPLEMENTED AND VERIFIED** |

---

## 1. Financial Engine Architecture Report

The ARKANOS Financial Engine follows a **single-ledger authoritative architecture** hosted in [accounting_gl.py](file:///c:/Users/muzan/Downloads/a/accounting_gl.py) and orchestrated transactionally via [arkanos_energy_os_v5_0.py](file:///c:/Users/muzan/Downloads/a/arkanos_energy_os_v5_0.py) and [db_layer.py](file:///c:/Users/muzan/Downloads/a/db_layer.py):
- **Single Source of Accounting Truth:** Posted `gl_journal_entries` + `gl_journal_lines` (immutable via DB triggers on SQLite & PostgreSQL 16, balanced via `DEFERRABLE INITIALLY DEFERRED` constraint trigger `trg_gl_entry_balance_check` on PG16).
- **Per-Account GL Attribution:** Every cash/bank/wallet/LC movement (`payment`, `reversal`, `transfer`, `settlement`) writes `payment_account_id` onto its corresponding Treasury (`1000`) or LC Facility (`2100`) journal line, allowing 100% independent per-account ledger reconstruction directly from `gl_journal_lines`.
- **Derived Projections Only:** `account_balance_projections` is updated atomically inside the same ACID transaction as every mutation, never accepted as authoritative truth, and continuously reconciled against `gl_journal_lines`.
- **Transactional Outbox:** External notifications are decoupled into `financial_outbox` within the same DB commit.

---

## 2. Financial Data Model Documentation

Authoritative vs. Derived entity classification across migrations `001` + `002` + `003`:

| Table | Role | Authoritative vs. Derived | Key Integrity Constraints |
|---|---|---|---|
| `currency_registry` | Reference metadata (8 currencies, `0/2/3` dp, `symbol`, `display_format`) | Reference | `PRIMARY KEY (code)`, `CHECK (minor_units BETWEEN 0 AND 4)` |
| `payment_accounts` | Multi-account/wallet config & overdraft policy (`owner_scope`, `gl_account_code`, `allow_negative_balance`, `overdraft_limit_minor`, `opening_balance_policy`) | Authoritative Config | `CHECK (overdraft_limit_minor >= 0)`, `CHECK (allow_negative_balance IN (0,1))` |
| `gl_journal_entries` / `gl_journal_lines` | Immutable double-entry ledger with `payment_account_id` & functional USD columns | **Authoritative Accounting Truth** | Immutability triggers, deferred balance trigger, `UNIQUE(source_type, source_id, posting_purpose)`, `ON DELETE RESTRICT` |
| `payments` & `payment_state_transitions` | Operational payment lifecycle & transition audit | Authoritative Operational | `CHECK(amount_minor > 0)`, FK to `payment_accounts` & `fx_snapshots` |
| `account_reservations` | Explicit holds (`ACTIVE`, `RELEASED`, `CONSUMED`, `EXPIRED`) | Authoritative Holds | `UNIQUE(reservation_ref)`, `CHECK(amount_minor > 0)` |
| `account_balance_projections` | Materialized 4-balance snapshot per account | **Derived Cache Only** | Reconciled against GL; repairable via `POST /api/gl/reconstruct-balances` |
| `financial_settlements` | Idempotent partial/full obligation settlements | Authoritative Settlement Ledger | `UNIQUE(idempotency_key)`, `UNIQUE(settlement_no)`, `CHECK(remaining_obligation_minor >= 0)` |
| `reconciliation_runs` & `reconciliation_discrepancies` | Persisted 12-category reconciliation audit & discrepancy queue | Audit / Control | FK `reconciliation_id`, severity & resolution status checks |
| `idempotency_keys` | Persistent `PROCESSING -> COMPLETED/FAILED` state machine | Control | `UNIQUE(scope_key)`, canonical request SHA-256 fingerprint |
| `gl_reversal_allocations` | Full & partial reversal allocation tracking | Authoritative Reversal Control | `CHECK(cumulative_reversed_minor <= original_amount_minor)` |
| `gl_fiscal_periods` | Fiscal period open/closed locks (`YYYY-MM`) | Authoritative Period Control | `PRIMARY KEY(period)`, `SELECT ... FOR UPDATE` race protection |

---

## 3. Currency Precision and Rounding Policy

- **Supported Registry (`CURRENCY_REGISTRY`):** `USD` (`$`, 2 dp), `SAR` (`ر.س`, 2 dp), `AED` (`د.إ`, 2 dp), `SDG` (`ج.س`, 2 dp), `EUR` (`€`, 2 dp), `KWD` (`د.ك`, 3 dp), `BHD` (`د.ب`, 3 dp), `JPY` (`¥`, 0 dp).
- **Zero Binary Floating-Point Paths:** All Pydantic financial models (`PaymentIn`, `FxIn`, `AccountIn`, `HoldingTransferIn`, `JournalLineIn`, `BankReconIn`, `AccountPolicyPatchIn`, `AccountReservationIn`, `AccountTransferIn`, `ObligationSettlementIn`) parse directly to Python `Decimal`. All monetary storage uses integer minor units (`BIGINT`) and PostgreSQL `NUMERIC(18,6)` for FX rates.
- **Input Validation (`validate_monetary_amount`):** Rejects `NaN`, `±Infinity`, unsupported currencies, excess decimal precision (`100.123 USD -> 400`), and amounts exceeding `MAX_FINANCIAL_AMOUNT` (`10,000,000,000`).
- **Rounding Policy:** Centralized `ROUND_HALF_UP` applied exclusively at documented accounting boundaries (`convert_currency`, minor-unit quantization); never rounded repeatedly mid-calculation.

---

## 4. Account Balance Calculation Specification

Implemented in `compute_account_balances(conn, account_id)` ([accounting_gl.py](file:///c:/Users/muzan/Downloads/a/accounting_gl.py)) and exposed via `GET /api/accounts/{account_id}/balances`:

1. **Ledger Balance (Authoritative):**
   $$\text{Ledger Balance} = \sum_{\substack{l \in \text{gl\_journal\_lines} \\ e.\text{status}=\text{'POSTED'} \\ l.\text{payment\_account\_id}=A}} (\text{debit\_minor} - \text{credit\_minor})$$
   *(Pending transactions are strictly excluded; pre-003 legacy unattributed rows, if any, are reported transparently in `legacy_unattributed_minor`.)*
2. **Reserved Balance:**
   $$\text{Reserved Balance} = \sum_{\substack{r \in \text{account\_reservations} \\ r.\text{status}=\text{'ACTIVE'}}} r.\text{amount\_minor} + \sum_{\substack{p \in \text{payments} \\ p.\text{direction}=\text{'OUT'},\; p.\text{status}=\text{'PENDING'}}} p.\text{amount\_minor}$$
3. **Pending Balance (Separated):**
   - `pending_in_balance`: `SUM(payments.amount_minor)` where `direction='IN' AND status='PENDING'`.
   - `pending_out_balance`: `SUM(payments.amount_minor)` where `direction='OUT' AND status='PENDING'`.
4. **Available Balance & Overdraft Policy:**
   $$\text{Available Balance} = \text{Ledger Balance} - \text{Reserved Balance}$$
   - If `allow_negative_balance == False`: debit rejected when `Available Balance < debit_amount`.
   - If `allow_negative_balance == True` and `overdraft_limit_minor > 0`: debit rejected when `Available Balance - debit_amount < -overdraft_limit_minor`.
   - If `allow_negative_balance == True` and `overdraft_limit_minor == 0`: open facility (e.g., `LC_FACILITY`).

---

## 5. Transaction Lifecycle Documentation

- **Allowed Transitions (`VALID_PAYMENT_TRANSITIONS`):** `None -> {PENDING, CONFIRMED}`, `PENDING -> {CONFIRMED, REJECTED}`, `CONFIRMED -> {REVERSED}`, `REJECTED -> {}`, `REVERSED -> {}`.
- Every transition is atomically recorded in `payment_state_transitions` (actor, UTC timestamp, business timezone, reason, correlation ID) alongside the GL posting, `account_balance_projections` sync, `audit_logs`, and `financial_outbox` inside a single ACID transaction.
- `PENDING` payments never create GL entries and never inflate Ledger Balance.

---

## 6. Double-Entry Validation Report

- Enforced at both application boundary (`post_journal_entry`) and PostgreSQL 16 database boundary (`trg_gl_entry_balance_check` `DEFERRABLE INITIALLY DEFERRED` constraint trigger + `trg_gl_lines_immutable` + `trg_gl_entries_immutable`).
- Verified invariants: `>= 2` lines (at least 1 debit and 1 credit), `SUM(debit_minor) == SUM(credit_minor) > 0`, `SUM(func_debit_minor) == SUM(func_credit_minor)` in functional `USD`, active & postable COA validation, open fiscal period row lock, and `UNIQUE(source_type, source_id, posting_purpose)`.

---

## 7. Multi-Currency Test Report

- Verified via Hypothesis property tests (`test_p0_01`, `test_p0_02` across all 8 currencies `0/2/3` dp), controlled multi-currency settlement (`test_acc_05`), FX snapshot immutability across `+33.3%` rate shifts (`test_acc_09_3`), and cross-currency inter-account transfer (`test_fe_02`: `$1,000.00 USD -> 3,750.00 SAR @ 3.75` with `$15.00` conversion fee posted cleanly via `5900` FX Clearing and `5500` Fee Expense — zero cross-currency addition, balanced in both transaction & functional USD).

---

## 8. Concurrency Test Report (Live PostgreSQL 16)

| Concurrency Scenario (Live PostgreSQL 16) | Workers | Expected Outcome | Observed Outcome | Status |
|---|---|---|---|---|
| Simultaneous debits against `$500` ledger + `$200` hold + `$300` overdraft cap (`$150` each) | `10` | `4` succeed (`-$100` ledger / `-$300` available), `6` rejected | **`4` OK / `6` REJECTED**, exact `-$300.00` cap | **PASS** |
| Simultaneous opposing `A->B` & `B->A` transfers (`$50` each, deterministic lock ordering) | `8` | All `8` succeed, `0` deadlocks, balances conserved (`$500` / `$1,000`) | **`8/8` OK, `0` deadlocks**, exact `$500` / `$1,000` | **PASS** |
| Simultaneous balance withdrawals without overdraft (`$250` × 12 vs `$1,000`) | `12` | `4` succeed, `8` rejected, `$0.00` final | **`4` OK / `8` REJECTED**, `$0.00` final | **PASS** |
| Concurrent identical `Idempotency-Key` payment race | `10` | `1` committed, `0` duplicates | **`1` committed, `1` payment, `1` GL entry** | **PASS** |
| Concurrent partial reversals (`$300` × 8 vs `$1,000`) | `8` | `3` succeed (`$900`), `5` rejected | **`3` OK / `5` REJECTED**, `$900 <= $1,000` | **PASS** |
| Real `40P01` deadlock detection & bounded retry (`test_p0_06`) | `2` | Deadlock detected & recovered cleanly | **Recovered cleanly, exit `0`** | **PASS** |

---

## 9. Settlement and Reconciliation Report

- **Idempotent Obligation Settlements (`POST /api/finance/settlements`):** Verified partial settlement (`$4,000` w/ `$25` fee -> `$3,975` net cash, `$6,000` remaining), idempotent retry replay (`idempotent_replay: true`, zero duplicate GL), over-settlement rejection (`400`), and final full settlement (`$6,000` w/ `$10` FX loss -> `FULL`, `$0.00` remaining) in `test_fe_02`.
- **Persisted 12-Category Reconciliation (`POST /api/gl/reconciliation-runs`):** Persists immutable `reconciliation_runs` & `reconciliation_discrepancies` rows covering all 10 GL/payment invariants + `PROJECTION_DRIFT` vs authoritative GL + active reservation integrity. Verified both `CLEAN` (`0` discrepancies) and `DISCREPANCIES_FOUND` detection on SQLite and live PostgreSQL 16.

---

## 10. Balance Reconstruction Report

- Verified in `test_fe_02` (SQLite) and `test_fe_03` (Live PostgreSQL 16):
  1. Deliberately corrupted derived `account_balance_projections` (`ledger_balance_minor = 12345` on SQLite / `999` on PG16).
  2. `POST /api/gl/reconciliation-runs` immediately flagged `PROJECTION_DRIFT` with exact expected vs. actual difference.
  3. Dry-run `POST /api/gl/reconstruct-balances` (`repair_projections=false`) computed exact authoritative balance directly from `gl_journal_lines` and reported `earliest_inconsistent_gl_entry_id`.
  4. Controlled repair (`repair_projections=true`, CEO-only) repaired ONLY `account_balance_projections`, proved `gl_journal_entries` row count and immutable lines remained untouched, logged `RECONSTRUCT_BALANCES` in `audit_logs`, and restored subsequent reconciliation runs to `CLEAN`.

---

## 11. Security and Authorization Findings

- All 10 new Financial Engine endpoints enforce deny-by-default authentication (`401` verified across all routes by `test_ops_01`) and strict role boundaries:
  - `holding_ceo` ONLY: `PATCH /api/accounts/{id}/policy`, `POST /api/accounts/transfer`, `POST /api/gl/reconstruct-balances`.
  - `holding_ceo` & `accountant`: `GET /api/accounts/{id}/balances`, `POST /api/accounts/{id}/reservations`, `POST /api/accounts/reservations/{id}/release`, `POST/GET /api/finance/settlements`, `POST/GET /api/gl/reconciliation-runs`.
  - `broker` & `dispatcher` receive `403 Forbidden` on all financial engine endpoints.
- Direct editing of account balances is impossible via any API; only balanced GL postings change Ledger Balance.

---

## 12. Section 15 Acceptance Matrix & Remaining Risks

| # | Section 15 Criterion | Reproducible Automated Test | Verification Backend | Status |
|---|---|---|---|---|
| 1 | Decimal precision | `test_fe_01`, `test_p0_01`, `test_p0_03` | SQLite + Property Tests | **PASS** |
| 2 | Currency rounding | `test_fe_01`, `test_p0_02`, `test_p0_03` | SQLite + Property Tests | **PASS** |
| 3 | Multi-currency conversion | `test_fe_02`, `test_acc_05`, `test_acc_09_3` | SQLite FastAPI | **PASS** |
| 4 | Multiple accounts isolation | `test_fe_01`, `test_fe_02`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 5 | Ledger balance (independent GL) | `test_fe_01`, `test_fe_02`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 6 | Available balance | `test_fe_01`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 7 | Reserved balance lifecycle | `test_fe_01`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 8 | Negative balance / overdraft policy | `test_fe_01`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 9 | Double-entry enforcement | `test_fe_02`, `test_fe_03`, `test_p0_06`, `test_acc_01` | SQLite + **Live PG16** | **PASS** |
| 10 | Concurrent debits & transfers | `test_fe_03`, `test_acc_04`, `test_p0_06` | **Live PG16** | **PASS** |
| 11 | Duplicate requests (idempotency) | `test_fe_02`, `test_acc_02` | SQLite + **Live PG16** | **PASS** |
| 12 | Partial settlement | `test_fe_02`, `test_acc_05` | SQLite FastAPI | **PASS** |
| 13 | Full settlement | `test_fe_02` | SQLite FastAPI | **PASS** |
| 14 | Reversal (full, partial, closed-period) | `test_acc_03`, `test_p0_04`, `test_p0_06` | SQLite + **Live PG16** | **PASS** |
| 15 | Reconciliation discrepancy detection | `test_fe_02`, `test_fe_03`, `test_acc_05` | SQLite + **Live PG16** | **PASS** |
| 16 | Balance reconstruction & repair | `test_fe_02`, `test_fe_03` | SQLite + **Live PG16** | **PASS** |
| 17 | Database recovery (PG16 DR drill) | `test_acc_06` (`pg_dump` -> `DROP DB` -> `pg_restore`) | **Live PG16** | **PASS** |

### Remaining Non-Code Risks / Production Host Prerequisites
1. **Production Host Secrets & TLS:** Managed PostgreSQL 16 (`sslmode=require`), Vault/KMS secret injection (`ARKANOS_ENV=production`, `ARKANOS_DATABASE_URL`, `ARKANOS_BACKUP_KEY`, `ARKANOS_AUDIT_SIGNING_KEY`), and reverse proxy HTTPS termination must be provisioned by operations on the target host.
2. **Legacy Pre-v5.0.3 SQLite Rows:** Databases upgraded from pre-v5.0.3 without `gl_journal_lines.payment_account_id` are seamlessly supported via `legacy_unattributed_minor` fallback until historical lines are optionally backfilled during a maintenance window.
