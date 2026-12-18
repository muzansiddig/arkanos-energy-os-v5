# ARKANOS ENERGY OS v5.0-ENTERPRISE
# REAL DATA PRESERVATION & CONTROLLED PRODUCTION CUTOVER REPORT (PHASES 1–9)

**Execution Timestamp (UTC):** 2026-12-18T18:42:09Z  
**Status:** **`STOPPED AT PHASE 1 / PHASE 3 HARD GATE — AWAITING AUTHORITATIVE DATA SOURCE CONFIRMATION & NEON POSTGRESQL CREDENTIALS`**  
**Production Safety Guarantee:** Zero original databases modified or deleted; zero production pushes (`git push` withheld); zero production deployments triggered; all 7 accessible SQLite databases Fernet-encrypted, SHA-256 verified, and isolate-restore verified.

---

## 1. Actual Authoritative Data Source Assessment (Phase 1 — HARD STOP #1)

A strict read-only (`?mode=ro`) audit of the workspace, backups, local scratch directories, environment variables, and live Vercel deployment established the following facts:

1. **Live Vercel Production `/tmp/arkanos_energy_v5.db` is INACCESSIBLE & EPHEMERAL:**
   - Live `https://arkanos-energy-os-v5.vercel.app/api/health` returned `200 OK` (`{"status":"ok","service":"ARKANOS ENERGY OS","version":"5.0-ENTERPRISE","db":"ok"}`), confirming it is still running prior commit `1cb3403` without Neon PostgreSQL attached.
   - Because Vercel serverless `/tmp` storage is instance-local, unshared, and discarded on container recycling, live `/tmp` data cannot be extracted via filesystem/SSH and **cannot be assumed recoverable or identical to local SQLite files**.
   - **Rule enforced:** Inaccessible production data was **NOT** invented or reconstructed.
2. **All 7 Accessible Local SQLite Files Audited (None Unambiguously Confirmed as External Live Business Ledger):**
   - [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) contains **seed baseline data only** (`0` deals, `0` suppliers, `0` payments, `0` GL entries).
   - The non-empty local SQLite copies contain distinct UAT/preview records (`UAT Mining Co`, `Al-Noor Gold Energy`, `Al-Nile Energy`) created during earlier testing sessions.
   - **Action Required Before Live Migration:** The business owner must explicitly confirm **which** SQLite database (one of the 7 inventoried files below, or another authoritative `.db` export provided by the user) is the **authoritative business source** to migrate into Neon PostgreSQL — or confirm whether Neon production should initialize cleanly from [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) seed baseline.

---

## 2. Complete Read-Only Data Inventory (All 7 Discovered SQLite Sources)

| # | Database File | Last Modified (UTC) | Size | Integrity / FK Errors | Tables / Rows | Business & Financial Totals by Currency |
|---|---|---|---|---|---|---|
| 1 | [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) | `2026-12-17T23:49:43Z` | `376,832 B` | `ok` / `0` | 36 / 45 | Seed only (`users=4`, `payment_accounts=4`, `fx_rates=3`, `gl_accounts=15`, `currency_registry=8`, `data_sources=6`; `$0.00` transactions) |
| 2 | [backups/arkanos_energy_20261218_015601_427488.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_015601_427488.db) | `2026-12-17T23:56:01Z` | `380,928 B` | `ok` / `0` | 36 / 61 | 1 deal (`Al-Noor Gold Energy`, `$20,000.00 USD`, paid `$2,500.00`), 1 CONFIRMED IN USD payment (`250,000` minor = `$2,500.00`), 1 balanced GL entry (`Dr $2,500.00 == Cr $2,500.00`) |
| 3 | `scratch/ui_gold_preview.db` | `2026-12-17T23:56:01Z` | `380,928 B` | `ok` / `0` | 36 / 62 | Same business data as #2 (+1 audit_log row: 5 vs 4) |
| 4 | [backups/arkanos_energy_20261218_145417_126910.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_145417_126910.db) | `2026-12-18T12:54:17Z` | `380,928 B` | `ok` / `0` | 36 / 80 | 1 deal (`Al-Nile Energy`, `$10,000.00 USD`, paid `$0.00`), 2 USD payments (`RV-000001` `$6,000.00 IN REVERSED`, `REV-000002` `$6,000.00 OUT CONFIRMED`; net `$0.00`), 2 balanced GL entries (`Dr $12,000.00 == Cr $12,000.00`), 1 reversal allocation |
| 5 | `scratch/ui_enterprise_uat.db` (served on `:8099`) | `2026-12-18T17:00:56Z` | `442,368 B` | `ok` / `0` | 41 / 87 | Same financial records as #4 upgraded to 41-table schema (`account_balance_projections=4`, `audit_logs=13`, `audit_checkpoints=1`) |
| 6 | `scratch/uat_v5.db` (legacy pre-GL schema) | `2026-12-17T22:30:39Z` | `147,456 B` | `ok` / `0` | 14 / 40 | 1 supplier (`UAT Refinery`), 1 deal (`UAT Mining Co`, `$20,000.00 USD`, paid `$6,000.00`), 4 USD payments (IN CONFIRMED `$6,000.00`, OUT CONFIRMED `$3,000.00`, OUT REJECTED `$7,000.00`, IN REVERSED `$3,000.00`), 1 truck, 1 trip; `0` GL tables |
| 7 | `scratch/vercel_boot_test.db` | `2026-12-18T17:12:25Z` | `438,272 B` | `ok` / `0` | 41 / 49 | Seed baseline only (`$0.00` transactions) |

- **Duplicate vouchers across all 7 DBs:** `0`
- **Unbalanced GL entries across all 7 DBs:** `0`
- **Foreign-key violations across all 7 DBs:** `0`

---

## 3. Backup & Restoration Verification Evidence (Phase 2 — COMPLETE)

Every single one of the **7 / 7** accessible SQLite databases was backed up via `backup_manager.py` (online `sqlite3.backup()` + Fernet AES-128-CBC/HMAC-SHA256 encryption + SHA-256 manifest) into `scratch/protected_cutover_backups/`, restored into an isolated temporary SQLite file, verified with `PRAGMA integrity_check = ok` and `PRAGMA foreign_key_check = []`, and checked for 100% table-count parity while proving original source SHA-256 digests remained unchanged:

| Source Label | Original Source SHA-256 (Verified Unchanged) | Encrypted Backup SHA-256 | Restore Integrity | FK Errors | Table Parity |
|---|---|---|---|---|---|
| `workspace_arkanos_energy_v4` | `deb9191b5cae69ca...53601c5f4e8504c` | `ed6e728d844ad949...24eee25b96dd8bb` | **`ok`** | `0` | **36/36 (45 rows)** |
| `backup_20261218_015601` | `b9514f599cc662e9...42b2e391a02800` | `3938fd8e98733733...0d7e64b195b3918` | **`ok`** | `0` | **36/36 (61 rows)** |
| `backup_20261218_145417` | `1b6f8f4997a7ad55...92ad2f0b56897` | `f53e26b585400728...65acb06b51c5da7d` | **`ok`** | `0` | **36/36 (80 rows)** |
| `scratch_ui_enterprise_uat` | `9aec54f8905b726e...02a03c924943d` | `3dc78940739aed2e...42c4709a2f843238` | **`ok`** | `0` | **41/41 (87 rows)** |
| `scratch_ui_gold_preview` | `e56defc15d91c3a4...b8bd3fc6979` | `a5ca3e9abda6f5ba...6a1b2a6a384d32d` | **`ok`** | `0` | **36/36 (62 rows)** |
| `scratch_uat_v5_legacy` | `1c8174e8dd1d564e...7ada90c69a68b33` | `449afe0a49e4fccb...69ab40fef6ac19f` | **`ok`** | `0` | **14/14 (40 rows)** |
| `scratch_vercel_boot_test` | `ba83f065d30318b9...355ffd4b753d1d` | `2601dce5ad6b55a2...57db616af44a74fd` | **`ok`** | `0` | **41/41 (49 rows)** |

- **Recovery Procedure:** Restore any source at any time using:
  ```bash
  ARKANOS_BACKUP_KEY="<vault-key>" python backup_manager.py restore --backup "<path-to-.db.enc>" --target "<isolated-target.db>"
  ```

---

## 4. Isolated PostgreSQL 16 Dry-Run Migration Results (Phases 4 & 5 Dry-Run — COMPLETE; Live Neon BLOCKED)

Before stopping on the missing Neon credentials, an isolated local **PostgreSQL 16 (`postgres:16-alpine`)** dry-run executed `migrations/001`–`004` + [sqlite_to_postgres_migrator.py](file:///c:/Users/muzan/Downloads/a/sqlite_to_postgres_migrator.py) against actual on-disk SQLite databases (`arkanos_energy_v4.db` and `ui_enterprise_uat.db`, opened read-only).

- **Schema Parity Defect Caught & Fixed During Dry-Run:** Initial dry-run detected 4 SQLite data-platform columns (`data_sources.upstream_origin`, `canonical_market_data.effective_at`, `ingested_at_utc`, `processed_at_utc`) missing in PostgreSQL DDL. Added idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements to [004_v5_master_hardening_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/004_v5_master_hardening_postgres.sql) and re-ran dry-run cleanly.
- **Re-Run Dry-Run Result:**
  - `workspace_arkanos_energy_v4` → PG16: **`ok: true`**, `exceptions: []`, `transformations: []`, `discrepancy_count: 0`, 35/35 common tables matched, source SHA-256 unchanged.
  - `scratch_ui_enterprise_uat` → PG16: **`ok: true`**, `exceptions: []`, `discrepancy_count: 0`, all 20 non-empty tables matched (`users=4`, `deals=1`, `payments=2`, `gl_journal_entries=2`, `gl_journal_lines=4`, `gl_reversal_allocations=1`, `audit_logs=13`, `audit_checkpoints=1`, `financial_outbox=5`, `account_balance_projections=4`), source SHA-256 unchanged.

---

## 5. Independent Reconciliation Results (Phase 6 Dry-Run — PASS; Live Neon BLOCKED)

On the isolated PG16 dry-run for `ui_enterprise_uat.db`:
- **Table Record Counts & PK Coverage:** `100% match`, `missing_pks: []`, `extra_pks: []`.
- **Payments by Currency/Status/Direction:** `USD OUT CONFIRMED = 600,000 minor ($6,000.00)`, `USD IN REVERSED = 600,000 minor ($6,000.00)` — exact match.
- **Account Net Balances:** Account `#1 (USD) = 0 minor ($0.00)` — exact match.
- **GL Trial Balance (Debits == Credits):** `USD POSTED cnt=2, Dr=1,200,000 == Cr=1,200,000` — balanced and exact match.
- **Deals Totals:** `USD cnt=1, paid_sum=0.00` — exact match.
- **Audit Chain Tail Hash:** `audit_tail_match: true`.

---

## 6. Financial Integrity Results

- Zero floating-point arithmetic in monetary paths (`Decimal` / `Money` / `BIGINT` minor units / PG `NUMERIC`).
- PostgreSQL `DEFERRABLE INITIALLY DEFERRED` double-entry balance trigger (`trg_gl_entry_balance_check`) validated every migrated journal entry atomically at `COMMIT`.
- Full regression suite (`65 / 65` pytest + `v4.3`) verified earlier on local SQLite & live PG16; `migrations/004` updated with 4 additive idempotent columns and verified on PG16.

---

## 7. PostgreSQL / Neon Configuration Status (Phase 3 — HARD STOP #2)

| Environment Variable | Current Local Status | Required for Production Cutover |
|---|---|---|
| `DATABASE_URL` | **`<UNSET>`** | Neon pooled connection string (`postgresql://...?sslmode=require`) |
| `POSTGRES_URL` | **`<UNSET>`** | Vercel Storage / Neon alias |
| `POSTGRES_URL_NON_POOLING` | **`<UNSET>`** | Direct Neon endpoint for running `psql` migrations `001`–`004` & `sqlite_to_postgres_migrator.py` |
| `ARKANOS_ENV` | **`<UNSET>`** | Must be set to `production` in Vercel |
| `ARKANOS_SESSION_SECRET` | **`<UNSET>`** | Generate `>= 32` random chars (distinct from all other keys/passwords) |
| `ARKANOS_AUDIT_SIGNING_KEY` | **`<UNSET>`** | Generate `>= 32` random chars |
| `ARKANOS_WEBHOOK_SECRET` | **`<UNSET>`** | Generate `>= 24` random chars |
| `ARKANOS_BACKUP_KEY` | **`<UNSET>`** | Generate via `python backup_manager.py keygen` |

---

## 8. Vercel Deployment Status (Phases 7 & 8 — HELD PENDING AUTHORIZATION)

- **Current Live Deployment:** `https://arkanos-energy-os-v5.vercel.app/` is live (`HTTP 200` on `/api/health`) on prior commit `1cb3403` (ephemeral `/tmp` SQLite, pre-hardening).
- **Local Verified Hardening Branch State:** Ready locally on `main` (uncommitted, unpushed) with all P0/P1 fixes (`DEF-PRD-01..12`), `004` zero-dropped-column parity, and [sqlite_to_postgres_migrator.py](file:///c:/Users/muzan/Downloads/a/sqlite_to_postgres_migrator.py).
- **Not Executed (Per Strict Execution Boundaries):** No `git push`, no Vercel production deployment, no production traffic switch, no destructive database resets.

---

## 9. Remaining Risks & Exact Blockers Stopping Cutover

1. **BLOCKER 1 — Authoritative Data Source & Live Vercel `/tmp` Inaccessibility:** Cannot access Vercel's ephemeral `/tmp` filesystem, and none of the 7 local SQLite files is confirmed by the user as the authoritative production ledger.
2. **BLOCKER 2 — Missing Neon PostgreSQL Connection Credentials:** `DATABASE_URL` / `POSTGRES_URL` / `POSTGRES_URL_NON_POOLING` are not provisioned in this environment, so Phases 3–8 cannot execute against the actual Neon PostgreSQL database yet.
3. **Ephemeral Data Loss Risk While Uncutover:** Until Neon PostgreSQL is attached and the hardened build is deployed, any new records entered on `https://arkanos-energy-os-v5.vercel.app/` remain in ephemeral `/tmp`.

---

## 10. Final Production-Readiness Decision

**`BLOCKED — PENDING AUTHORITATIVE DATA SOURCE CONFIRMATION & NEON POSTGRESQL PROVISIONING`**

The migration pipeline (`001`–`004` + `sqlite_to_postgres_migrator.py`), backups (`7 / 7` encrypted & restore-verified), and hardened application code are **100% verified and ready for immediate staged execution** the moment you provide:
1. Confirmation of the **authoritative SQLite source file** (one of the 7 inventoried files, a separate production `.db` file you supply, or clean initialization from seed baseline).
2. Provisioning of **Neon PostgreSQL** (`DATABASE_URL` / `POSTGRES_URL_NON_POOLING`) and the required Vercel production environment variables.
3. Explicit authorization to run the staged Neon migration + commit/push the hardened release to `main`.
