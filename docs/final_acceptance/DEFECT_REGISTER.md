# Enterprise Acceptance Defect Register

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


| Defect ID | Severity | Module | Summary & Root Cause | Status on `staging/enterprise-acceptance-fixes` | Status on `main` (`ca1fc31`) | Regression Test |
| :--- | :---: | :--- | :--- | :--- | :--- | :--- |
| **`DEF-ACC-001`** | **P1** | Payments / PG17 (`arkanos_energy_os_v5_0.py:2486`, `db_layer.py`) | `POST /api/payments/{pid}/reverse` crashed with `psycopg.ProgrammingError: cannot adapt type 'dict'` on PostgreSQL 17 because `payments.fx_snapshot_json` (`JSONB`) was returned as `dict` and passed raw into `INSERT`. | **FIXED & VERIFIED** (explicit JSON dump + `PGConnectionAdapter` dict/list param normalization) | **OPEN (Blocked by Section 2 no-push-to-main rule)** | `tests/acceptance/test_13_real_world_operational_cycle.py::test_rw_01` |
| **`DEF-ACC-002`** | **P2** | Performance / DB Pooling (`requirements.txt`) | `requirements.txt` listed `psycopg[binary]>=3.2,<4` without `,pool`, disabling `psycopg_pool` and causing unpooled TCP reconnects per request (`1,399 ms` P50 single-user, `661 s` @ 50 users). | **FIXED & VERIFIED** (`psycopg[binary,pool]>=3.2,<4`; P50 dropped to `25.63 ms` @ 1 user and `515.46 ms` @ 100 users, `112.3 RPS`, `0%` errors) | **OPEN (Awaiting merge approval)** | `pooled_load_and_fx.json` (`1`/`10`/`50`/`100` users) |
| **`DEF-ACC-003`** | **P4** | Bilingual Docs (`arkanos_energy_os_v5_0.py`) | `_CAT_LABELS_EN` mapped `PAYROLL`/`OTHER_OPEX` instead of exact `PayCategory` literals `SALARY`/`OTHER_EXPENSE`. | **FIXED** | **OPEN (Awaiting merge approval)** | `test_rw_03` |
| **`DEF-ACC-004`** | **P3** | Accessibility (`ui_frontend.py`) | `83 / 86` form inputs lacked explicit `<label for="...">` association (WCAG 2.1 SC 1.3.1/3.3.2). | **PARTIALLY FIXED (`73/86` explicit `for=` + `aria-label` on header search & currency; `10` inline filter controls remain)** | **OPEN (Awaiting merge approval)** | `audit_a11y_loc.py` |
| **`DEF-ACC-005`** | **P3** | Security (`arkanos_energy_os_v5_0.py`) | `Content-Security-Policy` allows `'unsafe-inline'` due to embedded single-file HTML/JS architecture. | **OPEN (Documented)** | **OPEN (Documented)** | `SECURITY_AUDIT_REPORT.md` |
| **`DEF-ACC-006`** | **P3** | UX (`ui_frontend.py`) | Confirmation & reason prompts use browser-native `confirm()` / `prompt()` rather than custom ARIA modals. | **OPEN (Documented)** | **OPEN (Documented)** | `FRONTEND_UX_ACCESSIBILITY_REPORT.md` |
| **`DEF-ACC-007`** | **P2** | Test Environment (`webview_browser`) | Host `webview_browser` IPC threw `OP_TIMEOUT`, blocking live interactive browser verification of post-`8a14abc` bilingual UI & responsive checks. | **BLOCKED (External Tool IPC)** | **BLOCKED** | Retry required after restarting browser service |
