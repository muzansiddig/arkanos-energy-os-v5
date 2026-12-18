# ARKANOS ENERGY OS — Data Ecosystem Inventory

| Entity | Owner | Source of Truth | Storage Table | Format / Precision | Update Frequency | Classification | Retention | Consumers |
|---|---|---|---|---|---|---|---|---|
| User & Session | Executive / Security | ARKANOS Auth | `users`, `user_sessions`, `login_throttle` | Relational + PBKDF2 / SHA-256 hash | On login/admin | Restricted | Users: permanent (soft disable); Sessions: TTL | Auth, RBAC, Audit |
| Supplier | Commercial (`broker`) | ARKANOS | `suppliers` | Relational | On onboarding | Confidential | Permanent | Deals, Supplier Payments |
| Deal | Commercial (`broker`/`ceo`) | ARKANOS | `deals` | Relational (`Decimal` totals, ISO `due_date`) | On creation/stage/payment | Confidential | 7+ years | Finance, Receivables, FCO, Statement |
| Truck & Maintenance | Fleet (`dispatcher`) | ARKANOS | `trucks`, `maintenance_logs` | Relational (`Decimal` cost) | Per delivery/service | Internal | 7+ years | Dashboard, Alerts |
| Trip | Fleet (`dispatcher`) | ARKANOS | `trips` | Relational (`Decimal` profit/loss) | Per dispatch/delivery/receipt | Internal / Confidential | 7+ years | Finance, Waybill, Alerts |
| Payment Account | Executive (`ceo`) | ARKANOS | `payment_accounts` | Relational (masked `account_ref`) | On config | Confidential | Permanent (`ON DELETE RESTRICT`) | Payments, Finance |
| Payment & Reversal | Finance (`ceo`/`accountant`) | ARKANOS | `payments`, `idempotency_keys` | Relational + `amount_minor` INTEGER | Real-time transactional | Confidential | Permanent (append-only reversals) | Balances, Deals, Trips, Cash Flow, Vouchers |
| Holding Transfer | Executive (`ceo`) | ARKANOS | `holding_transfers` | Relational | Periodic | Confidential | 7+ years | Dashboard, Executive Reports |
| FX Rate & Snapshots | Treasury (`ceo`) | ARKANOS / External | `fx_rates`, `fx_snapshots` | Immutable `Decimal(6dp)` snapshots | Periodic / manual | Confidential | Permanent | Payments, KPIs, Alerts, AI |
| WhatsApp Lead | Commercial | WhatsApp Webhook | `whatsapp_leads` | Text + intent | Event-driven | Internal | 2+ years | Commercial Desk |
| Audit Log & Checkpoints | Security (`ceo`) | ARKANOS | `audit_logs`, `audit_checkpoints`, external JSONL | SHA-256 chain + HMAC-SHA256 | Every mutation | Confidential | 7+ years (WORM target) | Audit Verify, Compliance |
| Security Anomaly | Security (`ceo`) | Anomaly Engine | `security_anomalies` | JSON evidence + lifecycle | Real-time | Confidential | 7+ years | Security Desk, SSE |
| External Market & Intel | Data Platform | Registered External Sources | `data_sources`, `raw_ingestions`, `data_events`, `quarantined_records`, `canonical_market_data`, `reconciliation_decisions`, `external_actions_log` | Raw JSON + SHA-256 + Normalized Decimal | Polling/Webhook | Internal / Confidential | Raw: 2y; Canonical: 7y | Dashboard, Deals, AI, Observability |
