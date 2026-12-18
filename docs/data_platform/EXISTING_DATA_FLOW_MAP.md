# ARKANOS ENERGY OS — Existing Data Flow Map

```text
[Operators / Browsers] --(HTTPS + Cookie + CSRF + Idempotency-Key)--> [FastAPI API]
[WhatsApp Gateway]     --(X-Webhook-Secret)-------------------------> [/webhook/whatsapp]
[External Providers]   --(REST / Polling / Authorized Ingest)-------> [/api/data/ingest]
                                                                            │
   ┌────────────────────────────────────────────────────────────────────────┘
   ▼
[Validation & Normalization]
   ├── Operational / Financial -> BEGIN IMMEDIATE -> SQLite / PostgreSQL
   │     ├── Payments -> recompute_links (Deals / Trips) -> fx_snapshots
   │     ├── Fraud Rules -> security_anomalies
   │     └── Audit Hash Chain -> audit_logs -> External HMAC Checkpoint
   └── External Data -> raw_ingestions (immutable)
         ├── Invalid -> quarantined_records + data_events (DEAD_LETTER)
         └── Valid   -> canonical_market_data -> Multi-Source Reconciliation
                                                        │
   ┌────────────────────────────────────────────────────┘
   ▼
[Distribution & Consumption]
   ├── /api/dashboard-data, /api/finance, /api/payments, /api/alerts
   ├── /api/events/stream (Real-Time Permission-Filtered SSE -> Web UI)
   ├── /api/docs/{voucher,statement,waybill,fco} & /api/export/*.csv
   └── /api/ai/query (Read-Only, Permission-Filtered, Grounded Intelligence)
```
