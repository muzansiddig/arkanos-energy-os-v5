# ARKANOS ENERGY OS — Data Security & Privacy

- **Source Authentication & SSRF Prevention**: All external source URLs validated via `validate_outbound_url()` blocking private/loopback/link-local/cloud-metadata endpoints (`test_ent_05`).
- **Untrusted Content Isolation**: External text stripped of prompt-injection and `<script>` directives via `sanitize_untrusted_text()`; invalid records quarantined.
- **PII & Secret Minimization**: Bank references capped at <=6 digits & masked (`••••XXXX`); zero secrets in API responses, logs, or `/api/data/*`; zero internal business data shared externally without explicit configuration.
- **Encryption**: TLS 1.2/1.3 in transit; Fernet (`AES-128-CBC + HMAC-SHA256`) encrypted backups at rest (`backup_manager.py`).
