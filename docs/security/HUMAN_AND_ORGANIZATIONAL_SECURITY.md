# ARKANOS ENERGY OS — Human & Organizational Security

## 1. Joiner / Mover / Leaver (JML) Procedures

- **Joiner (Provisioning)**:
  - Named individual accounts ONLY via `POST /api/users` (`holding_ceo`); **shared role accounts (`ceo`, `accountant`, `broker`, `dispatcher`) must be replaced with named personal accounts in production**.
  - Assign minimum required role (`accountant`, `broker`, `dispatcher`); strong initial password (`>=12` chars) delivered via encrypted channel and rotated on first login via `POST /api/auth/change-password`.
- **Mover (Role Change)**:
  - Execute `POST /api/users/{uid}/role` — system automatically revokes ALL active DB and memory sessions for that user, forcing fresh re-authentication under the new permission scope (`test_ent_01`).
- **Leaver (Offboarding)**:
  - Execute `POST /api/users/{uid}/toggle` (`is_active = 0`) immediately upon notice/termination — active sessions are terminated immediately (`401`) and future logins blocked while preserving historical audit attribution (`test_ent_01`).

## 2. Privileged Access & Insider Threat Controls

- **Quarterly Access Recertification**: Export `GET /api/users` and `GET /api/security/permissions`; verify every active account against current HR roster.
- **Privileged Activity Monitoring**: Review `audit_logs`, `security_anomalies`, 7-day margin overrides, 7-day payment reversals, and external audit checkpoints weekly.
- **Anti-Phishing & Operational Hygiene**: Never share session cookies or passwords; verify external bank changes out-of-band via voice/signed letterhead; prohibit unapproved shadow-IT spreadsheets for payment tracking.
- **Key-Person Dependency**: Document break-glass secondary `holding_ceo` recovery procedure stored sealed offline (physical safe) so unavailability of one executive does not halt approvals or backups.
