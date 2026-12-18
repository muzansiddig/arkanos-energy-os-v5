# ARKANOS ENERGY OS — Security Governance Framework

## 1. Security Ownership & Accountability

| Role / Authority | Accountability | Risk Acceptance Scope |
|---|---|---|
| Executive Management (`holding_ceo`) | Overall security & financial risk ownership, exception approval, user provisioning, FX policy, backups, external audit checkpoints | Medium/Low residual operational risks; High risks require Holding Board sign-off |
| Security & Engineering Lead | Vulnerability management, code review, dependency hygiene, secret rotation, migration validation, monitoring | Technical control verification only (cannot unilaterally accept business financial risk) |
| Finance Operations (`accountant`) | Payment entry, reconciliation review, voucher generation, financial reporting | Zero risk-acceptance authority; cannot approve over-threshold or reverse payments |
| Commercial Desk (`broker`) | Supplier & deal management within margin floors | Zero financial disbursement or margin-override authority |
| Fleet Operations (`dispatcher`) | Truck, trip, delivery, loss, and maintenance operations | Zero financial disbursement or deal access |

## 2. Security Responsibility Matrix (Implemented & Enforced in `security_engine.py`)

Policy: **DENY BY DEFAULT** (`GET /api/security/permissions`).

| Capability | `holding_ceo` | `accountant` | `broker` | `dispatcher` |
|---|---|---|---|---|
| Access financial balances & payment history | YES | YES | NO (403) | NO (403) |
| Create payments (`RV`/`PV`) | YES (auto-confirm) | YES (`>$5,000` -> `PENDING`) | NO (403) | NO (403) |
| Approve / Reject / Reverse payments | YES (SoD: no self-approval) | NO (403) | NO (403) | NO (403) |
| Create / Deactivate payment accounts | YES | NO (403) | NO (403) | NO (403) |
| Modify FX rates (`POST /api/fx`) | YES (creates immutable `fx_snapshots`) | NO (403) | NO (403) | NO (403) |
| Manage users & revoke sessions (`/api/users*`) | YES | NO (403) | NO (403) | NO (403) |
| Export business CSVs | All (`trips`,`deals`,`payments`,`audit`) | `payments` only | `deals` only | `trips` only |
| Override deal margin floor | YES (audited + 7d alert) | NO (403) | NO (400) | NO (403) |
| Verify audit chain & create signed checkpoints | YES | NO (403) | NO (403) | NO (403) |
| Manage security anomalies & data sources | YES | Read-only data sources | Read-only data sources | Read-only data sources |

## 3. Identified Privilege Concentration & Conflicts of Interest

- **Identified Risk (`GOV-01`)**: Currently `holding_ceo` holds combined authority over user management, account creation, FX updates, payment creation (auto-confirmed), payment approvals, and reversals. While `approve_payment()` enforces Segregation of Duties (`created_by != approver`), CEO-created payments bypass the `PENDING` queue.
- **Governance Controls**: Quarterly privileged access review, external HMAC-signed audit checkpoints (`POST /api/audit/checkpoint`), mandatory anomaly review (`security_anomalies`), and executive decision point on introducing a secondary `security_admin` or dual-executive approval threshold.

## 4. Change, Exception & Incident Escalation Governance

- **Change Management**: All schema changes must flow through versioned migrations (`migrate_v4_3_to_v5_0.py`, `migrations/001_v5_enterprise_postgres.sql`) with dry-run, automated backup, and full pytest regression (`test_arkanos_v4_3.py` + `test_arkanos_v5_0.py` + `test_arkanos_enterprise.py`).
- **Exception Management**: Time-bound written approval with compensating control and expiry date.
- **Security KPIs**: Audit verification pass rate (`100%`), external checkpoint freshness, open High/Critical anomalies age (`<24h`), failed login spike count, backup restore drill pass rate (`100%`).
