# Independent Financial Engine Validation & Reconciliation Report

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


All calculations below were independently recomputed by querying raw PostgreSQL 17 tables (`gl_journal_lines`, `gl_journal_entries`, `deals`, `trips`, `payments`) via `psycopg` using Python `Decimal` (`ROUND_HALF_UP`) and compared penny-for-penny against the application's API responses.

## Independent Recalculation Matrix (Live Staging PG17)

| Financial Metric | Source Formula / Tables | Expected (Independent `Decimal`) | Application Output | Variance | Result |
| :--- | :--- | :--- | :--- | :---: | :---: |
| General Ledger Functional Totals (`USD`) | `SUM(func_debit_minor)` vs `SUM(func_credit_minor)` on `POSTED` entries (`6` JEs) | Dr `18143521` == Cr `18143521` | `all_balanced = True` | **`0`** | **PASS** |
| Balance Sheet Equation (`A = L + E + NI`) | `compute_financial_statements()` from posted GL lines | `accounting_equation_balanced = True` | `True` (`variance = 0`) | **`0`** | **PASS** |
| Income Statement Net Income (`USD`) | Revenues `$0.00` - Expenses `$1,500.00` (Fuel) | `-$1,500.00` | `-1500.00` | **`0.00`** | **PASS** |
| Payments-to-GL Reconciliation | `GET /api/gl/reconciliation-report` | `0` discrepancies | `ok = True`, `discrepancies = 0` | **`0`** | **PASS** |
| USD Bank Account Ledger Balance | `+$125,000.50` (Deal 1) `- $20,000.25` (Supplier) `+ $20,000.25` (Reversal) `- $1,500.00` (Fuel) `- $10,000.00` (Transfer) | **`$113500.50`** | **`$113500.50`** | **`$0.00`** | **PASS** |
| USD Cash Account Ledger Balance | `+$10,000.00` (Inter-Account Transfer) | **`$10000.00`** | **`$10000.00`** | **`$0.00`** | **PASS** |
| Pending Outgoing Reservation | Accountant `$8,000.00` `PENDING` outgoing payment | `$8,000.00` reserved from available balance | `reserved_balance = 8000.00` (`True`) | **`$0.00`** | **PASS** |
| Deal 1 Total & Receivable | `50,000 MT * $750.00 = $37,500,000.00` - `$125,000.50` paid | **`$37374999.50`** | Matched in `/api/finance` (`True`) | **`$0.00`** | **PASS** |
| Trip 1 Net Profit & Maintenance Reserve | Freight `$4,000` - Fuel `$800` - Allowance `$200` - 25% Reserve `$1,000` | **`$2000.00`** | **`$2000.00`** | **`$0.00`** | **PASS** |
| Trip 1 Transit Loss % & Alert | `(40,000 - 39,750) / 40,000 * 100` | **`0.63%`** (`> 0.5%` alert) | **`0.63%`** (`exceeds_tolerance=True`) | **`0.00%`** | **PASS** |
| Dashboard Fleet Maintenance Reserve | `$1,000.00` trip reserve - `$350.00` oil change | **`$650.00`** | **`$650.00`** | **`$0.00`** | **PASS** |
| Multi-Currency FX Snapshot Immutability | Payment `RV-000002` (`18,750.00 SAR` @ `3.800000`) | Immutable `fx_snapshot_id=7`, `applied_rate=0.263158`, `converted_amount=4934.21 USD`, `ROUND_HALF_UP` | Preserved verbatim in `payments.fx_snapshot_json` | **`0.00`** | **PASS** |

## Financial Defect Found & Repaired During Acceptance
- **`DEF-ACC-001` (P1):** `POST /api/payments/{pid}/reverse` crashed on live PG17 due to passing a PG `JSONB` `dict` (`p["fx_snapshot_json"]`) directly back into `psycopg` `INSERT`. Repaired on `staging/enterprise-acceptance-fixes` and regression-verified (`RV`/`REV` exact counter-entry and balanced GL reversal confirmed above).
