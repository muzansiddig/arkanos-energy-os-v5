# ARKANOS ENERGY OS v5.0-ENTERPRISE
# FORENSIC DATA VALIDATION, AUTHORITATIVE SOURCE IDENTIFICATION & ZERO-LOSS RECOVERY DECISION

**Validation Date (UTC):** 2026-12-18T19:28:00Z  
**Execution Mode:** Strictly READ-ONLY Forensic Validation & Planning (All SQLite inspections executed on isolated temporary copies; original SHA-256 checksums verified unchanged before and after).  
**Authoritative Source Determination:** **`AUTHORITATIVE SOURCE: NOT IDENTIFIED`**  
**Final Decision (Section 12 Rules):** **`NO-GO`**

---

## 1. Executive Summary

An independent, adversarial validation of [FORENSIC_DATA_DISCOVERY_AND_RECOVERY_REPORT.md](file:///c:/Users/muzan/Downloads/a/docs/production_readiness/FORENSIC_DATA_DISCOVERY_AND_RECOVERY_REPORT.md) and all accessible environments (Vercel Dashboard, Vercel Storage Neon metadata, GitHub commit graph, local SQLite databases, WAL/SHM sidecars, workspace backup manifests, and Fernet encrypted archival copies) established the following facts:

1. **No Real Business Ledger Found on Disk:** Independent chronological audit-log forensics proved beyond doubt that **all 7 discovered local SQLite databases (`SRC-1`–`SRC-7`)** are either empty seed baselines (`SRC-1`, `SRC-7`) or short-lived automated UAT/preview datasets created on `2026-12-17`/`2026-12-18` (`SRC-2`/`SRC-5`, `SRC-3`/`SRC-4`, `SRC-6`). Exact `BACKUP_DB` audit timestamps mathematically prove `SRC-2` is an unencrypted snapshot of `SRC-5` (`01:56:01`) and `SRC-3` is an unencrypted snapshot of `SRC-4` (`14:54:17`).
2. **Vercel Production Runs Ephemeral `/tmp` SQLite — Actual Data Loss Is UNVERIFIED:** Direct inspection of exact deployed commit `1cb3403` (`arkanos_energy_os_v5_0.py` L117–118) and live Vercel project `arkanos-energy-os-v5` confirmed **zero storage integrations** and absence of `DATABASE_URL`/`POSTGRES_URL`/`ARKANOS_DATABASE_URL`/`ARKANOS_DB`. Thus production uses `/tmp/arkanos_energy_v5.db`. However, this audit **challenges and corrects** the prior report's overstatement: while **ephemeral storage risk is CRITICAL and VERIFIED**, **confirmed loss of real business records is UNVERIFIED** because runtime `/tmp` contents were never inspected and no direct proof shows real production writes occurred.
3. **Neon Stores Exist Since April 2025, Not Connected to ARKANOS, Internals Inaccessible:** Vercel Storage metadata confirmed `neon-lightBlue-tree` (`lively-mode-52955420`, created `4/18/25`, `cle1`, unconnected) and `neon-teal-window` (`silent-truth-24685808`, created `4/19/25`, `iad1`, connected to unrelated `v0-ai-library`). Both show `31 MB / 500 MB`, `0h` compute, and `"No results"` in Vercel's Data Editor, **but Neon Console (`console.neon.tech`) redirected to login (`NEON_CONSOLE_LOGIN_REQUIRED`)**, so branch states, database names, Postgres version, and SQL row counts remain **UNVERIFIED**.
4. **Independent Security Defect Caught in Local Backup Vault:** Although all 7 `.db.enc` archives in `scratch/protected_cutover_backups/` passed cryptographic Fernet header (`0x80`), wrong-key rejection, and SHA-256 validation, the decryption key file (`vault_fernet_key_local_only.txt`) was co-located in the **same directory** as the ciphertexts (**HIGH key-separation defect**), and both workspace backups in `backups/` remain **plaintext (`encrypted: false`)**.
5. **Financial Integrity of Local UAT Copies:** All 7 isolated SQLite copies passed deep line-level GL reconciliation (`SUM(debit) == SUM(credit) == header`, functional USD balance), deal-to-payment reconciliation, reversal allocation checks, state-transition checks, and projection checks (`CLEAN`).

---

## 2. Validation of Previous Findings

Independent audit of [FORENSIC_DATA_DISCOVERY_AND_RECOVERY_REPORT.md](file:///c:/Users/muzan/Downloads/a/docs/production_readiness/FORENSIC_DATA_DISCOVERY_AND_RECOVERY_REPORT.md) and its underlying script (`forensic_recovery_audit.py`):

| # | Prior Report Claim | Classification | Independent Verification Evidence & Critique |
|---|---|---|---|
| 1 | 7 local SQLite DBs exist; all pass `PRAGMA integrity_check = ok`, `0` FK errors, `0` WAL bytes | **VERIFIED** | Independently verified on isolated temp copies; all 7 SHA-256 digests match byte-for-byte (`original_immutability_verified: true`). |
| 2 | Both pre-existing workspace backups in `backups/` match manifest SHA-256 and are **unencrypted** (`encrypted: false`) | **VERIFIED** | Independently verified `backups/*.db.manifest.json` (`encrypted: false`, `algorithm: "none"`) and SHA-256 parity. |
| 3 | All 7 databases have valid SHA-256 `audit_logs` hash chains and zero orphans | **VERIFIED** | Verified continuous hash chains (`SRC-2`: 4, `SRC-3`: 11, `SRC-4`: 13, `SRC-5`: 5, `SRC-6`: 11; `SRC-1`/`SRC-7`: 0). |
| 4 | Prior script claimed complete financial integrity ("GL Balanced", "0 orphans") | **PARTIALLY VERIFIED** *(Methodology Gap)* | Prior script only checked `gl_journal_entries` header (`total_debit_minor != total_credit_minor`) — it **omitted** line-level `SUM(debit_minor)`/`SUM(credit_minor)`, functional USD line sums, `deals.paid_amount` vs confirmed payments, `gl_reversal_allocations` ceiling checks, `payment_state_transitions` validity, and `account_balance_projections` vs ledger reconstruction. Our independent validator executed all of those checks and confirmed `CLEAN` across all 7 DBs. |
| 5 | 4 separate database lineages exist (`SRC-1/7`, `SRC-2/5`, `SRC-3/4`, `SRC-6`) and must not be merged | **VERIFIED** *(Strengthened with `BACKUP_DB` Proof)* | Independent chronological `audit_logs` timelines prove exact parent→snapshot relationships: `SRC-5` logged `BACKUP_DB` at `01:56:01` creating `SRC-2`; `SRC-4` logged `BACKUP_DB` at `14:54:17` creating `SRC-3`. |
| 6 | Vercel production runs commit `1cb3403` with zero storage integrations and absent `DATABASE_URL`/`POSTGRES_URL`/`ARKANOS_DATABASE_URL`/`ARKANOS_DB` | **VERIFIED** | Verified via `git show 1cb3403:arkanos_energy_os_v5_0.py` L117–118 (`_IS_VERCEL` → `/tmp/arkanos_energy_v5.db`) + read-only Vercel Dashboard inspection. |
| 7 | *"Any records entered directly into `arkanos-energy-os-v5.vercel.app` ... ARE NOT RECOVERABLE after container recycling or redeployment"* | **PARTIALLY VERIFIED** *(Overstated)* | **Ephemeral `/tmp` risk is VERIFIED**, but **actual data loss is UNVERIFIED**. No direct evidence proves real business writes were submitted to live Vercel `/tmp`, nor was a warm container inspected. Differentiated properly in Section 7 below. |
| 8 | Neon stores `neon-lightBlue-tree` (`lively-mode-52955420`) and `neon-teal-window` (`silent-truth-24685808`) exist; internals uninspected | **VERIFIED** *(Expanded)* | Independent Vercel Storage inspection added exact creation dates (`4/18/25` & `4/19/25`), regions (`cle1` & `iad1`), `Archive Storage: 0 B`, Data Editor `"No results"`, and confirmed `console.neon.tech` requires login (`NEON_CONSOLE_LOGIN_REQUIRED`). |
| 9 | GitHub repo (`main` @ `1cb3403`), delivery ZIP, and `.user_uploaded/` contain zero DB files | **VERIFIED** | Confirmed via `git rev-list --all --objects`, ZIP directory inspection, and `.user_uploaded/` scan. |
| 10 | Preservation copies in `scratch/protected_cutover_backups/` are Fernet-encrypted and key-protected | **CONTRADICTED (Key Separation)** / **VERIFIED (Ciphertext)** | Ciphertext is genuine Fernet (`0x80` header, wrong key rejected, SHA-256 verified), **BUT** `vault_fernet_key_local_only.txt` was stored **in the same directory** as the `.db.enc` files — contradicting the claim that backup encryption keys were protected separately! |

---

## 3. Complete Database Inventory

All 7 local SQLite `3.49.1` databases (inspected on isolated temporary copies; original SHA-256 digests unchanged; all have `schema_version = 5.0.0`, `schema_migrations = []`, `wal_size_bytes = 0`, `integrity_check = ok`, `fk_error_count = 0`):

| Source ID | Exact Path | Size (B) | Modified (UTC) | Full SHA-256 | Tables / Rows | Provenance Classification |
|---|---|---:|---|---|---:|---|
| `SRC-1` | [arkanos_energy_v4.db](file:///c:/Users/muzan/Downloads/a/arkanos_energy_v4.db) | 376,832 | `2026-12-17T23:49:43Z` | `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` | 36 / 45 | **Seed Data Only** (`users.created_at = 2026-12-18 01:49`) |
| `SRC-2` | [backups/arkanos_energy_20261218_015601_427488.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_015601_427488.db) | 380,928 | `2026-12-17T23:56:01Z` | `b9514f599cc662e92b3a1de7d578aee9012c85189a2d9e0a8242b2e391a02800` | 36 / 61 | **UAT Point-in-Time Backup** (Unencrypted snapshot of `SRC-5` taken at `01:56:01`) |
| `SRC-3` | [backups/arkanos_energy_20261218_145417_126910.db](file:///c:/Users/muzan/Downloads/a/backups/arkanos_energy_20261218_145417_126910.db) | 380,928 | `2026-12-18T12:54:17Z` | `1b6f8f4997a7ad5570c8de1be1a3d15f1ae52ae70808df84d4192ad2f0b56897` | 36 / 80 | **UAT Point-in-Time Backup** (Unencrypted snapshot of `SRC-4` taken at `14:54:17`) |
| `SRC-4` | `scratch/ui_enterprise_uat.db` | 442,368 | `2026-12-18T17:00:56Z` | `9aec54f8905b726ef19eec142e18093f79f3edf754d56d5ec1e02a03c924943d` | 41 / 87 | **UAT Dataset (Descendant of `SRC-3` backup point)** — active on local `:8099` preview |
| `SRC-5` | `scratch/ui_gold_preview.db` | 380,928 | `2026-12-17T23:56:01Z` | `e56defc15d91c3a452bf9b99da2541988a8d9c8a1b33cab237381b8bd3fc6979` | 36 / 62 | **UAT Dataset (Descendant of `SRC-2` backup point)** — Gold UI browser UAT |
| `SRC-6` | `scratch/uat_v5.db` | 147,456 | `2026-12-17T22:30:39Z` | `1c8174e8dd1d564e0ef26e51997ff0663d23363378b6e1fe87ada90c69a68b33` | 14 / 40 | **Legacy Pre-GL UAT Dataset** (`UAT Refinery`, `UAT Mining Co`, `UAT Fuel Station`) |
| `SRC-7` | `scratch/vercel_boot_test.db` | 438,272 | `2026-12-18T17:12:25Z` | `ba83f065d30318b9c229401fb73de623ed93fce20d7781367f355ffd4b753d1d` | 41 / 49 | **Seed Data Only** (`users.created_at = 2026-12-18 19:12`, smoke-boot test) |

**External / Remote Databases:**
- `VRC-PROD` (`/tmp/arkanos_energy_v5.db` on Vercel): **Inaccessible** (ephemeral serverless container filesystem).
- `NEON-2` (`neon-lightBlue-tree`, `lively-mode-52955420`, created `4/18/25`): **Internals Inaccessible** (`NEON_CONSOLE_LOGIN_REQUIRED`; Vercel metadata only).
- `NEON-1` (`neon-teal-window`, `silent-truth-24685808`, created `4/19/25`): **Internals Inaccessible** (`NEON_CONSOLE_LOGIN_REQUIRED`; connected to unrelated `v0-ai-library`).

---

## 4. Database Lineage Graph

Independent audit-log chronology proves 5 distinct initializations (4 independent lineages), with two exact snapshot-to-descendant pairs:

```mermaid
flowchart TD
    L1["Lineage A1: Fresh Seed 2026-12-18 01:49\nSRC-1: arkanos_energy_v4.db\n(36 tables, 45 rows, 0 txns)"]
    L2["Lineage A2: Fresh Seed 2026-12-18 19:12\nSRC-7: scratch/vercel_boot_test.db\n(41 tables, 49 rows, 0 txns)"]

    LB_ROOT["Lineage B: Gold UI UAT Seed 2026-12-18 01:45\nAudit IDs 1..4 (01:46:22 - 01:55:58)"]
    LB_ROOT -->|"POST /api/system/backup at 01:56:01\n(unencrypted snapshot before audit #5)"| SRC2["SRC-2: backups/..._015601_427488.db\n(36 tables, 61 rows, 4 audit_logs)"]
    LB_ROOT -->|"Logged audit #5 BACKUP_DB at 01:56:01"| SRC5["SRC-5: scratch/ui_gold_preview.db\n(36 tables, 62 rows, 5 audit_logs)"]

    LC_ROOT["Lineage C: Enterprise UI UAT Seed 2026-12-18 14:21\nAudit IDs 1..11 (14:21:36 - 14:54:07)"]
    LC_ROOT -->|"POST /api/system/backup at 14:54:17\n(unencrypted snapshot before audit #12)"| SRC3["SRC-3: backups/..._145417_126910.db\n(36 tables, 80 rows, 11 audit_logs)"]
    LC_ROOT -->|"Audit #12 BACKUP_DB (14:54:17)\nAudit #13 AUDIT_CHECKPOINT (14:54:19)\n+ 41-table schema upgrade at 17:00:56Z"| SRC4["SRC-4: scratch/ui_enterprise_uat.db\n(41 tables, 87 rows, 13 audit_logs)"]

    LD["Lineage D: Legacy Pre-GL v5.0 UAT Seed 2026-12-18 00:28\nSRC-6: scratch/uat_v5.db\n(14 tables, 40 rows, Audit IDs 1..11 in 89s)"]
```

**Relationship Classification:**
- **Exact Copies:** None (each file has a distinct SHA-256 because `BACKUP_DB` writes an audit row *after* `sqlite3.backup()` finishes!).
- **Point-in-Time Snapshot → Descendant:** `SRC-2` → `SRC-5` (Lineage B); `SRC-3` → `SRC-4` (Lineage C).
- **Independent Test/UAT Datasets:** Lineage B (`SRC-2`/`SRC-5`), Lineage C (`SRC-3`/`SRC-4`), Lineage D (`SRC-6`, legacy pre-GL).
- **Seed-Only Baselines:** `SRC-1` and `SRC-7`.
- **Unknown-Origin / Uninspected External:** `NEON-2` (`lively-mode-52955420`) and live `VRC-PROD` `/tmp`.

---

## 5. Authoritative Data Source Determination

### **`AUTHORITATIVE SOURCE: NOT IDENTIFIED`**

**Evidence Separating Synthetic/UAT Data From Real Business Data:**
- **Seed Users Only Across All 7 Local DBs:** Every local database contains ONLY the 4 default seed accounts (`ceo`, `broker`, `dispatcher`, `accountant`) — zero real named employee accounts exist.
- **Explicit UAT Timestamps & Test Counterparties:**
  - `SRC-6` uses literal test names (`UAT Refinery`, `UAT Mining Co`, `UAT Fuel Station`) executed over 89 seconds (`00:29:10`–`00:30:39`).
  - `SRC-2`/`SRC-5` executed 4 events in 10 minutes (`01:46:22`–`01:56:01`) for a Gold-UI preview deal (`Al-Noor Gold Energy`).
  - `SRC-3`/`SRC-4` executed a 2-minute scripted lifecycle (`14:21:36`–`14:23:43`: create deal → create payment → approve → AI query → reverse) followed by 3 rapid `MFA_SETUP_INIT` calls (`14:54:05`–`14:54:07`), `BACKUP_DB` (`14:54:17`), and `AUDIT_CHECKPOINT` (`14:54:19`).
  - `SRC-1` and `SRC-7` have zero operational records.
- **Evidence Needed to Resolve Uncertainty:**
  1. Confirmation from the owner on whether real production business records exist on another host, external backup drive, CSV export, or inside Neon (`lively-mode-52955420`).
  2. If no external production ledger exists yet (i.e., the platform has not yet processed real live commercial transactions), explicit written confirmation from the owner to initialize production cleanly from the seed baseline (`SRC-1`) rather than migrating UAT records.

---

## 6. Financial Reconciliation (Isolated Temporary Copies — Section 5)

Independent read-only financial reconciliation verified line-level GL sums (`gl_journal_lines`), functional USD totals, `deals.paid_amount` vs net confirmed receipts, reversal relationships & `gl_reversal_allocations`, `payment_state_transitions`, `account_balance_projections`, and `fx_snapshots` linkage:

| Metric | `SRC-1` (`v4.db`) | `SRC-2` (`bk 01:56`) | `SRC-3` (`bk 14:54`) | `SRC-4` (`ent_uat`) | `SRC-5` (`gold_uat`) | `SRC-6` (`uat_v5`) | `SRC-7` (`boot_test`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deals | 0 | 1 | 1 | 1 | 1 | 1 | 0 |
| Payments | 0 | 1 | 2 | 2 | 1 | 4 | 0 |
| Confirmed payments | 0 | 1 | 1 | 1 | 1 | 2 | 0 |
| Reversed payments | 0 | 0 | 1 | 1 | 0 | 1 | 0 |
| Journal entries | 0 | 1 | 2 | 2 | 1 | 0 *(Pre-GL)* | 0 |
| Journal lines | 0 | 2 | 4 | 4 | 2 | 0 *(Pre-GL)* | 0 |
| Debit total (minor USD) | 0 | 250,000 (`\$2,500.00`) | 1,200,000 (`\$12,000.00`) | 1,200,000 (`\$12,000.00`) | 250,000 (`\$2,500.00`) | 0 *(Pre-GL)* | 0 |
| Credit total (minor USD) | 0 | 250,000 (`\$2,500.00`) | 1,200,000 (`\$12,000.00`) | 1,200,000 (`\$12,000.00`) | 250,000 (`\$2,500.00`) | 0 *(Pre-GL)* | 0 |
| Unbalanced entries | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Missing references | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Duplicate transactions | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Deal-to-Payment mismatches | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reversal / Allocation errors | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Invalid state transitions | 0 | 0 | 0 | 0 | 0 | N/A | 0 |
| Projection vs Ledger mismatches | N/A | N/A | N/A | 0 | N/A | N/A | 0 |
| FX Snapshot IDs on payments | `[]` | `[1]` | `[1, 1]` | `[1, 1]` | `[1]` | N/A | `[]` |
| **Reconciliation status** | **CLEAN** | **CLEAN** | **CLEAN** | **CLEAN** | **CLEAN** | **CLEAN** | **CLEAN** |

---

## 7. Vercel Production Persistence Assessment (Section 6)

Verified directly from **deployed commit `1cb3403`** (`git show 1cb3403:arkanos_energy_os_v5_0.py`, `main.py`, `vercel.json`) and live Vercel project `arkanos-energy-os-v5`:

- **Entrypoint & Runtime:** `main.py` exports `app` from `arkanos_energy_os_v5_0.py`; `vercel.json` sets `{"fluid": true}`.
- **Exact Variable Resolution on Deployed Commit `1cb3403`:**
  - `VERCEL=1` (Vercel System Env) → `_IS_VERCEL = True`.
  - `ARKANOS_DB` is **ABSENT** → `DB_PATH` resolves to **`/tmp/arkanos_energy_v5.db`**.
  - `ARKANOS_DATABASE_URL`, `DATABASE_URL`, and `POSTGRES_URL` are all **ABSENT** → `is_postgres_url()` returns `False`, so `open_connection(DB_PATH)` opens SQLite at `/tmp/arkanos_energy_v5.db`.
  - `ARKANOS_ENV` is **ABSENT** → defaults to `"development"`, so `validate_production_config()` returns `[]` (no startup guard).
  - Note: Even if PostgreSQL had been attached to commit `1cb3403`, `init_db()` in `1cb3403` would have crashed on PostgreSQL due to SQLite `AUTOINCREMENT`/`PRAGMA` (fixed only in our local uncommitted hardening changes).
- **Actual Production Database Backend:** **Ephemeral SQLite (`/tmp/arkanos_energy_v5.db`)**.
- **Strict Epistemic Distinction:**
  - **Ephemeral storage risk:** **VERIFIED (CRITICAL)** — any write to `/tmp` is container-local and lost on cold start, idle eviction, or redeployment.
  - **Confirmed data loss:** **NOT CONFIRMED** — zero direct evidence proves real business transactions were ever entered into the live Vercel deployment.
  - **Recoverable data from Vercel runtime:** **UNVERIFIED / INACCESSIBLE** (Vercel provides no filesystem access to `/tmp`; only an active logged-in session on a warm instance could export CSV if data exists).
  - **Unverified runtime state:** Exact row contents inside any currently warm Vercel lambda `/tmp` file are **UNVERIFIED**.

---

## 8. Neon Database Assessment (Section 7)

Strictly read-only inspection via Vercel Storage (`vercel.com`); `console.neon.tech` redirected to Keycloak login (`NEON_CONSOLE_LOGIN_REQUIRED`), so no SQL queries were executed and no branches were modified or activated:

| Attribute | `neon-lightBlue-tree` (`store_V18gWBeBW2qMcjom`) | `neon-teal-window` (`store_S8zdTVRPSMFOvaAk`) |
|---|---|---|
| **Neon Project ID** | `lively-mode-52955420` | `silent-truth-24685808` |
| **Created Date** | `4/18/25` *(pre-dates ARKANOS v5.0 Dec 2026 by ~20 months)* | `4/19/25` |
| **Region / Plan / Status** | `cle1` (Cleveland, US East) / Free / Available | `iad1` (Washington D.C., US East) / Free / Available |
| **Connected Projects** | **None (`No connections yet`)** | **`v0-ai-library`** (injects `NEON_POSTGRES_*`, `NEON_DATABASE_URL*`, `NEON_PG*`) |
| **Storage / Compute / Archive** | `31 MB / 500 MB` / `0 hours` / `0 B` | `31 MB / 500 MB` / `0 hours` / `0 B` |
| **Vercel Data Editor (`/data`)** | `"No results"` on table search | `"No results"` on table search |
| **Vercel Schema (`/schema`)** | No schemas/tables rendered | Not rendered |
| **Postgres Version, Branches, DB Names, Exact Row Counts** | **INACCESSIBLE / UNVERIFIED** (`NEON_CONSOLE_LOGIN_REQUIRED`) | **INACCESSIBLE / UNVERIFIED** (`NEON_CONSOLE_LOGIN_REQUIRED`) |

**Explicit Limitation:** We do **NOT** infer that `neon-lightBlue-tree` (`lively-mode-52955420`) is empty solely from `31 MB` storage metadata or `"No results"` in Vercel's UI. Direct read-only inspection in Neon Console (`console.neon.tech`) by the account owner is required to verify branch states, databases, and tables.

---

## 9. Missing Records & Recovery Possibilities (Section 8)

All cross-database discrepancies (strictly without merging competing lineages):

| Source Pair / Record | Table | Record ID | Difference Type | Exists Elsewhere? | Normal App Behavior? | Recovery Option | Confidence |
|---|---|---|---|---|---|---|---|
| `SRC-2` vs `SRC-5` | `audit_logs` | `id=5` (`BACKUP_DB`) | Present in `SRC-5`, absent in `SRC-2` | Yes (`SRC-5`) | **YES** (`BACKUP_DB` logged right after snapshot) | **A / B** (present in `SRC-5` + encrypted copy) | **HIGH** |
| `SRC-3` vs `SRC-4` | `audit_logs`, `audit_checkpoints`, `account_balance_projections` | `audit id=12..13`, `cp id=1`, `proj id=1..4` | Present in `SRC-4`, absent in `SRC-3` | Yes (`SRC-4`) | **YES** (post-backup audit + checkpoint + 41-table schema upgrade) | **A / B** (present in `SRC-4` + encrypted copy) | **HIGH** |
| `SRC-2/5` vs `SRC-3/4` vs `SRC-6` | `deals`, `payments`, `gl_*`, `suppliers`, `trucks`, `trips` | `DEAL#1`, `PAY#1..4`, `JE#1..2`, `SUP#1` | Conflicting independent UAT datasets reusing PK `1` | Isolated in each respective lineage | **YES** (separate UAT DB files created in distinct runs) | **B** (each lineage preserved independently; **NEVER merge**) | **HIGH** |
| `SRC-1` vs `SRC-4` | All transactional tables | `DEAL#1`, `PAY#1..2`, `JE#1..2` | `SRC-1` is seed-only (`0` txns) | Yes (UAT records in `SRC-4`) | **YES** (separate workspace seed DB vs scratch UAT DB) | **A / B** (pending owner confirmation of authoritative source) | **HIGH** |
| Live `VRC-PROD` `/tmp` (if any user entered real records) | Unknown | Unknown | Ephemeral container filesystem inaccessible | Unknown | Risk of silent loss on cold start/redeploy | **E** (only if currently warm container holds records and owner exports CSV) or **F (Unrecoverable / Insufficient Evidence)** | **LOW** |
| `NEON-2` (`lively-mode-52955420`) | Unknown | Unknown | Neon Console login required | Unknown | Unconnected since `4/18/25` | **F (Insufficient Evidence)** until owner inspects in Neon Console | **LOW** |

---

## 10. PostgreSQL Migration Readiness Plan (Section 9 — No Migration Executed)

### 10.1 Technical Readiness Evaluation (Local Hardened Codebase — Uncommitted/Undeployed)
- **Schema Compatibility & Migrations `001`–`004`:** Evaluated & previously verified on isolated PG16 across all 5 scenarios (empty, existing rows, partial state, repeated execution, failed rollback) with 100% column parity (`0` dropped columns).
- **Type Mapping & Precision:** SQLite `INTEGER`/`REAL`/`TEXT` mapped to PostgreSQL `BIGINT` minor units, `NUMERIC(18,2)`/`NUMERIC(18,6)`, `BOOLEAN` (via `db_bool()`), `JSONB`, and `TIMESTAMPTZ` (with UTC normalization in `_utc_ts_str()`).
- **PK / FK / Unique / Sequences:** Preserved 1:1 by `sqlite_to_postgres_migrator.py` in strict topological FK order with `setval()` sequence alignment; `DEFERRABLE INITIALLY DEFERRED` balance trigger (`trg_gl_entry_balance_check`) validates every historical GL entry at `COMMIT`.
- **Audit Chain & Idempotency:** Preserved; PostgreSQL `JSONB`/`TIMESTAMPTZ` hash canonicalization verified live on PG16 (`test_prd_03`).
- **Concurrency & Pooling:** `SELECT ... FOR UPDATE` row locks + deadlock retry (`40P01`/`40001`) + serverless-safe pool bounds (`min=0, max=2, max_idle=30s` on `VERCEL=1`, `sslmode=require`, `connect_timeout=10s`, `statement_timeout=30000ms`).
- **Gap Note:** Live Vercel deployment (`1cb3403`) does **NOT** have these PostgreSQL boot/parity/session fixes yet; deploying them requires explicit authorization after Neon provisioning.

### 10.2 12-Stage Controlled Migration Plan & Measurable Acceptance Criteria

| Stage | Action | Measurable Acceptance Criterion |
|---|---|---|
| **1** | Establish authoritative source (owner sign-off + Neon Console inspection of `lively-mode-52955420`) | Signed owner selection of 1 exact source file (or clean seed launch) + confirmed Neon inspection |
| **2** | Create immutable encrypted backup of authoritative source with **off-directory** key storage | SHA-256 manifest matches; Fernet key stored outside backup dir; original file SHA-256 unchanged |
| **3** | Restore backup into isolated staging SQLite copy | `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, 100% table/row parity |
| **4** | Provision dedicated Neon PostgreSQL staging branch/DB (direct non-pooled + pooled URLs) | `SELECT version()` returns PG 15+, TLS/SSL active (`sslmode=require`), non-superuser app role verified |
| **5** | Apply `migrations/001`–`004` to staging via **direct non-pooled URL** (`ON_ERROR_STOP=1`) | Exit 0; `schema_migrations` contains all 4 versions; idempotent re-run exits 0 |
| **6** | Run `sqlite_to_postgres_migrator.py` against staging using **direct non-pooled URL** | Exit 0; `"ok": true`; `"exceptions": []`; source SHA-256 unchanged |
| **7** | Reconcile every migrated table (`--reconcile-only` + independent SQL) | `discrepancy_count == 0`, `missing_pks == []`, `extra_pks == []` across all 40 tables |
| **8** | Validate all financial invariants on staging PostgreSQL | Trial balance `Debits == Credits` (tx & functional USD), deal/payment/reversal/projection parity = 0 mismatches, `/api/audit/verify` = `ok: true` |
| **9** | Execute full application integration & multi-instance tests against staging Neon | All `65/65` pytest tests + multi-instance auth/logout/rate-limit/restart tests pass |
| **10** | Execute staging backup (`pg_dump -Fc` + Fernet) → destroy staging → `pg_restore` drill | Restore succeeds with 100% row & GL parity + post-recovery payment posts cleanly |
| **11** | Obtain explicit written production authorization & configure Vercel production secrets | All required env vars set (`ARKANOS_ENV=production`, `DATABASE_URL` pooled, `ARKANOS_SESSION_SECRET`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_WEBHOOK_SECRET`, `ARKANOS_BACKUP_KEY`) |
| **12** | Execute production cutover & post-cutover smoke verification | `GET /api/health` returns `"storage_mode": "postgresql_durable"`, `"durable_multi_instance": true`; retain original SQLite & encrypted backup read-only until formal acceptance |

---

## 11. Security & Backup Assessment (Section 10)

| Control Area | Verified State | Findings & Required Hardening |
|---|---|---|
| **Workspace Backups (`backups/*.db`)** | **UNENCRYPTED (`encrypted: false`)** | Both pre-existing backups are plaintext SQLite files. Must be encrypted or moved off workspace if they ever hold real business data. |
| **Fernet Encryption Implementation** | **CRYPTOGRAPHICALLY VERIFIED** | Independently inspected binary Fernet tokens on all 7 `.db.enc` files: version byte `0x80` (AES-128-CBC + HMAC-SHA256), valid embedded timestamp, wrong-key decryption rejected (`InvalidToken`), decrypted header matches `SQLite format 3\0`, ciphertext & plaintext SHA-256 match manifests. |
| **Backup Key Management (CRITICAL FINDING)** | **DEFECT FOUND (`HIGH`)** | `scratch/protected_cutover_backups/vault_fernet_key_local_only.txt` is stored **in the same folder** as the `.db.enc` backups! Move decryption keys to an external secrets manager / separate offline store before production use. |
| **Backup Retention, Off-Site Storage, RPO/RTO** | **LOCAL ONLY** | No off-site replication (S3/R2/GCS) or Neon PITR retention SLA configured yet. Target for production: Neon continuous WAL/PITR (RPO ≤ 5 min) + daily encrypted off-site `pg_dump -Fc` (RTO ≤ 30 min). |
| **Audit Signing (`ARKANOS_AUDIT_SIGNING_KEY`)** | **ABSENT ON VERCEL** | Deployed `1cb3403` uses dev fallback key on Vercel; must set dedicated `>= 32`-char secret in production. |
| **Session Security (`cc25369` on Live `1cb3403`)** | **CRITICAL VULNERABILITY ON LIVE** | Live Vercel deployment still runs `cc25369`'s hardcoded `"arkanos-vercel-ephemeral-session-key"` fallback & stateless logout bypass (`DEF-PRD-01`/`DEF-PRD-02`), remediated locally in `security_engine.py` & `arkanos_energy_os_v5_0.py` but not yet authorized for deployment. |

---

## 12. Critical Risks

1. **CRITICAL — Live Ephemeral Storage Risk:** `https://arkanos-energy-os-v5.vercel.app/` currently runs `/tmp` SQLite with zero persistent storage; any user entering live records faces silent loss on container eviction or redeployment.
2. **CRITICAL — Live Session Forgery & Logout Bypass:** Deployed commit `1cb3403` still contains `cc25369`'s hardcoded fallback signing key and stateless logout bypass until our local hardened code is authorized and deployed.
3. **HIGH — Unidentified Authoritative Source:** Proceeding to migrate any local UAT database without owner confirmation risks polluting production with synthetic UAT records or missing real external records.
4. **HIGH — Unencrypted Workspace Backups & Co-Located Vault Key:** `backups/*.db` are plaintext (`encrypted: false`) and `vault_fernet_key_local_only.txt` sits beside `.db.enc` archives.
5. **MEDIUM — Uninspected Neon Store (`lively-mode-52955420`):** Direct SQL/branch state inside Neon Console could not be verified without Neon login.

---

## 13. Required User Decisions

1. **Confirm Real Business Data Location:** Do real ARKANOS business transactions exist on another computer, backup archive, CSV export, or inside Neon project `lively-mode-52955420` (`neon-lightBlue-tree`) — OR has the system only been used for UAT/testing so far?
2. **Inspect `lively-mode-52955420` in Neon Console:** Sign in to `console.neon.tech` and confirm whether `neon-lightBlue-tree` (created `4/18/25`) is an empty/unused store safe to repurpose (or create a fresh dedicated Neon project for ARKANOS).
3. **Designate Authoritative Baseline:** Explicitly choose ONE of:
   - Clean production start from empty seed baseline (`SRC-1`), OR
   - Supply an external real production `.db` file for staged migration, OR
   - Explicitly designate one specific local UAT snapshot (not recommended for real accounting).
4. **Authorize Staging Investigation / Migration Testing:** Confirm when you want to provision Neon staging credentials and separate backup key storage, and later issue separate authorization before any `git push` or production cutover.

---

## 14. Recommended Next Actions (Strict Safe Order)

1. **Immediate (Owner):** Freeze any live business data entry on `https://arkanos-energy-os-v5.vercel.app/` until Neon PostgreSQL + hardened auth are live.
2. **Immediate (Owner):** Log in to `console.neon.tech` and inspect `lively-mode-52955420` read-only (confirm branches, databases, and tables).
3. **Immediate (Owner):** Move `vault_fernet_key_local_only.txt` out of `scratch/protected_cutover_backups/` into a separate password/secrets manager, and confirm whether plaintext `backups/*.db` UAT snapshots should be archived encrypted or retained read-only.
4. **After Authoritative Source Confirmation:** Execute Stages 2–10 of the Staging Migration Plan (Section 10.2) on an isolated Neon staging branch before requesting separate production cutover authorization.

---

## 15. Final GO / NO-GO Decision

### **`NO-GO`**

Per Section 12 Decision Rules:
- **Authoritative real business data source is NOT IDENTIFIED.**
- **Neon SQL/branch internals (`lively-mode-52955420`) are INACCESSIBLE without Neon Console credentials.**
- **Backup key separation defect (`vault_fernet_key_local_only.txt` co-located with `.db.enc`) and plaintext workspace backups must be addressed.**

No production GO approval is issued. All original databases, backups, manifests, Neon branches, Git branches, and Vercel settings remain 100% untouched.
