# ARKANOS ENERGY OS — Real-Time Connectivity Architecture

## Supported Connectivity Patterns

1. **REST API / Scheduled Polling (`POST /api/data/ingest` + `httpx` clients)**: SSRF-guarded (`validate_outbound_url`), idempotent (`Idempotency-Key` + `content_hash`), quota-counted (`quota_used`), error-classified. Polling is explicitly labeled `POLLING` (never misrepresented as streaming).
2. **Secure Webhooks (`/webhook/whatsapp` + extensible event hooks)**: Constant-time HMAC/secret verification, payload validation, deduplication, persistence.
3. **Server-Sent Events (`GET /api/events/stream`)**: Real-time server-to-browser push for authenticated users, permission-filtered by role, supporting `Last-Event-ID` missed-event replay and 15-second keepalive heartbeats (`test_ent_05`).
4. **WebSockets (Future Extension)**: Reserved for providers offering genuine tick-level streaming (e.g., licensed ICE/Platts/AIS feeds); not falsely claimed for polling-only sources.
