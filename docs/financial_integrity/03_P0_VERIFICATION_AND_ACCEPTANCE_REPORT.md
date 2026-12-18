# ARKANOS ENERGY OS v5.0-ENTERPRISE
# P0 Financial Integrity — Verification Evidence, Reconciliation Report & Acceptance Matrix

**Assessment Date:** 2026-12-18  
**Database Engines Verified Live:**
- **PostgreSQL 16** (`postgres:16-alpine` live container `127.0.0.1:56432`, `psycopg 3.3.10` binary driver, multiple independent connections)
- **SQLite 3** (WAL mode, `PRAGMA foreign_keys = ON`, `BEGIN IMMEDIATE`)

---

## 1. P0 Production Acceptance Matrix (All 6 P0 Requirements)

| P0 Requirement | Final Status | Reproducible Verification Evidence |
|---|:---:|---|
| **1. Financial Accuracy** | **`PASS`** | `test_p0_01` (80 Hypothesis property cases across 0/2/3-dp currencies: `USD`, `SAR`, `AED`, `SDG`, `EUR`, `KWD`, `BHD`, `JPY`), `test_p0_02` (60 Hypothesis FX determinism cases), `test_p0_03` (excess precision, `NaN`, `±Inf`, unsupported currency, over-limit rejections), `test_p0_06` (Python `Decimal` ↔ PostgreSQL 16 `NUMERIC(18,6)` exact parity: `15000.00 / 3.750000 = 4000.00`), `test_10` (historical FX freeze). |
| **2. Double-Entry Accounting** | **`PASS`** | `test_ent_08`, `test_p0_04`, `test_p0_06`: balanced dual-currency (`tx` + functional `USD`) posting; PostgreSQL 16 deferred constraint trigger `trg_gl_entry_balance_check` aborted unbalanced entry at `COMMIT` (`GL_BALANCE_VIOLATION`); PostgreSQL 16 & SQLite immutability triggers aborted `UPDATE`/`DELETE` on `gl_journal_entries` (`GL_ENTRY_IMMUTABLE`) & `gl_journal_lines` (`GL_LINE_IMMUTABLE`); `ux_gl_source_purpose` blocked duplicate source postings; transactional `financial_outbox` persisted atomically. |
| **3. Transaction Integrity** | **`PASS`** | `test_p0_05`, `test_p0_06`, `test_16`: mid-transaction exception rolled back payment + GL + outbox atomically (`0` partial rows); fixed critical `db_layer.py` `PGConnectionAdapter` `SAVEPOINT` rollback defect; live PostgreSQL 16 `pg_dump` (`0.353s`) → drop → `pg_restore` (`1.468s`) verified 100% intact balanced ledger (`11` payments, `14` JEs, `28` lines, `SUM(dr)==SUM(cr)` = `t`). |
| **4. Idempotency & Exactly-Once** | **`PASS`** | `test_p0_05`, `test_p0_06` (Scenario 1), `test_16`: persistent `PROCESSING → COMPLETED / FAILED` state machine with scoped `ux_idem_scope_key`; 6 concurrent independent PostgreSQL 16 connections sending identical key produced **exactly 1 payment & 1 GL entry**; active `PROCESSING` rejected (`409`); payload mismatch rejected (`409`); cross-user replay blocked (`409`); expired `PROCESSING` crash recovery verified `uncertain_commit_lookup` before re-execution. |
| **5. Concurrency Control** | **`PASS`** | `test_p0_06` executed **ALL 10 mandatory concurrent scenarios** across independent live PostgreSQL 16 connections (`SELECT ... FOR UPDATE`, atomic conditional updates, `run_with_deadlock_retry`): identical idempotent post (`1/6`), balance consumption (`4/8`, zero overdraft), concurrent approval (`1/6`), duplicate webhook (`1/6`), duplicate source event (`1/6`), concurrent partial reversals (`3/6`), reversal vs withdrawal race (`1/2`), period closure vs posting race (strictly serialized), concurrent account updates (`0` lost updates), and **real PostgreSQL `40P01` deadlock induction + automatic recovery (`OK`, `OK`, `deadlock_seen >= 1`)**. |
| **6. Reversals & Historical Preservation** | **`PASS`** | `test_11`, `test_p0_04`, `test_p0_06`: full reversals (`REV-`), multi-step partial reversals (`5,000` + `10,000` of `15,000 SAR`), over-reversal rejection (`10,001 > 10,000` → `400`), concurrent partial reversals on live PostgreSQL 16 (`3/6` succeed, `cumulative_reversed <= original_amount_minor` enforced), and **closed fiscal period reversal** posted cleanly into next `OPEN` fiscal period without altering closed period or original posted GL header. |

---

## 2. Live PostgreSQL 16 Defects Caught & Repaired During Verification

Testing against real PostgreSQL 16 caught **4 concrete production bugs** that SQLite-only testing could never detect:
1. **`db_layer.py` `PGConnectionAdapter` transaction-wiping rollback (FIN-01):** Falling back from `RETURNING id` previously called `self._conn.rollback()`, aborting all earlier writes in the transaction. **Fixed** via explicit non-`id` table list + PostgreSQL `SAVEPOINT _ark_ins_ret` + SQLSTATE `42703` scoping.
2. **PL/pgSQL `NEW.entry_id` parse error in `fn_gl_verify_entry_balance()` (`002.sql`):** PostgreSQL validates both branches of `CASE` against the triggering table's row type (`gl_journal_entries` has `NEW.id`, not `NEW.entry_id`). **Fixed** to `v_entry_id := NEW.id;` and verified live (`GL_BALANCE_VIOLATION` raised at `COMMIT`).
3. **Migration `002.sql` re-run idempotency (`gl_journal_entries_currency_fk`):** Adding FK without prior `DROP CONSTRAINT IF EXISTS` failed on idempotent re-execution. **Fixed** and re-verified (`exit code 0`).
4. **PostgreSQL `webhook_nonces.received_at` vs `received_ts` & non-atomic nonce check:** Renamed column in `001.sql`/`002.sql` and converted `security_engine.check_webhook_replay()` to atomic `INSERT ... ON CONFLICT DO NOTHING` (`rowcount == 1`). Verified on 6 concurrent PG 16 connections (`1 x 200`, `5 x 409`).

---

## 3. Executed Test Evidence Log

| Suite / Drill | Environment | Command | Exit Code | Result |
|---|---|---|---:|---|
| PostgreSQL Migrations (`001` + `002` + idempotent re-run) | Live PostgreSQL 16 (`postgres:16-alpine`) | `psql -v ON_ERROR_STOP=1 -f 001.sql && -f 002.sql` | `0` | All 28 tables, 3 triggers, constraints & seeds applied cleanly |
| PostgreSQL 16 DR Drill (`pg_dump` → drop → `pg_restore`) | Live PostgreSQL 16 (`postgres:16-alpine`) | `pg_dump -Fc` + `pg_restore` + `psql` verify | `0` | **`pg_dump=0.353s`, `pg_restore=1.468s`**, restored counts `11\|14\|28\|t\|4` |
| Original v4.3 Preservation Suite | SQLite WAL | `python test_arkanos_v4_3.py` | `0` | **`ALL TESTS PASSED`** |
| v5.0 Core Suite (`test_arkanos_v5_0.py`) | SQLite WAL | `python -m pytest -v test_arkanos_v5_0.py` | `0` | **`17 / 17 PASSED`** |
| Enterprise Security & GL Suite (`test_arkanos_enterprise.py`) | SQLite WAL | `python -m pytest -v test_arkanos_enterprise.py` | `0` | **`9 / 9 PASSED`** |
| P0 Financial Integrity + Hypothesis + Live PG 16 Suite (`test_financial_integrity_p0.py`) | Hypothesis + SQLite + Live PG 16 | `python -m pytest -v test_financial_integrity_p0.py` | `0` | **`6 / 6 PASSED`** (incl. all 10 live PG 16 concurrent scenarios + `40P01` deadlock recovery) |

---

## 4. Continuous Reconciliation Report Summary (`GET /api/gl/reconciliation-report`)

The 10-category continuous invariant monitor (`reconcile_payments_to_gl()` in [`accounting_gl.py`](../../accounting_gl.py)) checks:
1. `PAYMENT_MISSING_GL`
2. `ORPHAN_GL_ENTRY`
3. `DUPLICATE_SOURCE_POSTING`
4. `UNBALANCED_JOURNAL` (transaction & functional USD)
5. `REVERSAL_EXCEEDS_ORIGINAL`
6. `OPERATIONAL_LEDGER_MISMATCH`
7. `FX_VALUATION_INCONSISTENCY`
8. `MISSING_AUDIT_RECORD`
9. `INCONSISTENT_POSTING_STATE`
10. `STUCK_IDEMPOTENCY_PROCESSING`

- **Clean post-workflow & post-load state:** `ok: true`, `total_discrepancies: 0`, `trial_balance_balanced: true`, `functional_balance_ok: true`.
- **Synthetic discrepancy injection (`test_p0_05`):** Accurately flags `PAYMENT_MISSING_GL`, `MISSING_AUDIT_RECORD`, and `STUCK_IDEMPOTENCY_PROCESSING` with structured `record_ref`, `category`, `expected`, `actual`, `severity`, `detected_at_utc`, `suggested_investigation`, and `resolution_status: "OPEN"` without silently modifying any historical row.

---

## 5. Remaining Limitations & External Production Dependencies

- **Zero remaining P0 financial-integrity code or PostgreSQL-database blockers.** All 6 P0 financial requirements are **`PASS`** with live PostgreSQL 16 evidence.
- **External environment items outside codebase scope (tracked in [`PRODUCTION_GOLIVE_CERTIFICATION_REPORT.md`](../PRODUCTION_GOLIVE_CERTIFICATION_REPORT.md)):**
  - Provisioning production TLS certificates, production secret vault, and off-host WORM storage for `ARKANOS_AUDIT_CHECKPOINT_FILE`.
  - Running online `pip-audit` against live advisory DB in CI.
  - Supplying live paid external data API keys (`EIA_API_KEY`, etc.) on staging/production.
  - Adding an external worker process to drain `financial_outbox` (`status = 'PENDING' → 'DISPATCHED'`) to external notification/ERP consumers at scale.
