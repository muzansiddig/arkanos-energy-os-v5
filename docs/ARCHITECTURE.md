# ARKANOS ENERGY OS v5.0-ENTERPRISE — Architecture Documentation

## Architectural Principles

Consistent with the existing v4.3 system design, v5.0 maintains a cohesive, low-dependency FastAPI + SQLite architecture with no unnecessary microservices:

- **Application Entrypoint**: `arkanos_energy_os_v5_0.py` (FastAPI REST API + Embedded Arabic RTL Web UI + Business Rules + Financial Engine + Alerts + Audit Chain)
- **Migration Utility**: `migrate_v4_3_to_v5_0.py` (shared idempotent DDL/DML migration logic invoked both by standalone CLI migration and automatically on app startup via `init_db()`)
- **Automated Verification**: `test_arkanos_v5_0.py` (pytest end-to-end, RBAC, financial precision, migration, concurrency, idempotency, security, and regression tests)

## Layered Responsibility Inside the Monolith

```
┌────────────────────────────────────────────────────────────────────┐
│  Web UI (Arabic RTL SPA in UI_HTML)                                │
│  - Role-scoped panels, Payment Entry/Filter, Account Mgmt,         │
│    Receivables, Cash Flow, Alerts, Audit Verify, Printable Docs    │
└───────────────────────────────┬────────────────────────────────────┘
                                │ HTTPS/HTTP + Cookie + X-Requested-With + Idempotency-Key
┌───────────────────────────────▼────────────────────────────────────┐
│  Security & Middleware Layer                                       │
│  - CSRF header enforcement, CSP / X-Frame-Options / nosniff        │
│  - PBKDF2-SHA256 (600k iters), Session TTL, Login Rate Limiter     │
│  - Backend RBAC (holding_ceo, accountant, broker, dispatcher)      │
└───────────────────────────────┬────────────────────────────────────┘
                                │
┌───────────────────────────────▼────────────────────────────────────┐
│  Financial & Domain Engine (Backend-Enforced)                      │
│  - Decimal / Integer Minor-Unit Precision (ROUND_HALF_UP)          │
│  - Payment Validation (Account/Currency/Method/Entity Caps)        │
│  - Pending Outgoing Balance Reservation & Approval Queue           │
│  - Segregation of Duties & Immutable Reversal Counter-Entries      │
│  - Historical FX Snapshots & Receivables/Aging Engine              │
│  - 9-Rule Real-Time Alerts Engine & SHA-256 Audit Hash Chain       │
└───────────────────────────────┬────────────────────────────────────┘
                                │ BEGIN IMMEDIATE + WAL + FK ON
┌───────────────────────────────▼────────────────────────────────────┐
│  SQLite Persistence Layer                                          │
│  - Operational Tables (v4.3 preserved) + payment_accounts +        │
│    payments + idempotency_keys + schema_meta                       │
└────────────────────────────────────────────────────────────────────┘
```

## Key Financial Integrity Invariants

1. **Single Source of Truth for Payments**: Direct manual updates to `deals.paid_amount`, `deals.settlement_status`, and `trips.payment_collected` are blocked on the backend; all collection changes originate exclusively from confirmed `payments` rows.
2. **Reversal Accounting Consistency**: Reversing a `CONFIRMED` payment marks the original row `REVERSED` AND records a separate `CONFIRMED` counter-entry (`REV-xxxxxx`, `reversal_of = original_id`) in the opposite direction. Both `account_balance_minor()` and monthly `cashflow` apply the identical `EFFECTIVE_LEDGER_FILTER`, guaranteeing `SUM(cashflow.net) == SUM(account_balance)` per currency at all times.
3. **Pending Balance Reservation**: Confirmed balances never include `PENDING` payments. Outgoing `PENDING` payments reserve funds against `available_balance = confirmed_balance - pending_out_reserved` so concurrent auto-confirmed withdrawals cannot spend funds committed to pending executive approvals.
4. **Historical FX Reproducibility**: Every payment freezes the FX rate table, rate used, source, effective timestamp, and USD equivalent at creation time. Later FX updates never rewrite historical deal/trip collections.
5. **Atomicity & Concurrency**: Write operations run inside `BEGIN IMMEDIATE` transactions with SQLite WAL mode and `busy_timeout = 5000`, preventing double-spends, double-approvals, and duplicate voucher numbers.
