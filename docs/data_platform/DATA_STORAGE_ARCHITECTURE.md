# ARKANOS ENERGY OS — Data Storage Architecture

## Storage Evaluation & Dual-Engine Support (`db_layer.py`)

| Tier | Local Dev / Test | Production Multi-User Target | Justification |
|---|---|---|---|
| Operational & Financial Transactions | SQLite 3 (WAL, FK ON, `BEGIN IMMEDIATE`) | **PostgreSQL 16** (`migrations/001_v5_enterprise_postgres.sql`, `docker-compose.yml`) | ACID, row-level locking, native `NUMERIC(18,2)`/`BIGINT`, multi-worker scalability |
| Raw Source Archive & Audit Checkpoints | `raw_ingestions` + local `audit_checkpoints.jsonl` | PostgreSQL `JSONB` + External WORM Object Storage | Immutable provenance & DBA-rewrite defense |
| Time-Series Market & FX History | `fx_snapshots`, `canonical_market_data` | PostgreSQL (partitioned by month / TimescaleDB when >10M rows) | Avoids premature TimescaleDB complexity until volume justifies it |
| Real-Time Pub/Sub & Sessions | DB `user_sessions` + in-process `LiveEventBus` | PostgreSQL `user_sessions` + Redis Pub/Sub (for multi-node SSE fanout) | Single-node works today with zero extra broker; Redis added only when scaling >1 app replica |
