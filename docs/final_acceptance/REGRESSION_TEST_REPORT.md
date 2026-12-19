# Full Post-Fix Regression Test Report

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


## Executed Post-Fix Regression Command
```powershell
python test_arkanos_v4_3.py
python -m pytest test_arkanos_v5_0.py test_arkanos_enterprise.py test_operational_excellence.py test_financial_integrity_p0.py tests/acceptance/ -q
```
(Executed against isolated Docker PostgreSQL `17.11` container `arkanos-pg17-staging`, DB `arkanos_reg`, migrations `001`–`004`, with `psycopg[binary,pool]` active and `DEF-ACC-001`/`002`/`003`/`004` applied on `staging/enterprise-acceptance-fixes`.)

## Suite-by-Suite Results (`0` Failed, `0` Skipped)

| Test Suite | Target Engine | Discovered | Executed | Passed | Failed | Skipped |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `test_arkanos_v4_3.py` | SQLite | 1 script | 1 | **1 (`ALL TESTS PASSED`)** | 0 | 0 |
| `test_arkanos_v5_0.py` | SQLite | 17 | 17 | **17** | 0 | 0 |
| `test_arkanos_enterprise.py` | SQLite | 9 | 9 | **9** | 0 | 0 |
| `test_operational_excellence.py` | SQLite | 5 | 5 | **5** | 0 | 0 |
| `test_financial_integrity_p0.py` | SQLite + Live PG17 | 6 | 6 | **6** | 0 | 0 |
| `tests/acceptance/test_01..12` | SQLite + Live PG17 | 29 | 29 | **29** | 0 | 0 |
| `tests/acceptance/test_13_real_world_operational_cycle.py` | Live PG17 + UI Contract | 3 | 3 | **3** | 0 | 0 |
| **TOTAL AUTOMATED REGRESSION** | **SQLite + PG17** | **70** | **70** | **70 (`100%`)** | **0** | **0** |

- **Total Runtime:** `315.60s` (`0:05:15`)
- **Before vs After Defect Summary:**
  - Before staging fixes: `DEF-ACC-001` (P1 payment reversal crash on PG17), `DEF-ACC-002` (P2 unpooled PG17 `1.4s–661s` latency), `DEF-ACC-004` (`83` unlabeled inputs).
  - After staging fixes: All `70 / 70` automated suites passed with `0` failures & `0` skips; `100`-user pooled PG17 load achieved `112.3 RPS` (`0%` errors); `73 / 86` explicit `<label for>` linked; `SRC-1` SHA-256 verified unchanged (`deb9191b...504c`).
