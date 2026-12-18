# ARKANOS ENERGY OS v5.0-ENTERPRISE
# REAL DATA DISCOVERY, FORENSIC AUDIT & ZERO-LOSS RECOVERY REPORT

**Audit Date (UTC):** 2026-12-18T19:15:00Z  
**Execution Mode:** Strictly Read-Only Forensic Discovery, Integrity Verification & Isolated Restoration Testing  
**Zero-Mutation Verification:** Zero production records modified, zero original backups overwritten, zero Neon branches altered, zero commits pushed to `main`, zero deployments triggered.  
**Final Go / No-Go Decision:** **`NO-GO`** *(Authoritative production data source unresolved; Vercel production currently runs on ephemeral `/tmp` SQLite with zero attached database; Neon cluster internals require direct inspection before any migration or cutover).*

---

## 1. Executive Summary

- **Where Data Currently Exists:**
  - **Vercel Production (`https://arkanos-energy-os-v5.vercel.app/`):** Confirmed via live read-only Vercel Dashboard inspection to have **NO connected database or persistent storage** and **NO `DATABASE_URL` / `POSTGRES_URL` / `ARKANOS_DATABASE_URL` / `ARKANOS_DB` environment variables**. At runtime, commit `1cb3403` silently falls back to ephemeral, instance-local `/tmp/arkanos_energy_v5.db`.
  - **Neon Team Storage (`muzansiddigs-projects`):** Two Neon Free Plan stores exist at the Vercel team level (`neon-teal-window` connected to unrelated `v0-ai-library`, and `neon-lightBlue-tree` unconnected, `31 MB / 500 MB`, `0 hours` compute). **Direct Neon SQL/branch internals were NOT inspected** (no Neon credentials or SQL session available in this environment).
  - **GitHub (`https://github.com/muzansiddig/arkanos-energy-os-v5`):** Contains **ZERO** database, backup, dump, or CSV data files across all 3 commits (`f0fe676`, `cc25369`, `1cb3403`); contains only PostgreSQL DDL migrations `001`–`004`.
  - **Local Workspace & Scratch Storage:** **7 SQLite databases (`SRC-1`–`SRC-7`)** were discovered across **4 distinct, independently seeded lineages** created during `2026-12-17` to `2026-12-18` development/UAT sessions, plus **2 pre-existing workspace backup manifests** (verified **UNENCRYPTED**, `encrypted: false`) and **7 newly created Fernet-encrypted, restore-verified archival copies** stored outside the workspace.
- **Which Sources Contain Operational/Financial Records:**
  - `SRC-1` (`arkanos_energy_v4.db`) and `SRC-7` (`vercel_boot_test.db`) contain **seed defaults only** (`0` deals, `0` payments, `0` GL entries).
  - `SRC-2`/`SRC-5` (Lineage B), `SRC-3`/`SRC-4` (Lineage C), and `SRC-6` (Lineage D) contain non-empty deals, payments, and (for B & C) balanced double-entry GL records created during local UAT sessions. **No external live business ledger was found on disk.**
- **Production Data Recoverability & Data Loss Assessment:**
  - **Any records entered directly into `https://arkanos-energy-os-v5.vercel.app/`** (76 function invocations over the past 6 hours across 3 production deployments `f0fe676` → `cc25369` → `1cb3403`) were written to ephemeral serverless `/tmp` and **ARE NOT RECOVERABLE** after container recycling or redeployment.
  - **Data loss remains actively possible** for any new user writes on the live Vercel URL until Neon PostgreSQL is attached and the hardened production build (which disables `/tmp` SQLite fallback) is deployed.

---

## 2. Data Source Discovery (Phase 1 — All Environments)

| Source ID | Environment / Location | Type | Inspection Status | Evidence / Key Finding |
|---|---|---|---|---|
| `VRC-PROD` | `https://vercel.com/muzansiddigs-projects/arkanos-energy-os-v5` | Vercel Production (`main` @ `1cb3403`, `dpl_4JMR2KzcxxejkUjSrvJLrWxHqMin`) | **INSPECTED (Read-Only Dashboard)** | Ready (`18 Dec 2026 19:37:34 EET`). **0 storage integrations.** Only 4 env vars present (`ARKANOS_CEO_PASS`, `ARKANOS_ACC_PASS`, `ARKANOS_BROKER_PASS`, `ARKANOS_OPS_PASS`). All DB/session/env vars (`DATABASE_URL`, `POSTGRES_URL`, `ARKANOS_DATABASE_URL`, `ARKANOS_ENV`, `ARKANOS_SESSION_SECRET`, `ARKANOS_DB`) are **ABSENT**. |
| `VRC-HIST` | Vercel Deployments `cUFnUHMc...` (`cc25369`) & `7ZG94XuM...` (`f0fe676`) | Historical Vercel Production Deployments | **INSPECTED (Read-Only Dashboard)** | Deployed `19:21:04 EET` and `19:16:35 EET` on `18 Dec 2026`; same zero-storage project config. |
| `NEON-1` | Vercel Team Store `neon-teal-window` (`Neon ID: silent-truth-24685808`) | Neon PostgreSQL (Free Plan) | **METADATA ONLY / INTERNALS NOT INSPECTED** | Connected to unrelated project `v0-ai-library` (`31 MB / 500 MB`, `0h` compute). Branches/schemas/rows **NOT INSPECTED** (no Neon credentials). |
| `NEON-2` | Vercel Team Store `neon-lightBlue-tree` (`Neon ID: lively-mode-52955420`) | Neon PostgreSQL (Free Plan) | **METADATA ONLY / INTERNALS NOT INSPECTED** | **Unconnected** (`No connections yet`), Available (`31 MB / 500 MB`, `0h` compute). Potential unused or candidate Neon store; branches/schemas/rows **NOT INSPECTED** (no Neon credentials). |
| `TEAM-OTH` | `supabase-orange-book` (Suspended), `muzanali` (Supabase), `v0-ai-library-blob` (Blob) | Team Storage (Unrelated Projects) | **METADATA ONLY** | Connected to `nasa93-cost-estimator` and `v0-ai-library`; none linked to ARKANOS. |
| `GH-REPO` | `https://github.com/muzansiddig/arkanos-energy-os-v5` | GitHub Repository (`main`) | **FULLY INSPECTED (`git rev-list --all --objects`)** | 3 commits, 1 branch, 0 tags. **0 DB/backup/CSV files** in entire git history; only SQL migrations `001`–`004`. |
| `ZIP-DELIV` | [ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip](file:///c:/Users/muzan/Downloads/a/ARKANOS_ENERGY_OS_v5_0_ENTERPRISE_DELIVERY.zip) | Delivery Archive (`492,751 B`) | **FULLY INSPECTED** | Contains code/docs + `migrations/001..004.sql`; **0 DB/backup/CSV files**. |
| `UPL-FILES` | `.user_uploaded/` (4 files) | User Uploaded Artifacts | **FULLY INSPECTED** | Python/Markdown/requirements source files only; **0 DB files**. |
| `SRC-1` | [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) | Local SQLite 3.49.1 (+ `0 B` WAL, `32 KB` SHM) | **FULLY INSPECTED (`?mode=ro`)** | Seed baseline only (`45` rows across 36 tables; `0` deals/payments/GL). |
| `SRC-2` | [backups/arkanos_energy_20261218_015601_427488.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_015601_427488.db) | Local Workspace Backup (**UNENCRYPTED**, `encrypted: false`) | **FULLY INSPECTED (`?mode=ro` + Manifest Verified)** | SHA-256 matches `.manifest.json`; Gold UI UAT lineage (`61` rows, 1 deal, 1 payment, 1 balanced GL entry). |
| `SRC-3` | [backups/arkanos_energy_20261218_145417_126910.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_145417_126910.db) | Local Workspace Backup (**UNENCRYPTED**, `encrypted: false`) | **FULLY INSPECTED (`?mode=ro` + Manifest Verified)** | SHA-256 matches `.manifest.json`; Enterprise UI UAT lineage (`80` rows, 1 deal, 2 payments, 2 balanced GL entries). |
| `SRC-4` | `scratch/ui_enterprise_uat.db` | Local Preview DB (mounted by `:8099`) | **FULLY INSPECTED (`?mode=ro`)** | Same financial lineage as `SRC-3`, upgraded to 41 tables (`87` rows, +2 audit logs, +1 checkpoint, +4 balance projections). |
| `SRC-5` | `scratch/ui_gold_preview.db` | Local Scratch UAT DB | **FULLY INSPECTED (`?mode=ro`)** | Same financial lineage as `SRC-2` (`62` rows, +1 audit log). |
| `SRC-6` | `scratch/uat_v5.db` | Local Scratch Legacy Pre-GL v5.0 DB | **FULLY INSPECTED (`?mode=ro`)** | Legacy 14-table schema (`40` rows, 1 supplier, 1 deal, 4 payments, 1 truck, 1 trip, `0` GL tables). |
| `SRC-7` | `scratch/vercel_boot_test.db` | Local Scratch Boot Smoke DB | **FULLY INSPECTED (`?mode=ro`)** | Seed baseline only (`49` rows across 41 tables; `0` deals/payments/GL). |

---

## 3. Forensic Database Inventory (Phase 2 — Aggregated Counts & Masked Identifiers)

All 7 local SQLite databases passed `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0 errors`, `orphans = 0`, `wal_size_bytes = 0` (zero uncheckpointed WAL frames), and `audit_chain.ok = true` (100% continuous SHA-256 hash chain; zero discontinuities).

| Metric / Table | `SRC-1` (v4.db) | `SRC-2` (bk 01:56) | `SRC-3` (bk 14:54) | `SRC-4` (ent_uat) | `SRC-5` (gold_uat) | `SRC-6` (uat_v5) | `SRC-7` (boot_test) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Engine** | SQLite 3.49.1 | SQLite 3.49.1 | SQLite 3.49.1 | SQLite 3.49.1 | SQLite 3.49.1 | SQLite 3.49.1 | SQLite 3.49.1 |
| **Size (Bytes)** | 376,832 | 380,928 | 380,928 | 442,368 | 380,928 | 147,456 | 438,272 |
| **Modified (UTC)** | `12-17 23:49:43` | `12-17 23:56:01` | `12-18 12:54:17` | `12-18 17:00:56` | `12-17 23:56:01` | `12-17 22:30:39` | `12-18 17:12:25` |
| **SHA-256 (Prefix)** | `deb9191b5cae...` | `b9514f599cc6...` | `1b6f8f4997a7...` | `9aec54f8905b...` | `e56defc15d91...` | `1c8174e8dd1d...` | `ba83f065d303...` |
| **Tables / Indexes** | 36 / 45 | 36 / 46 | 36 / 46 | 41 / 54 | 36 / 46 | 14 / 17 | 41 / 53 |
| **Total Rows** | 45 | 61 | 80 | 87 | 62 | 40 | 49 |
| **Schema Version** | `5.0.0` | `5.0.0` | `5.0.0` | `5.0.0` | `5.0.0` | `5.0.0` | `5.0.0` |
| `users` | 4 | 4 | 4 | 4 | 4 | 4 | 4 |
| `suppliers` | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| `payment_accounts` | 4 | 4 | 4 | 4 | 4 | 5 | 4 |
| `deals` | 0 | 1 | 1 | 1 | 1 | 1 | 0 |
| `trucks` / `trips` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 1 | 0 / 0 |
| `payments` | 0 | 1 | 2 | 2 | 1 | 4 | 0 |
| `holding_transfers` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `fx_rates` / `fx_snapshots` | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 0 | 3 / 3 |
| `gl_accounts` | 15 | 15 | 15 | 15 | 15 | 0 | 15 |
| `gl_fiscal_periods` | 0 | 1 | 1 | 1 | 1 | 0 | 0 |
| `gl_journal_entries` / `lines` | 0 / 0 | 1 / 2 | 2 / 4 | 2 / 4 | 1 / 2 | 0 / 0 | 0 / 0 |
| `gl_reversal_allocations` | 0 | 0 | 1 | 1 | 0 | 0 | 0 |
| `account_balance_projections` | 0 | 0 | 0 | 4 | 0 | 0 | 4 |
| `financial_outbox` | 0 | 2 | 5 | 5 | 2 | 0 | 0 |
| `idempotency_keys` | 0 | 1 | 3 | 3 | 1 | 7 | 0 |
| `user_sessions` | 0 | 1 | 1 | 1 | 1 | 0 | 0 |
| `audit_logs` (`chain ok`) | 0 (`ok`) | 4 (`ok`) | 11 (`ok`) | 13 (`ok`) | 5 (`ok`) | 11 (`ok`) | 0 (`ok`) |
| `audit_checkpoints` | 0 | 1 | 0 | 1 | 1 | 0 | 0 |
| `security_anomalies` | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **GL Balanced (`Dr == Cr`)** | N/A | **YES** (`250,000`) | **YES** (`1,200,000`) | **YES** (`1,200,000`) | **YES** (`250,000`) | No GL | N/A |

**Existing Workspace Backup Manifests Audit (Phase 5 Honesty Check):**
- `backups/arkanos_energy_20261218_015601_427488.db.manifest.json`: SHA-256 **MATCHES**, **`encrypted: false` (`algorithm: "none"`)** — plaintext unencrypted SQLite backup.
- `backups/arkanos_energy_20261218_145417_126910.db.manifest.json`: SHA-256 **MATCHES**, **`encrypted: false` (`algorithm: "none"`)** — plaintext unencrypted SQLite backup.
- **Preservation Copies Created Outside Production Runtime:** All 7 databases (`SRC-1`–`SRC-7`) now have independent **Fernet AES-128-CBC/HMAC-SHA256 encrypted** `.db.enc` + `.manifest.json` archival copies in `scratch/protected_cutover_backups/`, each independently restored into an isolated temp DB with `integrity_check = ok`, `0` FK errors, and `100%` table-count parity.

---

## 4. Production Persistence Analysis (Phase 3)

Tracing [arkanos_energy_os_v5_0.py](file:///c:/Users/muzan/Downloads/a/arkanos_energy_os_v5_0.py) + [db_layer.py](file:///c:/Users/muzan/Downloads/a/db_layer.py) against the verified live Vercel project configuration (`VRC-PROD`, commit `1cb3403`):

1. **Actual Runtime Backend:** **SQLite** (NOT PostgreSQL). Confirmed because `ARKANOS_DATABASE_URL`, `DATABASE_URL`, `POSTGRES_URL`, and `POSTGRES_URL_NON_POOLING` are **all ABSENT** in Vercel Settings → Environment Variables, and Vercel Storage shows **No Integrations Detected**.
2. **Actual SQLite Path at Runtime:** Because Vercel sets `VERCEL=1` and `ARKANOS_DB` is **ABSENT**, line 118 resolves to **`/tmp/arkanos_energy_v5.db`** (and backups to `/tmp/arkanos_backups`).
3. **Persistence Across Invocations, Instances & Restarts:**
   - **Within a single warm serverless lambda:** `/tmp/arkanos_energy_v5.db` survives temporarily while that container stays warm.
   - **Across concurrent serverless instances:** Each instance has its **own isolated `/tmp/arkanos_energy_v5.db`** — concurrent users hit diverging local files!
   - **Across cold starts, idle eviction, or redeployments (`f0fe676` → `cc25369` → `1cb3403`):** `/tmp` is **permanently destroyed** and re-seeded empty!
4. **Why `/api/health` Returned `200 OK`:** A `200 OK` health check on commit `1cb3403` only proves the container executed `SELECT 1` against its local ephemeral `/tmp` file — it does **NOT** prove durable storage or presence of real business data. (Our local hardened code adds `storage_mode`, `durable_multi_instance`, and startup failure in production when PostgreSQL is missing, but is NOT deployed yet per strict boundaries.)

---

## 5. Cross-Source Reconciliation Results (Phase 4)

Record-by-record primary-key (`DEAL#id`, `PAY#id(voucher)`, `JE#id(entry_no)`, `username`) comparison across all 7 databases proved **4 completely independent seed lineages** (NOT incremental versions of one production database):

| Comparison Pair | Financial Entities Identical? | Exact Record-Level Discrepancies | Classification |
|---|---|---|---|
| `SRC-2` (`bk 01:56`) vs `SRC-5` (`ui_gold_preview`) | **YES (100% identical)** | `SRC-5` has +1 `audit_logs` row (5 vs 4) after backup timestamp | **Expected operational change** (same Lineage B, seeded `01:45`) |
| `SRC-3` (`bk 14:54`) vs `SRC-4` (`ui_enterprise_uat`) | **YES (100% identical)** | `SRC-4` has +2 `audit_logs`, +1 `audit_checkpoints`, +4 `account_balance_projections` (41-table schema upgrade) | **Expected operational change** (same Lineage C, seeded `14:21`) |
| `SRC-1` (`v4.db`) vs `SRC-7` (`vercel_boot_test`) | **YES (`0` transactions each)** | `users.created_at` differs (`01:49` vs `19:12`); `SRC-7` has +4 `account_balance_projections` | **Expected independent seed baselines** (Lineage A) |
| `SRC-2` (Lineage B) vs `SRC-3` (Lineage C) | **NO (Conflicting PKs)** | `DEAL#1`, `PAY#1(RV-000001)` (`250,000` CONFIRMED vs `600,000` REVERSED), `JE#1`, and `users.created_at` (`01:45` vs `14:21`) all differ completely | **Separate independent UAT databases — MUST NOT be merged!** |
| `SRC-3` (Lineage C) vs `SRC-6` (Lineage D) | **NO (Conflicting PKs & Schema)** | `SRC-6` has 14 tables (`0` GL), `SUP#1`, 4 different payments (`300k/600k/700k/300k`), `users.created_at` `00:28` | **Separate legacy UAT database — MUST NOT be merged!** |
| `SRC-1` (`v4.db`) vs `SRC-4` (`ui_enterprise_uat`) | **NO** | `SRC-1` has `0` deals/payments/GL; `SRC-4` has `DEAL#1`, `PAY#1..2`, `JE#1..2` | **Unreconciled competing candidates (seed vs UAT)** |

---

## 6. Authoritative Database Decision (Phase 6 — STOP)

**Authoritative Source: UNRESOLVED — STOPPED PER PHASE 6 RULE.**

Evidence does **NOT** justify arbitrarily declaring any of `SRC-1`–`SRC-7` as the live production financial ledger because:
1. All 7 local SQLite files trace to `2026-12-17`/`2026-12-18` development/UAT sessions across 4 conflicting lineages (`SRC-1/7` seed-only, `SRC-2/5` Gold UAT, `SRC-3/4` Enterprise UAT, `SRC-6` Legacy UAT).
2. Live Vercel production (`VRC-PROD`) has no attached database (`DATABASE_URL`/`POSTGRES_URL` absent) and runs on ephemeral `/tmp`.
3. Unconnected Neon store `neon-lightBlue-tree` (`lively-mode-52955420`) exists in Vercel Team Storage (`31 MB / 500 MB`) and its branches/tables could **not** be directly inspected without Neon credentials.

**Additional Evidence Required From Business Owner:**
1. Confirm whether any real business data exists in a `.db`/backup file outside `c:\Users\muzan\Downloads\a` OR inside Neon store `neon-lightBlue-tree` (`lively-mode-52955420`).
2. Explicitly designate **which single source** is authoritative: (a) clean production launch from seed baseline (`SRC-1`), (b) one specific existing SQLite candidate (`SRC-4` or `SRC-5` or `SRC-6`), or (c) an external recovery `.db` file provided by the owner.

---

## 7. Data Loss & Security Risks

| Risk | Severity | Details |
|---|---|---|
| Live Vercel `/tmp` ephemeral financial persistence | **CRITICAL** | Any financial record entered on `https://arkanos-energy-os-v5.vercel.app/` is silently lost on container restart, cold start, or redeployment; concurrent instances diverge. |
| Deployed commit `1cb3403` still contains `cc25369` session flaws | **CRITICAL** | Live production still has the hardcoded `"arkanos-vercel-ephemeral-session-key"` fallback & stateless logout bypass (`DEF-PRD-01`/`DEF-PRD-02`), already fixed locally but not yet authorized for push/deploy. |
| Pre-existing workspace backups in `backups/` are unencrypted | **HIGH** | Both `backups/*.db` files have `encrypted: false` (`algorithm: "none"`). Must be encrypted at rest or moved to protected storage if they contain sensitive data. |
| Uninspected Neon team store (`neon-lightBlue-tree`) | **MEDIUM** | Exists unconnected in `muzansiddigs-projects`; must be inspected read-only in Neon Console before attaching or migrating so no prior project data is accidentally overwritten. |
| Missing production secrets in Vercel | **HIGH** | `ARKANOS_ENV`, `ARKANOS_SESSION_SECRET`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_WEBHOOK_SECRET`, and `ARKANOS_BACKUP_KEY` are all absent on Vercel. |

---

## 8. Step-by-Step Zero-Loss Recovery Plan

1. **Freeze Live Writes on Ephemeral URL:** Notify users not to enter live financial records on `https://arkanos-energy-os-v5.vercel.app/` until Neon PostgreSQL cutover completes.
2. **Check Live Warm Instance (Optional Owner Action):** If any user entered records in the last few minutes on `arkanos-energy-os-v5.vercel.app`, log in as `ceo` and immediately export CSV reports (`/api/payments/export`, `/api/deals`, etc.) while the warm container is alive.
3. **Inspect Neon Console Read-Only:** Open Neon project `lively-mode-52955420` (`neon-lightBlue-tree`) in the Neon Console to confirm whether it is empty (`31 MB` default base) or contains any existing tables/branches.
4. **Lock Authoritative Source Snapshot:** Once the owner confirms the authoritative `.db` file (or clean seed start), preserve its SHA-256 and retain the Fernet-encrypted backup + `.manifest.json` outside the production runtime with the encryption key stored separately.

---

## 9. PostgreSQL Migration Plan (Phase 7 — Verified Locally on PG16)

All 4 PostgreSQL migrations ([001](file:///c:/Users/muzan/Downloads/a/migrations/001_v5_enterprise_postgres.sql), [002](file:///c:/Users/muzan/Downloads/a/migrations/002_v5_p0_financial_integrity_postgres.sql), [003](file:///c:/Users/muzan/Downloads/a/migrations/003_v5_financial_engine_hardening_postgres.sql), [004](file:///c:/Users/muzan/Downloads/a/migrations/004_v5_master_hardening_postgres.sql)) and [sqlite_to_postgres_migrator.py](file:///c:/Users/muzan/Downloads/a/sqlite_to_postgres_migrator.py) were dry-run verified on live **PostgreSQL 16** with **`0` dropped columns (`exceptions: []`)**, **`0` discrepancies**, exact PK/FK/Decimal/timestamp/GL/audit-tail parity, and aligned `BIGSERIAL` sequences.

**Controlled Execution Sequence (Only After Owner Authorization):**
1. Create an isolated Neon branch (or clean dedicated Neon database) — obtain both **Direct Non-Pooled URL** (`POSTGRES_URL_NON_POOLING` for `psql` migrations, `pg_dump`, and data migration) and **Pooled URL** (`DATABASE_URL` with `sslmode=require` for Vercel serverless traffic).
2. Run pre-migration encrypted backup + isolated restore check on the confirmed authoritative SQLite file.
3. Apply `migrations/001`, `002`, `003`, `004` via direct non-pooled URL (`psql "$POSTGRES_URL_NON_POOLING" -v ON_ERROR_STOP=1 -f ...`).
4. Run `python sqlite_to_postgres_migrator.py --sqlite "<authoritative.db>" --pg-url "$POSTGRES_URL_NON_POOLING" --backup-dir backups/pre_pg_migration` and require `exit 0`, `"ok": true`, `"exceptions": []`, `"discrepancy_count": 0`.
5. Run independent post-migration reconciliation (`--reconcile-only`) and verify Trial Balance (`Debits == Credits`), account net balances, FK integrity, and audit chain.
6. Configure required Vercel production environment variables (`ARKANOS_ENV=production`, `ARKANOS_COOKIE_SECURE=1`, `DATABASE_URL` pooled, `ARKANOS_SESSION_SECRET`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_WEBHOOK_SECRET`, `ARKANOS_BACKUP_KEY`, strong user passwords).
7. Authorize committing and pushing the verified local hardening changes to `main`, then verify `GET /api/health` returns `"storage_mode": "postgresql_durable"` and `"durable_multi_instance": true`, followed by multi-instance auth, write/read, GL balance, and restart checks.
8. **Rollback Plan:** Retain original SQLite source + Fernet-encrypted backup untouched; Neon branch point-in-time restore (`pg_restore` / branch reset) + Vercel instant deployment rollback.

---

## 10. Final Go / No-Go Decision

### **`NO-GO`**

Migration and production cutover are **HELD** until:
1. You confirm whether any real business data exists outside `c:\Users\muzan\Downloads\a` or inside Neon store `neon-lightBlue-tree` (`lively-mode-52955420`).
2. You explicitly select the single authoritative source (seed baseline `SRC-1`, a specific inventoried SQLite candidate, or an external `.db` file you supply).
3. You connect a dedicated Neon PostgreSQL database, provision the missing Vercel production secrets, and explicitly authorize executing the staged migration and deploying the hardened build.
