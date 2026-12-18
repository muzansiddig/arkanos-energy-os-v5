# ARKANOS ENERGY OS — Financial Ledger Controls & Double-Entry GL Boundary

## 1. Current Scope — Core Double-Entry General Ledger Implemented (`accounting_gl.py`)

As of the **v5.0-ENTERPRISE Production Completion** release, ARKANOS ENERGY OS implements both:
1. **Operational Payment & Treasury Subledger** (`payments`, `payment_accounts`, `payment_state_transitions`, `fx_snapshots`, `deals`, `trips`, `suppliers`), AND
2. **Core Double-Entry General Ledger (GL)** in [`accounting_gl.py`](../accounting_gl.py) (with matching PostgreSQL 15+ schema in [`migrations/001_v5_enterprise_postgres.sql`](../migrations/001_v5_enterprise_postgres.sql)).

### Implemented & Enforced Double-Entry Capabilities
- **Chart of Accounts (`gl_accounts`)**: 14 default operational accounts across `ASSET` (1010–1120), `LIABILITY` (2010–2020), `EQUITY` (3010), `REVENUE` (4010–4020), and `EXPENSE` (5010–5060). **Zero opening balances are fabricated.**
- **Balanced Journal Entries (`gl_journal_entries`, `gl_journal_lines`)**:
  - Every posted entry enforces `SUM(debit_minor) == SUM(credit_minor) > 0` in integer minor units (no binary floats).
  - SQL `CHECK` constraints forbid negative lines, zero-value lines, or simultaneous debit & credit on one line.
  - Idempotent automatic posting (`ux_gl_journal_source`) links every confirmed `PAYMENT` and `REVERSAL` (`REV-`) inside the same ACID database transaction.
  - Posted journal entries are immutable; corrections use reversing or adjustment entries.
- **Fiscal Periods & Period Closing (`gl_fiscal_periods`)**:
  - `YYYY-MM` period management (`OPEN` / `CLOSED`).
  - Closed periods block new journal postings and new payment postings dated within that period (`POST /api/gl/periods/{period}/close` restricted to `holding_ceo`).
- **Trial Balance (`GET /api/gl/trial-balance`)**:
  - Per-currency (`USD`, `SAR`, `AED`, `SDG` — never mixed without FX) aggregate debits, credits, net balances, and `balanced: true/false` invariant verification.
- **Operational ↔ GL Cross-Reconciliation (`GET /api/gl/reconcile-check`)**:
  - Verifies every confirmed payment and reversal has a balanced GL journal entry and matches the cash/bank asset balance per payment account.
- **Bank Statement Reconciliation (`POST/GET /api/gl/reconciliations`, `gl_bank_reconciliations`)**:
  - Records external bank statement balances against book balances per `payment_account_id`, flagging `BALANCED` vs `DISCREPANCY` with exact minor-unit variance and auditable operator attribution.

## 2. Explicit Boundaries — What Is NOT Included (No Over-Claiming)

To maintain strict accounting honesty, the following advanced statutory ERP modules are **NOT** implemented in v5.0-ENTERPRISE and remain external/future scope:
- Automated migration of legacy/historical opening trial balances (must be posted manually via `POST /api/gl/journal` with CFO/auditor sign-off once opening balances are audited).
- Automated end-of-month multi-currency FX unrealized gain/loss revaluation journals (IAS 21).
- Automated MT940 / BAI2 / ISO 20022 bank statement file ingestion parsers (reconciliation currently accepts verified statement balance figures).
- Perpetual fuel inventory / weighted-average COGS subledger and statutory tax/VAT filing modules.
- Automated statutory Financial Statement PDF pack (Balance Sheet / Cash Flow Statement in IFRS presentation format).

## 3. Clean Integration Boundary for External Statutory ERP

Every journal entry (`gl_journal_entries` + `gl_journal_lines`) and operational payment (`payments`) retains exact integer minor units, currency, immutable `fx_snapshot_id`, `usd_equivalent_minor`, and foreign keys (`deal_id`, `trip_id`, `supplier_id`, `payment_account_id`), allowing lossless export via `GET /api/export/payments.csv` or read-only PostgreSQL views.
