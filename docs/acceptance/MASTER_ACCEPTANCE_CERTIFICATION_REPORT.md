# ARKANOS ENERGY OS v5.0-ENTERPRISE
## Master Real-World Acceptance Testing & Financial Integrity Certification Report

**Organization:** ARKANOS HOLDING  
**Platform:** ARKANOS ENERGY OS `v5.0-ENTERPRISE`  
**Certification Date:** 2026-12-18  
**Test Infrastructure:** Isolated SQLite WAL (FastAPI Integration) + Live **PostgreSQL 16** (`postgres:16-alpine` with `migrations/001` & `migrations/002`, `ON_ERROR_STOP=1`) + Live Browser UAT (`http://127.0.0.1:8099/`, Desktop `1280×800`, Tablet `768×1024`, Mobile `390×844`)  
**Verification Standard:** Zero circular verification — all balances, receivables, trial balances, cash flows, and reversals were **independently recomputed via direct SQL queries and Python `Decimal`** outside application balance helpers.

---

## 1. Executive Test Execution Summary

| Suite / Verification Layer | Scope | Command Executed | Executed / Passed | Exit Code | Status |
|---|---|---|---|---|---|
| **Master Acceptance Suite** (`tests/acceptance/`) | All 8 Mandatory Scenarios (`ACC-01`..`ACC-08`) + Section 11 (`ACC-09.1`..`ACC-09.4`) across SQLite & **Live PostgreSQL 16** | `python -m pytest -v tests/acceptance/` | **15 / 15** (`0` skipped) | `0` | **PASS** |
| **Live Browser E2E & UX QA** (Scenario `ACC-11.5`) | Role-based multi-module UI (`ceo` & `accountant`), Deal -> Payment -> Approval -> GL -> AI -> Audit -> Reversal -> Reload + Responsive (`1280`, `768`, `390`) | Live `uvicorn` on `127.0.0.1:8099` | **All 4 stages, 0 JS/HTTP errors** | `0` | **PASS** |
| **v4.3 Preservation Baseline** (`test_arkanos_v4_3.py`) | Backward compatibility of all v4.3 operational workflows | `python test_arkanos_v4_3.py` | **ALL TESTS PASSED** | `0` | **PASS** |
| **v5.0 Financial Core** (`test_arkanos_v5_0.py`) | Accounts, payments, approvals, FX, reversals, alerts, migration | `python -m pytest -v test_arkanos_v5_0.py` | **17 / 17** | `0` | **PASS** |
| **Enterprise Security & Data** (`test_arkanos_enterprise.py`) | Sessions, RBAC, MFA, checkpoints, fraud anomalies, SSE, AI, GL | `python -m pytest -v test_arkanos_enterprise.py` | **9 / 9** | `0` | **PASS** |
| **P0 Financial Integrity** (`test_financial_integrity_p0.py`) | Hypothesis property tests, failure injection, **Live PG16** triggers & 10 concurrency scenarios + real `40P01` deadlock recovery | `python -m pytest -v test_financial_integrity_p0.py` | **6 / 6** | `0` | **PASS** |
| **Operational Excellence** (`test_operational_excellence.py`) | 67-route auth sweep, OpenAPI 3.1.0, liveness/readiness/503, 500 handler, N+1 batch parity, secret hygiene | `python -m pytest -v test_operational_excellence.py` | **5 / 5** | `0` | **PASS** |
| **Dependency Audit** (`pip-audit`) | Full Python supply-chain CVE scan | `pip-audit -r requirements.txt` | **0 known vulnerabilities** | `0` | **PASS** |

**Total Automated Suite Result:** **`52 / 52` pytest tests + `v4.3` baseline + Live Browser E2E UAT — 100% PASS (`0` failed, `0` skipped).**

---

## 2. Defect Discovered & Remediated During Real-World Acceptance Testing

| Defect ID | Severity | Discovery Scenario | Root Cause | Remediation Applied | Retest Verification |
|---|---|---|---|---|---|
| **DEF-ACC-01** | **HIGH (Security)** | `ACC-07` (`test_acc_07_audit_tamper_detection_all_attack_vectors`, Attack D) | `verify_external_checkpoints()` in `security_engine.py` only validated the external file (`ARKANOS_AUDIT_CHECKPOINT_FILE`) when configured, and did not verify HMAC signatures or anchor hashes inside the `audit_checkpoints` DB table when no external file was configured — allowing DB-level tampering of `audit_checkpoints.hmac_signature` to go undetected in single-node deployments. | Hardened `verify_external_checkpoints()` in [security_engine.py](file:///c:/Users/muzan/Downloads/a/security_engine.py) to cryptographically verify **both** the external append-only checkpoint file (first, when configured) **and** every row in `audit_checkpoints` (HMAC-SHA256 recomputation + `audit_logs.row_hash` cross-check). | Both `test_acc_07_audit_tamper_detection_all_attack_vectors` (`1/1 PASS`) and `test_ent_02_external_signed_audit_checkpoint_detects_db_rewrite` (`1/1 PASS`) verified. |

---

## 3. Detailed Acceptance Scenario Execution Log & Independent Verification

### Scenario 01 — Financial Payment Execution (`ACC-01`)
- **Test File:** [test_01_payment_execution.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_01_payment_execution.py)
- **Dataset & Execution:** Created qualified USD deal (`$20,000.00`), verified rejection of negative amount (`-100`), over-collection (`$25,000 > $20,000`), and excess precision (`100.123 USD`). Executed `$3,000` USD auto-confirmed receipt, `7,500 SAR` (`= $2,000.00 USD @ 3.75`) receipt on new SAR bank account (masked ref `4821`), and `$6,000` USD receipt (`> $5,000` threshold -> `PENDING`, verified `0` premature GL entries -> CEO approved -> `CONFIRMED` + `JE`).
- **Independent SQL Verification:**
  - `payments`: `3` rows; `gl_journal_entries`: `3` posted balanced entries.
  - USD Cash account: `$9,000.00` (API == Direct SQL `9000.00`, variance `0.00`).
  - SAR Bank account: `7,500.00 SAR` (API == Direct SQL `7500.00`, variance `0.00`); `usd_equivalent_minor == 200000`, `fx_snapshot_id` preserved.
  - Deal receivable: Paid `$11,000.00`, Remaining `$9,000.00`.
  - Trial Balance (Functional USD): Total Debits `$11,000.00` == Total Credits `$11,000.00` (`1000` Treasury Dr `$11,000`, `1100` AR Cr `$11,000`).
  - Audit trail verified (`CREATE_PAYMENT` × 3, `APPROVE_PAYMENT` × 1, cryptographic verify `ok: true`).
- **Status:** **PASS**

### Scenario 02 — Duplicate Payment Prevention & Idempotency (`ACC-02`)
- **Test File:** [test_02_idempotency.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_02_idempotency.py)
- **Execution:**
  1. SQLite FastAPI lifecycle: initial `$2,500` payment -> identical retry (`X-Idempotent-Replay: true`, identical ID & voucher) -> uncertain commit lookup via `idempotency_keys` (`state=COMPLETED`) & GL -> modified payload with same key (`409 Conflict`) -> **full application module reload (restart)** followed by retry (`X-Idempotent-Replay: true`, `1` payment, `1` GL entry, balance `$2,500.00`).
  2. **Live PostgreSQL 16 (`10` concurrent connections at `threading.Barrier(10)`):** All 10 workers raced on identical `Idempotency-Key` (`$4,000.00`). Exactly **`1` committed**, `9` replayed/conflicted cleanly. Independent PostgreSQL SQL confirmed `COUNT(payments) == 1`, `COUNT(gl_journal_entries) == 1`, `dr_minor == cr_minor == 400000`, `unbalanced_entries == 0`.
- **Status:** **PASS**

### Scenario 03 — Payment Reversals (`ACC-03`)
- **Test File:** [test_03_reversals.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_03_reversals.py)
- **Execution:**
  1. Unauthorized reversals (`accountant`, `broker`) -> `403 Forbidden`.
  2. Full reversal (`$4,000.00`) -> separate `REV-` payment & opposite `JE-` referencing original; original payment `amount_minor` and original GL header/lines unchanged; duplicate full reversal rejected (`400`/`409`); net balance `$0.00`.
  3. Unposted `PENDING` payment reversal -> rejected (`400`).
  4. Multiple partial reversals (`$400` + `$350` against `$1,000`) -> succeeded; over-reversal (`$300 > $250` remaining) -> rejected (`400`).
  5. Closed fiscal period (`2026-01`): reversal targeting closed `2026-01-20` -> rejected (`400`); reversal targeting open `2026-02-05` -> succeeded (`$50.00`), leaving `2026-01` untouched (`0` entries). Independent SQL net Cash == `$200.00`, Trial Balance balanced.
  6. **Live PostgreSQL 16 Concurrent Partial Reversals (`8` workers × `$300` against `$1,000`):** Under row locks + `gl_reversal_allocations`, **exact `3` succeeded (`$900`), `5` rejected**. Zero over-reversal, `unbalanced_entries == 0`, `dr == cr == 190000`.
- **Status:** **PASS**

### Scenario 04 — Concurrent Financial Transactions on Live PostgreSQL 16 (`ACC-04`)
- **Test File:** [test_04_concurrent_transactions.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_04_concurrent_transactions.py)
- **Measured Concurrency Telemetry (Live PostgreSQL 16):**

| Workload | Concurrent Workers | Operation | Expected Winners / Rejections | Observed Winners / Rejections | Final Independent PG16 Invariant |
|---|---|---|---|---|---|
| **A — Available Balance Race** | `12` PG16 connections | Withdraw `$250` each from `$1,000` balance (`SELECT ... FOR UPDATE`) | `4` succeeded / `8` rejected | **`4` succeeded / `8` rejected** | Account #1 balance == `$0.00` (never negative!) |
| **B — Concurrent Payment Approval** | `8` PG16 connections | Approve identical `PENDING` `$200` payment | `1` approved / `7` rejected | **`1` approved / `7` rejected** | Account #2 balance == `$200.00`, `1` GL entry |
| **C — Duplicate Source Event Race** | `6` PG16 connections | Post identical `(SETTLEMENT_BATCH, 7777)` journal | `1` posted / `5` blocked (`ux_gl_source_purpose`) | **`1` posted / `5` blocked** | Exactly `1` GL entry committed |
| **D — Fiscal Period Close Race** | `7` PG16 connections | 1 closer + 6 posters on `2026-11` | `CLOSED`; 0 posts after close | **Period `CLOSED`; post-close strictly rejected** | Zero unbalanced entries, `reconcile_payments_to_gl: 0 discrepancies` |

- **Status:** **PASS**

### Scenario 05 — Financial Settlement & Reconciliation (`ACC-05`)
- **Test File:** [test_05_settlement_reconciliation.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_05_settlement_reconciliation.py)
- **Controlled Multi-Currency Dataset & Independent Mathematical Proof:**
  - Deal #1 (`$10,000 USD`): Paid `$3,500 USD` + `7,500 SAR (@ 3.75 = $2,000 USD)` -> **Expected Paid `$5,500.00`, Remaining `$4,500.00`** -> API & SQL **`$5,500.00` / `$4,500.00`** (`diff = 0.00`).
  - Live FX updated `SAR: 3.75 -> 4.00` -> Deal #1 historical settlement remained frozen at `$5,500.00`.
  - Deal #2 (`$8,000 USD`): Paid `8,000 SAR (@ 4.00 = $2,000 USD)` + `$2,500 USD` -> `$2,500 USD` fully reversed -> **Expected Net Paid `$2,000.00`, Remaining `$6,000.00`** -> API & SQL **`$2,000.00` / `$6,000.00`** (`diff = 0.00`).
  - Outgoing Supplier Payment: `$1,200.00 USD` -> **Expected USD Cash `$2,300.00`, SAR Bank `15,500.00 SAR`** -> API & SQL exact match (`diff = 0.00`).
  - General Ledger (Functional USD): Treasury (`1000`) Net Dr `$6,300.00`, AR (`1100`) Net Cr `$7,500.00`, COGS (`5000`) Net Dr `$1,200.00` (`6300 + 1200 == 7500`, `reconcile-check == 0 discrepancies`).
  - Bank Reconciliation: Exact closing balance `$2,300.00` -> `discrepancy == 0.00`; mismatched statement `$2,150.00` -> `DISCREPANCY == -150.00`.
- **Status:** **PASS**

### Scenario 06 — Unexpected System Interruption & Recovery (`ACC-06`)
- **Test File:** [test_06_failure_recovery.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_06_failure_recovery.py)
- **Execution:**
  1. **Mid-Transaction Crash Injection:** Injected `RuntimeError` inside `enqueue_financial_outbox` AFTER payment, GL, and audit SQL writes -> returned sanitized HTTP `500`, complete atomic rollback verified (`0` orphan payments, `0` orphan GL rows, balance unchanged at `$1,000.00`, audit chain `ok: true`).
  2. **Crashed Worker Expired Lease Recovery:** Simulated stuck `PROCESSING` idempotency key with expired lease -> verified `uncertain_commit_lookup` ran first, confirmed uncommitted, and safely acquired lease to complete cleanly.
  3. **Live PostgreSQL 16 Full Disaster Recovery Drill:** Seeded `$3,200` payment + balanced GL -> executed native `pg_dump -Fc` -> encrypted with Fernet + SHA-256 verification -> **executed `DROP DATABASE arkanos_accept` + `CREATE DATABASE`** -> verified SHA-256, decrypted, executed `pg_restore` -> verified `$3,200` record survived 100% -> executed NEW `$800` post-recovery payment + GL entry -> verified `reconcile_payments_to_gl == 0 discrepancies` and `dr == cr == 400000`.
- **Status:** **PASS**

### Scenario 07 — Audit Log Tamper Detection (`ACC-07`)
- **Test File:** [test_07_audit_integrity.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_07_audit_integrity.py)
- **Execution (All 5 Attack Vectors Verified Against Pristine Baseline):**
  1. Pristine chain + HMAC checkpoint -> `ok: true`.
  2. Direct SQL edit to `details_json` -> **DETECTED** (`ok: false`, `broken_at == mid_id`, `TAMPERED_OR_BROKEN_LINK`).
  3. Direct SQL deletion of historical audit row -> **DETECTED** (`ok: false`, `TAMPERED_OR_BROKEN_LINK`).
  4. Direct SQL `prev_hash` tampering -> **DETECTED** (`ok: false`, `broken_at == target_id`).
  5. Direct SQL tampering of `audit_checkpoints.hmac_signature` -> **DETECTED** (`ok: false`, `external_anchor_ok: false`, caught after DEF-ACC-01 fix!).
  6. Malicious DBA full hash-chain rewrite from row 1 -> **DETECTED** by HMAC checkpoint (`ok: false`, `external_anchor_ok: false`).
- **Tamper-Detection Boundary Documented:** Internal hash chain catches row edits/deletions/reordering; DB-stored HMAC checkpoints catch unauthorized hash-chain rewrites without `ARKANOS_AUDIT_SIGNING_KEY`; configuring an off-host WORM `ARKANOS_AUDIT_CHECKPOINT_FILE` catches even a privileged DBA deleting both `audit_logs` and `audit_checkpoints`.
- **Status:** **PASS**

### Scenario 08 — Financial Report Accuracy Across Lifecycle Stages (`ACC-08`)
- **Test File:** [test_08_financial_reports.py](file:///c:/Users/muzan/Downloads/a/tests/acceptance/test_08_financial_reports.py)
- **Execution:** Independently recomputed Trial Balance, Receivables, Account Balances, Cash Flow (per currency), Bank Reconciliation, and Payments CSV Export directly from SQL and proved exact `0.00` variance against API responses across **all 4 lifecycle mutations**: (1) initial `$4,000` partial settlement, (2) `3,750 SAR` multi-currency receipt + `$600` outgoing fuel expense, (3) `$4,000` full reversal, (4) bank reconciliation + historical fiscal period `2026-01` closure.
- **Status:** **PASS**

### Additional Scenarios (Section 11.1 – 11.5)
- **11.1 Authorization & Segregation of Duties (`test_acc_09_1`):** Deny-by-default verified across `broker`, `dispatcher`, `accountant`, `holding_ceo`; self-approval blocked (`400`); user role change and account deactivation immediately enforced/revoked sessions (`401`/`403`) -> **PASS**.
- **11.2 Fiscal Period Integrity (`test_acc_09_2`):** Open period `2026-03` accepted -> period closed -> backdated posting to `2026-03-25` rejected (`400`) -> open `2026-04-02` accepted -> **PASS**.
- **11.3 Exchange-Rate Snapshot Integrity (`test_acc_09_3`):** Zero/negative rates rejected; historical `3,750 SAR (@ 3.75 = $1,000)` remained frozen after live rate shifted to `5.00 SAR/USD` (+33.3% anomaly logged) -> **PASS**.
- **11.4 Data Import & Quality Controls (`test_acc_09_4`):** Invalid negative oil price quarantined (`QUARANTINED`), duplicate deduplicated (`duplicate: true`), multi-source `>5%` spread reconciled in favor of `OFFICIAL_BENCHMARK` with `requires_manual_review: true`, stale 12h record marked `STALE`/`EXPIRED` -> **PASS**.
- **11.5 End-to-End Frontend-to-Backend User Journeys:** Live Browser UAT across `accountant` and `ceo` on `http://127.0.0.1:8099/` verified full Deal -> Payment -> Approval -> Accounts -> Receivables -> GL Trial Balance -> AI Query -> Audit Verify -> Reversal -> Page Reload persistence + Desktop/Tablet/Mobile responsive layout with `0` console/page/HTTP errors (see [02_UX_QA_AND_RESPONSIVE_REPORT.md](file:///c:/Users/muzan/Downloads/a/docs/ux_redesign/02_UX_QA_AND_RESPONSIVE_REPORT.md)) -> **PASS**.

---

## 4. Final Acceptance Scorecard (11 Domains)

| # | Acceptance Domain | Primary Evidence | Status |
|---|---|---|---|
| 1 | **Payment Execution** | `ACC-01` (`test_01`), `test_arkanos_v5_0` (`test_03`, `test_04`) | **PASS** |
| 2 | **Duplicate Prevention & Idempotency** | `ACC-02` (`test_02` SQLite + Live PG16 10-worker race + app restart) | **PASS** |
| 3 | **Reversal Integrity (Full, Partial, Closed-Period)** | `ACC-03` (`test_03` API + Live PG16 8-worker partial reversal race) | **PASS** |
| 4 | **Concurrency Safety (Live PostgreSQL 16)** | `ACC-04` (`test_04` 4 workloads) + `test_p0_06` (10 PG16 scenarios + real `40P01` deadlock recovery) | **PASS** |
| 5 | **Settlement & Reconciliation Accuracy** | `ACC-05` (`test_05` multi-currency controlled dataset, `diff = 0.00`, 10-category GL recon `0` drift) | **PASS** |
| 6 | **Failure & Disaster Recovery** | `ACC-06` (`test_06` mid-tx crash rollback, expired lease takeover, Live PG16 `pg_dump` -> `DROP DB` -> `pg_restore` -> new posting) | **PASS** |
| 7 | **Audit Tamper Detection** | `ACC-07` (`test_07` all 5 tamper vectors + `DEF-ACC-01` remediated) + `test_ent_02` | **PASS** |
| 8 | **Financial Report Accuracy** | `ACC-08` (`test_08` independent SQL parity across 4 lifecycle stages + CSV export parity) | **PASS** |
| 9 | **Authorization & Segregation of Duties** | `ACC-09.1` (`test_09`), `test_ops_01` (67/67 private routes `401`), `test_ent_01` | **PASS** |
| 10 | **Data Quality, FX & Fiscal Period Controls** | `ACC-09.2`, `ACC-09.3`, `ACC-09.4`, `test_ent_05` | **PASS** |
| 11 | **Frontend-to-Backend Real-World Journeys & Responsive UX** | Live Browser E2E UAT (`1280×800`, `768×1024`, `390×844`, `0` JS/HTTP errors) | **PASS** |

---

## 5. Honest Final Go-Live Decision

### Decision: **`CONDITIONAL GO`** *(Software, Database & Financial Integrity Certified — Pending Production Host Environment Provisioning)*

**Why All Software & Financial Gates Passed:**
- **11 / 11 Acceptance Domains = `PASS`** with **zero** failures, **zero** skipped tests, and **zero** unresolved critical or high software/financial defects.
- **52 / 52 automated tests** (`tests/acceptance/`, `test_arkanos_v5_0.py`, `test_arkanos_enterprise.py`, `test_financial_integrity_p0.py`, `test_operational_excellence.py`) + `test_arkanos_v4_3.py` + Live Browser E2E UAT all passed cleanly after remediating `DEF-ACC-01`.
- All P0 financial invariants (double-entry balance, immutability triggers, multi-currency FX snapshots, row-locked concurrency, idempotency, partial/closed-period reversals, encrypted PostgreSQL 16 DR restore, cryptographic audit + HMAC checkpoints) are proven against **real PostgreSQL 16**.

**External Production-Host Conditions Required Before Flipping Live Production Traffic (Outside Local Repo Scope):**
1. **Production Infrastructure & Secret Provisioning:** Provision managed PostgreSQL 16 with TLS (`sslmode=require`), reverse proxy HTTPS/TLS certificate, off-host WORM storage for `ARKANOS_AUDIT_CHECKPOINT_FILE` and encrypted backups, and inject production secrets via Vault/KMS (`ARKANOS_ENV=production`, `ARKANOS_COOKIE_SECURE=1`, `ARKANOS_DATABASE_URL`, `ARKANOS_BACKUP_KEY`, `ARKANOS_AUDIT_SIGNING_KEY`, strong role passwords).
2. **External Provider Credentials (Optional Market Feeds):** Supply licensed live API keys (`EIA`, `Twelve Data`, `OpenExchangeRates`) if automated external market polling is enabled; core trading, logistics, payments, and double-entry General Ledger operate independently without external market feeds.
