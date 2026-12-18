# ARKANOS ENERGY OS — Security Monitoring & Audit Plan

## 1. Monitored Events & Audit Schema

Every security-relevant action writes to `audit_logs` (with SHA-256 `prev_hash`/`row_hash`, `source_ip`, `correlation_id`, `outcome`, `hash_alg='SHA-256'`) and/or structured `arkanos.energy` logs (never logging passwords, session tokens, or full account numbers):
- Auth: `LOGIN_FAILED`, `CHANGE_PASSWORD`, `CREATE_USER`, `TOGGLE_USER`, `CHANGE_ROLE`
- Financial: `CREATE_ACCOUNT`, `TOGGLE_ACCOUNT`, `CREATE_PAYMENT`, `APPROVE_PAYMENT`, `REJECT_PAYMENT`, `REVERSE_PAYMENT`, `HOLDING_TRANSFER`, `SET_FX`
- Operational: `CREATE_SUPPLIER`, `CREATE_DEAL`, `UPDATE_DEAL`, `CREATE_TRUCK`, `CREATE_TRIP`, `DELIVER_TRIP`, `CANCEL_TRIP`, `CREATE_MAINTENANCE`
- Integrity & Data: `BACKUP_DB`, `AUDIT_CHECKPOINT`, `UPDATE_ANOMALY`, `REGISTER_DATA_SOURCE`, `DATA_INGEST`, `REPLAY_DATA_EVENT`, `AI_QUERY`

## 2. Detection Layers

1. **9 Operational & Compliance Alerts (`GET /api/alerts`)**: Pending payments, excessive trip loss (>0.50%), delayed transit (>72h), maintenance due, overdue receivables, 7d deal margin overrides, 7d reversed payments, >=3 failed logins in 24h, missing FX rates.
2. **5 Fraud & Security Anomaly Rules (`GET /api/security/anomalies`)**: `THRESHOLD_STRUCTURING`, `REJECT_AND_RESUBMIT`, `REPEATED_BENEFICIARY_AMOUNT`, `HIGH_FREQUENCY_BURST`, `UNUSUAL_FX_SWING` — with deduplication (`dedupe_key`) to prevent alert fatigue and disposition workflow (`OPEN` -> `INVESTIGATING` -> `CONFIRMED_INCIDENT` / `FALSE_POSITIVE` / `RESOLVED`).
3. **External Signed Audit Checkpoints (`POST /api/audit/checkpoint` + `GET /api/audit/verify`)**: Independently detects local DB rewrite + hash recomputation (`test_ent_02`).
4. **Real-Time Live Push (`GET /api/events/stream`)**: Pushes `anomaly.detected` and financial events in real time to authorized sessions.

## 3. Detection Gaps (Disclosed)

- Successful logins (`LOGIN_SUCCESS`) and CSV export downloads (`EXPORT_CSV`) are not yet individually logged to `audit_logs` (recommended low-effort enhancement in Phase 2).
- External SIEM forwarding (syslog/OpenTelemetry) should be configured at the container/host logging driver layer in production.
