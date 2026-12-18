# ARKANOS ENERGY OS v5.0-ENTERPRISE
# PRE-STAGING SAFETY GATE & DATA PRESERVATION REPORT

**Date (UTC):** 2026-12-18T19:44:00Z  
**Execution Mode:** Read-Only Forensic Search, Authorized Read-Only Neon Console Inspection, Secure Key Separation + Isolated Restore Verification, and Production Freeze Planning (Zero production modifications, zero migrations executed, zero original data modified).  
**Final Staging Readiness Decision:** **`READY FOR STAGING MIGRATION TESTING`** *(with mandatory owner confirmation of clean baseline `SRC-1` and separate authorization of the Production Data-Entry Freeze Plan before any live user traffic enters real transactions on Vercel).*

---

## 1. Final Data Source Search Results (Local Drives, Archives, GitHub & Vercel)

A comprehensive read-only search was completed across all accessible locations:

| Search Scope | Method | ARKANOS Database / Business Record Findings |
|---|---|---|
| Workspace (`c:\Users\muzan\Downloads\a`) | Recursive scan (`*.db`, `*.sqlite*`, `*.dump`, `*.backup`, `*.wal`, `*.shm`) | Only the 3 previously inventoried files: [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) (`SRC-1`, seed-only), [backups/arkanos_energy_20261218_015601_427488.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_015601_427488.db) (`SRC-2`, unencrypted UAT backup), and [backups/arkanos_energy_20261218_145417_126910.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_145417_126910.db) (`SRC-3`, unencrypted UAT backup). |
| User Folders (`Downloads`, `Documents`, `Desktop`, depth 3) | Read-only filename scan (`*arkanos*`, `*.db`, `*.sqlite*`, `*.dump`, `*.backup`) | **ZERO** additional ARKANOS databases or backups found. Only 3 v5.0 source scripts (`arkanos_energy_os_v5_0_fixed.py`, `README_ARKANOS_V5_FIXED_AR.md`, `test_arkanos_v5_0_fixed.py`) and 1 unrelated database (`Veritas-Legal-main\backend\sql_app.db`, Dec 4, 2026). |
| Artifacts Scratch & Uploaded Files | Full scan (`scratch/`, `.user_uploaded/`) | Only the 4 previously audited UAT/boot SQLite DBs (`SRC-4`–`SRC-7`) and 4 uploaded Python/Markdown/requirements source files. |
| Delivery Archive | ZIP index inspection ([ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip](file:///c:/Users/muzan/Downloads/a/ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip)) | **ZERO** database/CSV/backup files; code/docs + SQL DDL migrations `001`–`004` only. |
| GitHub Repository (`main` @ `1cb3403`) | `git rev-list --all --objects` | **ZERO** database/CSV/backup files across all 3 commits (`f0fe676`, `cc25369`, `1cb3403`). |
| Vercel Project (`arkanos-energy-os-v5`) | Read-only Vercel Dashboard inspection | **ZERO** attached databases/storage integrations; `DATABASE_URL`/`POSTGRES_URL`/`ARKANOS_DATABASE_URL`/`ARKANOS_DB` all absent; live runtime uses ephemeral `/tmp/arkanos_energy_v5.db`. |

**Remaining Search Limitation:** Offline removable drives, other physical machines, private email attachments, or ephemeral warm `/tmp` memory inside Vercel containers cannot be scanned from this workstation.

---

## 2. Authorized Neon Console Read-Only Inspection (`org-lively-mud-19949619`)

Direct authorized read-only inspection inside `https://console.neon.tech/app/org-lively-mud-19949619` (zero DDL, zero writes, zero branch modifications, zero secret reveals):

- **Organization Scope:** `org-lively-mud-19949619` (`Compute: 0.04 CU-hrs`, `Storage: 0.06 GB`, `History: 0 GB`, `Network transfer: 0 GB` since Dec 1, 2026). Contains **exactly 2 projects** (**zero** projects named ARKANOS).

| Neon Project | Project ID | Region | PG Version | Created | Branches | Databases / Schemas | Tables Confirmed | Connected App |
|---|---|---|---|---|---|---|---|---|
| **`neon-lightBlue-tree`** | **`lively-mode-52955420`** | AWS US East 2 (Ohio) | **PostgreSQL 17** | `2025-04-18 21:50:01` | 1: `main` (`br-lucky-poetry-a5qom132`, Default/Production, History retention `1 day`, `History: 0 kB`) | `neondb` / `public` | **`0` user tables** *(verified via Tables UI AND direct read-only SQL `SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog','information_schema')` → `170ms · No result`)* | **None (Unconnected)** |
| **`neon-teal-window`** | **`silent-truth-24685808`** | AWS US East 1 (N. Virginia) | **PostgreSQL 17** | `2025-04-19 18:14:36` | 1: `main` (`br-morning-night-a4tf0tq4`, Default/Production, History retention `1 day`, `History: 0 kB`) | `neondb` / `public` | **`0` user tables** *(verified via Tables UI)* | `v0-ai-library` (unrelated) |

**Forensic Conclusion on Neon:**
1. **ZERO ARKANOS business data exists in Neon.** Neither `lively-mode-52955420` nor `silent-truth-24685808` contains any user tables (`30.9 MB` is confirmed to be Neon's default empty PostgreSQL 17 base cluster).
2. **Dedicated Staging Environment Identified:** `neon-lightBlue-tree` (`lively-mode-52955420`, PostgreSQL 17, unconnected, `0` tables) is a confirmed clean, empty candidate for creating a dedicated staging branch (e.g. `staging-arkanos-v5`) once you authorize staging migration testing.

---

## 3. `SRC-1` Suitability Decision

- **Search Completeness:** Local workspace, user directories (`Downloads`, `Documents`, `Desktop`), archives, GitHub commit history, Vercel configuration, and **direct SQL inspection of Neon `lively-mode-52955420`** all confirm that **no real production business transaction database exists** in any accessible location. Every non-empty local SQLite file (`SRC-2`–`SRC-6`) has been mathematically proven via `audit_logs` chronology to be a scripted UAT/preview dataset (`UAT Refinery`, `UAT Mining Co`, `Al-Noor Gold Energy`, `Al-Nile Energy`, seed users only).
- **Recommendation:** **`SRC-1` ([arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db), SHA-256 `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c`, 36 tables, 45 seed rows, `CLEAN` reconciliation) is SUITABLE and RECOMMENDED as the clean production baseline**, subject to your explicit confirmation that no offline/external-machine business database exists.
- **Note for Staging Testing:** During isolated staging migration testing on a Neon staging branch, we recommend testing **both** (a) clean baseline `SRC-1` migration and (b) an isolated copy of `SRC-4` (`ui_enterprise_uat.db`, 41 tables, deals/payments/reversals/GL/audit) in a separate disposable staging database so that full transactional + GL migration mechanics are also verified against real Neon PostgreSQL 17 before any production cutover.

---

## 4. Fernet Key Separation & Isolated Restore Verification (COMPLETE — ZERO KEY EXPOSURE)

Both co-located key files (`vault_fernet_key_local_only.txt` in `scratch/protected_cutover_backups/` and `backup_key_for_isolated_verification_only.txt` in `scratch/protected_pre_audit_backups/`) were securely separated outside the backup directories and outside the Git repository, with **zero key material printed or logged**:

| Control / Verification Check | Result | Evidence |
|---|---|---|
| Separated Key Directory | **`C:\Users\muzan\.arkanos_keys`** | Outside Git repo (`c:\Users\muzan\Downloads\a`) AND outside backup vault directories |
| NTFS Access Controls (`icacls`) | **OWNER-ONLY (`ACL_RESTRICTED_OWNER_ONLY`)** | Inheritance removed (`/inheritance:r`), granted exclusively to local user account (`muzan`) on both directory and key files |
| Separated Key Files Created | `cutover_vault_fernet.key` & `pre_audit_vault_fernet.key` | Byte-for-byte SHA-256 copy verified before any deletion |
| Isolated Restore Test (Cutover Vault — 7 Archives) | **`7 / 7 PASSED`** | Restored all 7 `.db.enc` archives into isolated temp dir using ONLY `C:\Users\muzan\.arkanos_keys\cutover_vault_fernet.key`: `integrity = ok`, `sha256_verified = true`, `fk_errors = 0`, 100% table parity (`36`/`41`/`14` tables) |
| Isolated Restore Test (Pre-Audit Vault — 2 Archives) | **`2 / 2 PASSED`** | Restored both `.db.enc` archives using ONLY `C:\Users\muzan\.arkanos_keys\pre_audit_vault_fernet.key`: `integrity = ok`, `sha256_verified = true`, `fk_errors = 0` |
| Removal of Co-Located Key Files | **REMOVED ONLY AFTER RESTORE SUCCEEDED** | `remaining_key_files_in_backup_dir: []` in BOTH `protected_cutover_backups/` and `protected_pre_audit_backups/` |
| Key Material Exposure Check | **`key_material_exposed: false`** | Zero key characters printed to stdout, logs, Git, or reports |
| Original Workspace SQLite Immutability | **100% UNCHANGED** | `arkanos_energy_v4.db` and `backups/*.db` SHA-256 digests unchanged |

*(Production operational note: For long-term disaster recovery beyond this workstation, copy the two `.key` files into an external password manager / hardware secret vault so single-host failure cannot lose both backups and keys.)*

---

## 5. Production Data-Entry Freeze Assessment & Actionable Plan (NOT YET APPLIED)

> **HONESTY DISCLOSURE:** Production (`https://arkanos-energy-os-v5.vercel.app/`, commit `1cb3403`) is **NOT YET FROZEN**. No code, environment variable, or Vercel setting has been changed. The plan below is separately actionable only upon your explicit authorization.

### 5.1 Mutating Transaction-Entry Functions to Disable During Freeze
All state-changing business and financial API endpoints in `arkanos_energy_os_v5_0.py` must be blocked server-side (not merely hidden in UI) whenever `ARKANOS_READ_ONLY_FREEZE=1` is set:
- **Financial & Accounting Writes:** `POST /api/accounts`, `POST /api/accounts/{id}/toggle`, `POST /api/accounts/transfer`, `POST /api/accounts/reservations`, `POST /api/accounts/reservations/{id}/resolve`, `POST /api/payments`, `POST /api/payments/{id}/approve`, `POST /api/payments/{id}/reject`, `POST /api/payments/{id}/reverse`, `POST /api/finance/settlements`, `POST /api/holding/transfer`, `POST /api/fx`, `POST /api/gl/accounts`, `POST /api/gl/entries`, `POST /api/gl/opening-balances`, `POST /api/gl/periods/{period}/close`, `POST /api/gl/bank-reconciliation`, `POST /api/gl/fx-revaluation`, `POST /api/gl/reconcile/run`, `POST /api/gl/reconstruct-balances`, `POST /api/gl/outbox/process`, `POST /api/gl/outbox/{id}/replay`.
- **Commercial, Fleet & Operational Writes:** `POST /api/suppliers`, `POST /api/deals`, `PATCH /api/deals/{id}`, `POST /api/trucks`, `POST /api/trips`, `POST /api/trips/{id}/deliver`, `POST /api/maintenance`, `POST /webhook/whatsapp`, `POST /api/data/*` (writes), `POST /api/users*` (writes), `POST /api/security/anomalies/{id}/status`.

### 5.2 Authorized Read-Only Access Preserved During Freeze
The freeze middleware MUST continue permitting:
- Authentication lifecycle required for read-only inspection & export: `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`.
- All `GET` endpoints: `/`, `/api/health`, `/api/health/live`, `/api/health/ready`, `/api/dashboard`, `/api/finance`, `/api/accounts`, `/api/payments`, `/api/payments/export` (CSV export), `/api/payments/{id}/voucher`, `/api/statements`, `/api/deals`, `/api/suppliers`, `/api/trucks`, `/api/trips`, `/api/gl/trial-balance`, `/api/gl/financial-statements`, `/api/audit/verify`, `/api/alerts`.

### 5.3 User Notification & Anti-Accidental-Mutation Design
- **Server-Side Enforcement (`security_middleware`):** When `ARKANOS_READ_ONLY_FREEZE=1`, any `POST`/`PUT`/`PATCH`/`DELETE` request outside the auth allowlist (`/api/auth/login`, `/api/auth/logout`, `/api/auth/refresh`) immediately returns **`HTTP 503 Service Unavailable`** with JSON `{"detail": "النظام في وضع القراءة فقط للصيانة وترحيل قاعدة البيانات — تم إيقاف الإدخال مؤقتاً", "error_code": "READ_ONLY_MAINTENANCE_FREEZE", "read_only": true}` and header `X-Arkanos-Read-Only: true`.
- **UI Banner (`ui_frontend.py`):** Display a prominent top warning banner (*"Read-Only Maintenance Mode — Database Migration in Progress; New Entries Temporarily Disabled"*) and disable form submit buttons while keeping tables, reports, vouchers, and CSV export buttons active.
- **No Destructive Paths:** Zero `DELETE`/`DROP`/`TRUNCATE` endpoints exist in the API; blocking all mutating verbs at middleware level guarantees zero accidental record modification or deletion.
- **Immediate Zero-Deploy Interim Option (Before Any Code Push):** Communicate an operational freeze notice to all users directly, OR temporarily enable Vercel Deployment Protection (Vercel Authentication / Password Protection) on `arkanos-energy-os-v5` until Neon cutover is complete.

### 5.4 Verification Procedure After Freeze Activation (Once Authorized)
1. Confirm `GET /api/health` returns `200 OK` with `"read_only_freeze": true`.
2. Confirm authorized `GET /api/finance`, `GET /api/payments`, and `GET /api/payments/export` return `200 OK`.
3. Confirm `POST /api/deals`, `POST /api/payments`, and `POST /webhook/whatsapp` return **`503`** with `error_code: "READ_ONLY_MAINTENANCE_FREEZE"` and header `X-Arkanos-Read-Only: true`.
4. Confirm row counts in `deals` and `payments` remain completely unchanged before and after blocked write probes.

---

## 6. Staging Entry Criteria Checklist (Section 4)

| # | Staging Entry Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Authoritative source identified or clean baseline explicitly approved | **READY FOR OWNER APPROVAL (`SRC-1` Recommended)** | Comprehensive local + GitHub + Vercel + direct Neon SQL search confirmed `0` external/Neon business records; `SRC-1` clean baseline recommended (pending owner confirmation no offline external `.db` exists) |
| 2 | Immutable source backups verified | **PASSED** | All 7 local SQLite DBs backed up, Fernet-encrypted, SHA-256 verified; original source SHA-256 unchanged |
| 3 | Encryption key safely separated | **PASSED** | Separated to `C:\Users\muzan\.arkanos_keys\` (owner-only NTFS ACL, outside Git & backup dirs); co-located keys removed |
| 4 | Restore test successful | **PASSED** | `9 / 9` encrypted archives restored cleanly using separated keys (`integrity = ok`, `0` FK errors) |
| 5 | Financial reconciliation completed | **PASSED** | `CLEAN` across all 7 isolated SQLite copies (line-level GL, functional USD, deals, reversals, transitions, projections) |
| 6 | No unresolved critical data discrepancies | **PASSED** | `0` unbalanced GL entries, `0` orphans, `0` duplicate vouchers; 4 distinct UAT/seed lineages strictly isolated |
| 7 | Dedicated Neon staging environment identified | **PASSED** | `neon-lightBlue-tree` (`lively-mode-52955420`), PostgreSQL 17, unconnected, verified `0` user tables via direct SQL |
| 8 | Production remains untouched | **PASSED** | Zero Vercel edits, zero Git pushes, zero Neon writes, zero original file mutations |

---

## 7. Outstanding Risks & Limitations

1. **Production Still Unfrozen on Ephemeral `/tmp` (CRITICAL if live users exist):** `https://arkanos-energy-os-v5.vercel.app/` (commit `1cb3403`) still accepts writes to `/tmp/arkanos_energy_v5.db` and retains `cc25369` session weaknesses until you authorize freezing or upgrading production.
2. **Offline / Off-Machine Data Cannot Be Ruled Out Automatically:** Only the user can confirm no external business database exists on another laptop/server/drive.
3. **Plaintext Workspace UAT Backups (`backups/*.db`):** Pre-existing `backups/*.db` files remain unencrypted (`encrypted: false`) per the non-modification rule; archive or remove them only after staging/production acceptance.
4. **PostgreSQL 17 Compatibility Validation Needed in Staging:** Local Docker tests ran against **PostgreSQL 16**, whereas Neon `lively-mode-52955420` runs **PostgreSQL 17**. Staging migration testing on a Neon PG17 branch will directly verify `migrations/001`–`004` and `arkanos_energy_os_v5_0:app` on **PostgreSQL 17**.

---

## 8. Final Staging Readiness Decision

### **`READY FOR STAGING MIGRATION TESTING`**

All technical pre-staging safety gates — comprehensive data discovery, direct read-only Neon SQL verification (`lively-mode-52955420` confirmed PostgreSQL 17 with `0` user tables), immutable backups, owner-only Fernet key separation (`9 / 9` isolated restores verified with zero key exposure), `CLEAN` financial reconciliation, and zero production mutation — have **PASSED**.

**Two Actions Awaiting Your Explicit Approval Before Proceeding:**
1. Confirm **`SRC-1` (`arkanos_energy_v4.db`) clean baseline** (confirming no off-machine real business database exists) and authorize **isolated staging migration testing** on a new Neon staging branch under `lively-mode-52955420` (PostgreSQL 17) — without touching Vercel production.
2. Confirm whether you want to apply the **Production Data-Entry Freeze** (Section 5) on Vercel while staging testing is underway.
