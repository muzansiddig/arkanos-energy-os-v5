# Database Integrity, Constraints & SRC-1 Migration Report

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


## Staging PostgreSQL 17.11 Schema Inventory
- **Tables (`public`):** `41`
- **Triggers:** `5` (immutability & double-entry enforcement)
- **Indexes:** `78`
- **Constraints (`PK`/`FK`/`UNIQUE`/`CHECK`/`NOT NULL`):** `595`

## Direct Database Constraint & Trigger Stress Tests

| Test | Attempted Violation on Live PG17 | Result | Database Error Class |
| :--- | :--- | :---: | :--- |
| Posted GL Line Immutability Trigger | `UPDATE gl_journal_lines SET debit_minor = debit_minor + 1` | **BLOCKED (PASS)** | `RaiseException` (`trg_gl_lines_immutable`) |
| Foreign-Key Orphan Prevention | `INSERT INTO payments (..., account_id=999999)` | **BLOCKED (PASS)** | `ForeignKeyViolation` |
| Required Accounting Metadata (`NOT NULL`) | `INSERT INTO gl_journal_entries` missing `source_type` | **BLOCKED (PASS)** | `NotNullViolation` |
| Double-Entry Unbalanced GL Rejection (`test_p0_06`) | Unbalanced posted journal & DB trigger check | **BLOCKED (PASS)** | Enforced by `chk_gl_func_balanced` + `trg_gl_entry_balance_check` |
| Concurrency & Deadlock Protection (`test_p0_06`, `test_02..04`, `test_fe_03`) | Parallel identical idempotency, partial reversals, overdraft holds, opposing transfers | **PASS** | `0` over-reversals, `0` overdrafts, `0` duplicates |
| Persistence Across App Restart & Multi-Instance (`test_prd_03`, `test_rw_01`) | Cold module reload + 2 independent instances against PG17 | **PASS** | All operational, session, GL, and audit records survived |
| Encrypted `pg_dump` / Destroy / `pg_restore` DR Drill (`test_acc_06`) | Fernet-encrypted `pg_dump -Fc` -> `DROP DATABASE` -> `pg_restore` -> new post | **PASS** | 100% row, GL & sequence survival |

## SRC-1 Baseline Migration & Deterministic Reconciliation (`arkanos_energy_v4.db` -> `arkanos_src1_mig`)
- **Source SQLite File:** `arkanos_energy_v4.db` (strict read-only `?mode=ro`)
- **Pre-Migration SHA-256:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c`
- **Post-Migration SHA-256:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED: `True`**)
- **Tables Reconciled:** `35` tables checked (`currency_registry: 8`, `users: 4`, `fx_rates: 3`, `fx_snapshots: 3`, `payment_accounts: 4`, `data_sources: 6`, `gl_accounts: 15`)
- **Discrepancies:** **`0`** | **Exceptions:** **`0`** | **Audit Tail Match:** **`True`**
- **Limitation:** Executed against isolated Docker PostgreSQL `17.11` matching Neon's PG17 engine rather than a dedicated Neon staging branch (production Neon `main` branch was strictly out of scope).
