# ARKANOS ENERGY OS — Financial Security & Fraud Prevention Report

## 1. Payment Security Controls Verified

| Attack / Abuse Vector | Enforced Backend Control | Evidence |
|---|---|---|
| Unauthorized payment creation / approval / reversal | Server-side RBAC (`require_role` / `require_permission`) | `test_02` |
| Self-approval | `approve_payment()` checks `p["created_by"] != user["username"]` | `test_05_and_06` |
| Direct balance / settlement tampering | `POST/PATCH /api/deals` and `POST /api/trips*` reject manual `paid_amount`/`payment_collected` (`400`) | `test_01`, `test_04`, `test_09` |
| Payment replay / duplicate submission | `Idempotency-Key` in `idempotency_keys` inside `BEGIN IMMEDIATE` (`409` on mismatch) | `test_16` |
| Concurrent withdrawal / approval / collection race | `BEGIN IMMEDIATE` + WAL + in-tx balance & cap revalidation | `test_16` (6 withdrawals, 4 approvals, 5 deal collections) |
| Pending balance abuse | `available_balance = confirmed_balance - pending_out_reserved` enforced on auto-confirmed outflows | `test_08` |
| Reversal double-subtraction / double-reversal | Unified `EFFECTIVE_LEDGER_FILTER`, partial unique `reversal_of`, blocks reversing a `REV-` row, overdraft check on `IN` reversal | `test_01`, `test_08`, `test_11` |
| FX retroactive manipulation | Immutable `fx_snapshots` + `fx_snapshot_json` frozen per payment; historical collections never recomputed at new rates | `test_10`, `test_17`, `test_ent_05` |
| Voucher duplication | `UNIQUE` constraint on `payments.voucher_no` generated inside `BEGIN IMMEDIATE` | `test_16` |
| Bank account number leakage | Max 6-digit `account_ref` restriction + masked `••••XXXX` | `test_01`, `test_07`, browser UAT |

## 2. Implemented Automated Fraud & Anomaly Detection Rules (`security_engine.py`)

Alerts enter `security_anomalies` with status `OPEN` and explicit investigation workflow (`INVESTIGATING`, `CONFIRMED_INCIDENT`, `FALSE_POSITIVE`, `RESOLVED`) — **never automatically accusing users of fraud**:

1. **`THRESHOLD_STRUCTURING` (`HIGH`)**: 2+ payments by the same actor within 24h each between 80%–100% of `ARKANOS_APPROVAL_THRESHOLD_USD` (`$4,000–$5,000`).
2. **`REJECT_AND_RESUBMIT` (`MEDIUM`)**: Payment matching account, category, and amount of a rejected payment by the same user within 24h.
3. **`REPEATED_BENEFICIARY_AMOUNT` (`MEDIUM`)**: 3+ identical-amount outgoing payments to the same counterparty and account within 24h.
4. **`HIGH_FREQUENCY_BURST` (`MEDIUM`)**: >=10 payments created by one user within 10 minutes.
5. **`UNUSUAL_FX_SWING` (`HIGH`)**: Manual FX rate update changing by >= `ARKANOS_FX_SWING_ALERT_PCT` (default `15%`).

All tested in `test_ent_03_fraud_and_anomaly_detection` (PASSED).

## 3. Financial Reconciliation Integrity

- `SUM(account_balance)` per currency === `SUM(cashflow.net)` per currency across confirmed payments and reversed pairs.
- Deal `paid_amount` / `settlement_status` and Trip `payment_collected` derive exclusively from confirmed incoming linked payments using frozen historical FX snapshots and exact `Decimal` minor units.
- **Residual Financial Governance Decision**: `holding_ceo` currently auto-confirms self-created disbursements; executive board should decide whether to introduce a dual-executive sign-off limit for high-value CEO disbursements.
