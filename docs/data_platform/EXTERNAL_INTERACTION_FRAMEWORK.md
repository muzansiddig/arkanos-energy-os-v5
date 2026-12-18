# ARKANOS ENERGY OS — External Interaction Framework

Implemented via `validate_outbound_url()` (`security_engine.py`), `log_external_action()` (`data_platform.py`), and table `external_actions_log`.

## Controlled Two-Way Interaction Rules
- **Separation of Read vs Write**: External data ingestion (`POST /api/data/ingest`) is strictly read/informational and isolated from financial mutation endpoints. Outbound notifications (`notify_ntfy`) validate destination URLs against SSRF before dispatch.
- **Complete External Action Audit**: Every outbound dispatch records `actor`, `destination`, `action`, `payload_hash` (SHA-256), `status`, `response_ref`, `retry_count`, `auth_context`, and `created_at` in `external_actions_log`.
- **Untrusted Inbound Boundary**: WhatsApp webhooks require `X-Webhook-Secret` (constant-time compare) and all external payloads are sanitized and HTML-escaped.
