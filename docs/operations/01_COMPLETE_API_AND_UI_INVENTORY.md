# ARKANOS ENERGY OS v5.0-ENTERPRISE
# Complete API Endpoint Inventory & Frontend UI Functionality Registry

**OpenAPI 3.1.0 Spec Export:** [`docs/operations/openapi.json`](openapi.json) (`68` paths, `29` Pydantic schemas, `74` declared FastAPI routes)  
**Automated Verification:** [`test_operational_excellence.py`](../../test_operational_excellence.py) (`test_ops_01` verified all `67` private routes return HTTP `401` without authentication)

---

## 1. Complete API Inventory (All 74 Routes Classified by Domain)

| Domain | Method | Path | Auth / Role Policy | DB Operations | Automated Test Coverage | Status |
|---|---|---|---|---|---|---|
| **Web UI** | `GET` | `/` | Public (HTML app shell) | None | `test_16`, Browser UAT | Implemented & Verified |
| **Monitoring / Health** | `GET` | `/api/health/live` | Public (Liveness, sanitized) | None | `test_ops_02`, Docker Drill | Implemented & Verified |
| **Monitoring / Health** | `GET` | `/api/health/ready` | Public (Readiness, `503` on DB down) | `SELECT 1` | `test_ops_02`, Docker Drill | Implemented & Verified |
| **Monitoring / Health** | `GET` | `/api/health` | Public (Sanitized summary, `503` on DB down) | `SELECT 1` | `test_18`, `test_ops_02` | Implemented & Verified |
| **Monitoring / Health** | `GET` | `/api/metrics` | `holding_ceo` | DB ping, sessions, outbox, anomalies, GL recon | `test_ent_09`, `test_ops_03` | Implemented & Verified |
| **Monitoring / Health** | `GET` | `/api/alerts` | Authenticated (role-filtered) | Deals, trips, trucks, payments, FX | `test_13` (all 9 rules) | Implemented & Verified |
| **Authentication** | `POST` | `/api/auth/login` | Public (CSRF + brute-force throttle + TOTP MFA) | `users`, `user_sessions`, `login_throttle`, `audit_logs` | `test_01`, `test_18`, `test_ent_01`, `test_ent_09` | Implemented & Verified |
| **Authentication** | `POST` | `/api/auth/logout` | Public/Idempotent (CSRF) | `user_sessions` delete | `test_18`, Browser UAT | Implemented & Verified |
| **Authentication** | `GET` | `/api/auth/me` | Authenticated | `users`, `user_sessions` | `test_ent_01`, Docker Drill | Implemented & Verified |
| **Authentication** | `POST` | `/api/auth/change-password` | Authenticated | `users` update (PBKDF2 600k), `audit_logs` | `test_18` | Implemented & Verified |
| **Authentication (MFA)** | `POST` | `/api/auth/mfa/setup` | Authenticated | `users.totp_secret`, `audit_logs` | `test_ent_09` | Implemented & Verified |
| **Authentication (MFA)** | `POST` | `/api/auth/mfa/enable` | Authenticated | `users.mfa_enabled=1`, `audit_logs` | `test_ent_09` | Implemented & Verified |
| **Authentication (MFA)** | `POST` | `/api/auth/mfa/disable` | Authenticated | `users.mfa_enabled=0`, `audit_logs` | `test_ent_09` | Implemented & Verified |
| **Users & Roles** | `GET` | `/api/users` | `holding_ceo` (`users.manage`) | `users` | `test_ent_01` | Implemented & Verified |
| **Users & Roles** | `POST` | `/api/users` | `holding_ceo` (`users.manage`) | `users`, `audit_logs` | `test_ent_01` | Implemented & Verified |
| **Users & Roles** | `POST` | `/api/users/{uid}/role` | `holding_ceo` (`users.manage`) | `users`, revokes `user_sessions`, `audit_logs` | `test_ent_01` | Implemented & Verified |
| **Users & Roles** | `POST` | `/api/users/{uid}/toggle` | `holding_ceo` (`users.manage`) | `users`, revokes `user_sessions`, `audit_logs` | `test_ent_01` | Implemented & Verified |
| **Roles & Permissions** | `GET` | `/api/security/permissions` | Authenticated | Static deny-by-default RBAC matrix | `test_ent_01` | Implemented & Verified |
| **Security Anomalies** | `GET` | `/api/security/anomalies` | `holding_ceo` (`security.anomalies.view`) | `security_anomalies` | `test_ent_03` | Implemented & Verified |
| **Security Anomalies** | `POST` | `/api/security/anomalies/{aid}/status` | `holding_ceo` (`security.anomalies.manage`) | `security_anomalies`, `audit_logs` | `test_ent_03` | Implemented & Verified |
| **Payment Accounts** | `GET` | `/api/accounts` | `holding_ceo`, `accountant` | `payment_accounts` + batched `payments` (`_serialize_accounts_batch`) | `test_07`, `test_ops_04` | Implemented & Verified |
| **Payment Accounts** | `POST` | `/api/accounts` | `holding_ceo` (Idempotency-Key) | `payment_accounts`, `idempotency_keys`, `audit_logs` | `test_07`, Browser UAT | Implemented & Verified |
| **Payment Accounts** | `POST` | `/api/accounts/{account_id}/toggle` | `holding_ceo` | `payment_accounts`, `audit_logs` | `test_07` | Implemented & Verified |
| **Payments** | `GET` | `/api/payments` | `holding_ceo`, `accountant` | `payments` filtered + pagination (`PAGE_LIMIT=200`) | `test_12`, `test_16`, `benchmark_load.py` | Implemented & Verified |
| **Payments** | `POST` | `/api/payments` | `holding_ceo`, `accountant` (Idempotency-Key + row locks) | `payments`, `payment_state_transitions`, `deals`/`trips`, `gl_journal_*`, `financial_outbox`, `security_anomalies`, `audit_logs`, `idempotency_keys` | `test_03`–`test_17`, `test_p0_01`–`06` | Implemented & Verified |
| **Payments** | `GET` | `/api/payments/{pid}` | `holding_ceo`, `accountant` | `payments`, `payment_accounts` | `test_07`, `test_10`, Browser UAT | Implemented & Verified |
| **Payments** | `POST` | `/api/payments/{pid}/approve` | `holding_ceo` (SoD + Idempotency-Key + row locks) | `payments`, `payment_state_transitions`, `deals`/`trips`, `gl_journal_*`, `financial_outbox`, `audit_logs`, `idempotency_keys` | `test_05`, `test_16`, `test_p0_06` | Implemented & Verified |
| **Payments** | `POST` | `/api/payments/{pid}/reject` | `holding_ceo` (Idempotency-Key + row locks) | `payments`, `payment_state_transitions`, `financial_outbox`, `audit_logs`, `idempotency_keys` | `test_05`, `test_17` | Implemented & Verified |
| **Payments** | `POST` | `/api/payments/{pid}/reverse` | `holding_ceo` (Full/Partial/Closed-Period + Idempotency-Key) | `payments`, `payment_state_transitions`, `deals`/`trips`, `gl_journal_*`, `gl_reversal_allocations`, `financial_outbox`, `audit_logs`, `idempotency_keys` | `test_11`, `test_p0_04`, `test_p0_06` | Implemented & Verified |
| **Payments** | `GET` | `/api/payments/{pid}/transitions` | `holding_ceo`, `accountant` | `payment_state_transitions` | `test_ent_07` | Implemented & Verified |
| **Financial Dashboard & FX** | `GET` | `/api/finance` | `holding_ceo`, `accountant` | Batched accounts, payments, deals, receivables, monthly cashflow | `test_01`–`test_18`, `benchmark_load.py` | Implemented & Verified |
| **Financial Dashboard & FX** | `GET` | `/api/fx` | Authenticated | `fx_rates` | `test_10` | Implemented & Verified |
| **Financial Dashboard & FX** | `POST` | `/api/fx` | `holding_ceo` | `fx_rates`, `fx_snapshots`, `security_anomalies`, `audit_logs` | `test_10`, `test_ent_03`, `test_ent_05` | Implemented & Verified |
| **Financial Dashboard & FX** | `GET` | `/api/fx/snapshots` | Authenticated (`fx.view`) | `fx_snapshots` | `test_ent_05` | Implemented & Verified |
| **Accounting & GL** | `GET` | `/api/gl/accounts` | `holding_ceo`, `accountant` | `gl_accounts` (15 seeded COA rows) | `test_ent_08` | Implemented & Verified |
| **Accounting & GL** | `GET` | `/api/gl/currencies` | `holding_ceo`, `accountant` | `CURRENCY_REGISTRY` (8 currencies, 0/2/3 dp) | `test_p0_03` | Implemented & Verified |
| **Accounting & GL** | `POST` | `/api/gl/journal` | `holding_ceo` | `gl_fiscal_periods`, `gl_journal_entries`, `gl_journal_lines`, `financial_outbox`, `audit_logs` | `test_ent_08` | Implemented & Verified |
| **Accounting & GL** | `GET` | `/api/gl/trial-balance` | `holding_ceo`, `accountant` | `gl_journal_entries`, `gl_journal_lines`, `gl_accounts` | `test_ent_08`, `test_p0_04`, `benchmark_load.py` | Implemented & Verified |
| **Accounting & GL** | `GET` | `/api/gl/periods` | `holding_ceo`, `accountant` | `gl_fiscal_periods` | `test_ent_08` | Implemented & Verified |
| **Accounting & GL** | `POST` | `/api/gl/periods/{period}/close` | `holding_ceo` | `gl_fiscal_periods`, `audit_logs` | `test_ent_08`, `test_p0_04` | Implemented & Verified |
| **Accounting & GL** | `GET` | `/api/gl/reconcile-check` & `/api/gl/reconciliation-report` | `holding_ceo`, `accountant` | 10-category continuous invariant scan | `test_ent_08`, `test_p0_04`, `test_p0_05`, Docker Drill | Implemented & Verified |
| **Accounting & GL** | `POST` / `GET` | `/api/gl/reconciliations` | `holding_ceo`, `accountant` | `gl_bank_reconciliations`, `payments`, `audit_logs` | `test_ent_08` | Implemented & Verified |
| **Operations (v4.3 Core)** | `GET` | `/api/dashboard-data` | Authenticated (role-scoped) | Deals, trips, trucks, suppliers, transfers, FX, leads, audit | `test_01`–`test_18`, Browser UAT | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` / `PATCH` | `/api/deals`, `/api/deals/{deal_id}` | `holding_ceo`, `broker` | `deals`, `audit_logs` | `test_01`, `test_04`, Browser UAT | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` | `/api/suppliers` | `holding_ceo`, `broker` | `suppliers`, `audit_logs` | `test_01`, `test_18` | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` | `/api/trucks` | `holding_ceo`, `dispatcher` | `trucks`, `audit_logs` | `test_01`, `test_09` | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` | `/api/trips`, `/api/trips/{trip_id}/deliver`, `/api/trips/{trip_id}/cancel` | `holding_ceo`, `dispatcher` | `trips`, `trucks`, `audit_logs` | `test_01`, `test_09`, `test_17` | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` | `/api/maintenance` | `holding_ceo`, `dispatcher` | `maintenance_logs`, `trucks`, `audit_logs` | `test_01`, `test_13` | Implemented & Verified |
| **Operations (v4.3 Core)** | `POST` | `/api/holding/transfer` | `holding_ceo` (Idempotency-Key) | `holding_transfers`, `idempotency_keys`, `audit_logs` | `test_01`, `test_17` | Implemented & Verified |
| **Documents & Reports** | `GET` | `/api/docs/voucher/{pid}`, `/api/docs/statement`, `/api/docs/fco/{deal_id}`, `/api/docs/waybill/{trip_id}` | Role-scoped (`holding_ceo`, `accountant`/`broker`/`dispatcher`) | Read-only HTML printable documents (XSS-escaped, White & Gold `DOC_CSS`) | `test_01`, `test_12`, `test_18` | Implemented & Verified |
| **Documents & Reports** | `GET` | `/api/export/{report}.csv` | Role-scoped (`trips`, `deals`, `payments`, `audit`) | Non-truncated CSV streaming (formula-injection safe) + `EXPORT_CSV` audit | `test_12`, `test_16`, `test_ent_09`, `benchmark_load.py` | Implemented & Verified |
| **Audit & Admin** | `GET` | `/api/audit/verify` | `holding_ceo` | Full SHA-256 hash chain + external HMAC checkpoint verify | `test_14`, `test_ent_02`, Docker Drill | Implemented & Verified |
| **Audit & Admin** | `POST` | `/api/audit/checkpoint` | `holding_ceo` | `audit_checkpoints` + external append-only JSONL anchor | `test_ent_02` | Implemented & Verified |
| **Audit & Admin** | `POST` | `/api/system/backup` | `holding_ceo` | Verified SQLite/encrypted backup + manifest + `audit_logs` | `test_15`, `test_ent_04` | Implemented & Verified |
| **Data Platform & SSE** | `GET` / `POST` | `/api/data/sources`, `/api/data/ingest`, `/api/data/market`, `/api/data/lineage/{record_id}`, `/api/data/quality`, `/api/data/reconciliations`, `/api/data/observability`, `/api/data/events/{event_id}/replay` | Role-scoped (`data_platform.view` / `data_platform.manage`) | `data_sources`, `raw_ingestions`, `data_events`, `quarantined_records`, `canonical_market_data`, `reconciliation_decisions` | `test_ent_05`, `test_ent_07` | Implemented & Verified |
| **Real-Time Events** | `GET` | `/api/events/stream` | Authenticated (role-filtered SSE + `Last-Event-ID` replay) | In-memory `EVENT_BUS` | `test_ent_05`, `benchmark_load.py` | Implemented & Verified |
| **AI Intelligence** | `POST` | `/api/ai/query` | Authenticated (`ai.query`, strictly read-only + prompt-injection guard) | Read-only queries + `AI_QUERY` audit | `test_ent_05` | Implemented & Verified |
| **External Webhooks** | `POST` | `/webhook/whatsapp` | `X-Webhook-Secret` + Replay Protection (`X-Webhook-Timestamp`, `X-Webhook-Nonce`) | `webhook_nonces`, `whatsapp_leads` | `test_01`, `test_18`, `test_ent_09`, `test_p0_06` | Implemented & Verified |

---

## 2. Frontend UI Functionality Audit (`UI_HTML` — Zero Fake Controls)

Every visible UI component in [`arkanos_energy_os_v5_0.py`](../../arkanos_energy_os_v5_0.py) is backed by live FastAPI endpoints with server-enforced RBAC, White & Gold (`#C49230`) styling, double-click `withBusy()` locking on financial actions, confirmation dialogs, error toasts, and empty-state rendering:

| Component | Backend Dependency | Role Visibility | UX Reliability Controls | Verification |
|---|---|---|---|---|
| Login Form (`#login_box`) | `POST /api/auth/login` | Public | Enter-key submit, error toast, password clear | Browser UAT PASS |
| Sticky Header & Action Bar (`.top-wrap`, `.bar`) | Exports, `/api/audit/verify`, `/api/audit/checkpoint`, `/api/system/backup`, `/api/auth/change-password`, `/api/auth/logout` | Role-filtered (`show()`) | Mobile static header (`<=768px`), currency switcher (`#display_cur`) | Browser UAT PASS |
| Executive Banner & Global Search (`#global_search`) | Live filter → `GET /api/payments?q=...` | Authenticated | Real-time payment table filtering + empty state | Browser UAT PASS |
| Category Navigation (`.cat-nav`, `.cat-pill`) | Smooth anchor focus across visible sections | Authenticated | Active `#F8F4EA` pale-gold state, scrollable on mobile | Browser UAT PASS |
| Operational & Financial KPI Cards (`#k_*`, `#fin_kpis`) | `GET /api/dashboard-data`, `GET /api/finance` | Role-scoped | Live DB totals + `.cur-chip` LTR isolation | Browser UAT PASS |
| Alerts Panel (`#pnl_alerts`) | `GET /api/alerts` | Role-scoped | Severity badges (`no`/`warn`/`ok`) + clean empty state | Browser UAT PASS |
| Payment Creation (`#pnl_pay_form`) | `POST /api/payments` (`Idempotency-Key`) | `holding_ceo`, `accountant` | `withBusy('add_payment')` lock, dynamic account filter by currency/method, available balance hint | Browser UAT PASS |
| Payment History & Modal (`#pnl_pay_list`, `#pay_modal`) | `GET /api/payments`, `GET /api/payments/{pid}`, `/approve`, `/reject`, `/reverse`, `/api/docs/voucher/{pid}` | `holding_ceo`, `accountant` (approve/reject/reverse CEO-only) | `withBusy()` button locks, confirmation on `approvePay`, mandatory reason prompt on reject/reverse, 8-field live filters | Browser UAT PASS |
| Payment Accounts (`#pnl_accounts`, `#pnl_acc_add`) | `GET /api/accounts`, `POST /api/accounts`, `/toggle` | View: CEO/Acc; Add/Toggle: CEO only | Last-4-digit reference validation (`maxlength=24` -> backend enforces `<=6`), masked refs | Browser UAT PASS |
| Deals, Suppliers, Trips, Trucks, Maintenance, Holding, FX, Audit, Intelligence & Anomalies | Corresponding live `/api/*` endpoints | Strict role-based `show()` + backend RBAC | Confirmation dialogs on cancel & holding transfer, empty states, live SSE auto-refresh | Browser UAT PASS |
