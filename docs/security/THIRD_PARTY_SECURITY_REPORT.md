# ARKANOS ENERGY OS — Third-Party & Supply Chain Security Report

## 1. Software Dependencies Audit (`requirements.txt` & Installed Runtime)

| Dependency | Spec | Installed | Purpose | Supply Chain Risk & Control |
|---|---|---|---|---|
| `fastapi` | `>=0.115,<1` | `0.115.0` | Web API framework | Actively maintained; pin exact versions in lockfile (`pip freeze`) for production builds |
| `uvicorn` | `>=0.30,<1` | `0.30.6` | ASGI server | Actively maintained; run behind reverse proxy (`--workers 1` on SQLite) |
| `pydantic` | `>=2.7,<3` | `2.9.2` | Strict schema validation | Actively maintained; `allow_inf_nan=False` enforced |
| `httpx` | `>=0.27,<1` | `0.27.2` | Async outbound HTTP client | Used for `notify_ntfy`; protected by `validate_outbound_url()` SSRF guard |
| `cryptography` | `>=42,<55` | `50.0.2` | Fernet authenticated backup encryption | Industry-standard audited crypto library |
| `psycopg[binary]` | `>=3.2,<4` (optional) | Not installed locally | PostgreSQL production driver | Required only when `ARKANOS_DATABASE_URL=postgresql://...` is configured |
| Frontend JS/CSS | Zero external CDNs | Embedded in `UI_HTML` | Web UI | Zero third-party JS supply-chain / CDN hijacking risk! |

*Note: Offline sandbox environment prevented live `pip-audit` / OSV CVE database lookup; running `pip-audit -r requirements.txt` in CI/CD before production release is mandatory.*

## 2. Third-Party Service Risk Register

| Provider / Integration | Data Shared | Access Direction | Status | Risk & Mitigation |
|---|---|---|---|---|
| `ntfy.sh` (Notifications) | Alert summaries (client/voucher/amount) | Outbound only | Optional (`NTFY_TOPIC`) | **Risk**: Public `ntfy.sh` topics are guessable. **Mitigation**: Self-host `ntfy` or use authenticated private topics with high-entropy names; minimize sensitive details in push body; all calls audited in `external_actions_log`. |
| WhatsApp Webhook Gateway | Inbound lead phone & text | Inbound to `/webhook/whatsapp` | Active (requires `ARKANOS_WEBHOOK_SECRET`) | **Risk**: Spoofed leads. **Mitigation**: Constant-time `X-Webhook-Secret` validation + input length bounds + HTML escaping. |
| External Market/FX/AIS/Weather APIs | Inbound external data | Outbound poll / inbound ingest | Registered as `PENDING_VERIFICATION` / `DISABLED` | **Mitigation**: SSRF validation, quarantine on bad schema, freshness/staleness flags, prompt-injection sanitizer, never auto-executes payments. |
| Hosting / Cloud / TLS Proxy | All traffic & encrypted backups | Infrastructure | Deployment-specific | Require TLS 1.2+, encrypted volumes, least-privilege IAM, off-site backup isolation. |
