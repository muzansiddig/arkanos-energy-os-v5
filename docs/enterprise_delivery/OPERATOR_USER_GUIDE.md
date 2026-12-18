# ARKANOS ENERGY OS v5.0-ENTERPRISE — Daily Operator User Guide

This guide documents normal daily business operations across all four enterprise roles without developer intervention.

---

## 1. Roles & Permissions Summary

| Role | Primary Modules | Restricted Actions |
| :--- | :--- | :--- |
| **`holding_ceo`** | All 12 modules, approvals, reversals, period close, treasury transfers, user/role management, audit verification & backups | Cannot self-disable or self-demote |
| **`accountant`** | Payments, Accounts, Receivables, Cash Flow, General Ledger (read/reconcile), Financial Statements, Customer Statements, CSV exports | Payments above `APPROVAL_THRESHOLD_USD` (`$5,000`) queue as `PENDING` for CEO approval (Segregation of Duties); cannot approve/reverse own payments or close fiscal periods |
| **`broker`** | Commercial Deals, Suppliers, WhatsApp Leads, FCO documents, Customer Statements, Deals CSV | No access to treasury accounts, payments, GL, or user admin |
| **`dispatcher`** | Trips, Waybills, Fleet/Trucks, Maintenance Logs, Trips CSV | No access to deals, financials, GL, or user admin |

---

## 2. Core Daily Workflows

### A. Commercial Trading (`Deals` & `Suppliers`)
1. Open **الموردون (Suppliers)** → add verified refinery/supplier with supply mode and chain hops.
2. Open **الصفقات والعقود (Deals)** → create B2B Vessel, B2C Truck, or B2C Drum deal (set optional contractual `due_date`).
   - Margins below the configured floor require CEO approval (`override_margin`).
3. Advance document stage (`LOI_PENDING → FCO_SENT → NCNDA_IMFPA → POP_REVIEW → CONTRACTED`) and print official **FCO** directly from the table row.
4. Payments are **never** edited directly on deals; click **تحصيل / دفع** to jump straight to the Payments module pre-linked to the deal.

### B. Logistics & Fleet (`Trips` & `Fleet`)
1. Register tankers under **الأسطول والصيانة (Fleet)** with service intervals (hours).
2. Create a trip under **الرحلات والبوالص (Trips)** → print official **Waybill (بوليصة شحن)**.
3. Upon arrival, click **تسليم (Deliver)** and enter actual delivered liters; the system automatically calculates transit loss % and raises a high-severity alert if loss exceeds `LOSS_TOLERANCE_PCT` (`0.5%`).
4. Record oil changes and repairs under **الصيانة (Maintenance)**; oil changes automatically update the truck's service baseline hours and deduct from its maintenance reserve balance.

### C. Treasury & Payments (`Payments`, `Accounts`, `Receivables`)
1. Record incoming receipts (`DEAL_RECEIPT`, `FREIGHT_RECEIPT`) or outgoing disbursements (`SUPPLIER_PAYMENT`, `OPEX`, etc.) under **المدفوعات والسندات (Payments)**.
   - Every submission attaches a unique `Idempotency-Key` preventing accidental double-charges.
2. Payments exceeding the approval threshold enter `PENDING` status (outgoing `PENDING` payments immediately reserve account funds to prevent overdrafts).
3. CEO reviews pending items in **المدفوعات** → **اعتماد (Approve)** or **رفض (Reject with reason)**.
4. Posted (`CONFIRMED`) payments are **immutable**. To correct an error, CEO uses **عكس (Reverse with mandatory reason)**, which generates an exact counter-entry voucher (`REV-...`) and reversing GL journal entry.
5. Use **تحويل داخلي بين الحسابات (Treasury Transfer)** inside **الحسابات البنكية والخزائن** to transfer funds between active accounts with atomic balanced GL entries.
6. Print official **Receipt/Payment Vouchers** and **Customer Statements**, or export filtered **CSV** reports (with formula-injection protection).

### D. Accounting & General Ledger (`General Ledger`)
1. **ميزان المراجعة (Trial Balance)**: Verify multi-currency debit/credit balances and 100% payment-to-GL reconciliation.
2. **القوائم المالية (Financial Statements)**: Review live **Income Statement (P&L)** and **Balance Sheet** in functional USD (`Assets = Liabilities + Equity + Net Income`).
3. **قيد يومي يدوي (Manual Journal Entry)**: CEO posts balanced adjusting journals; unbalanced entries or closed-period dates are rejected at the database level.
4. **الفترات المحاسبية (Fiscal Periods)**: Close audited months (`YYYY-MM`) permanently to lock historical statements.
5. **مطابقة كشف البنك (Bank Reconciliation)**: Enter bank statement closing balance and date to record audited book-vs-bank variance.

### E. Security, MFA & Administration (`Security`)
1. Every user can change their password and enable/disable **TOTP 2FA (MFA)** under **حسابي والمصادقة الثنائية**.
2. CEO manages users under **المستخدمون والصلاحيات**: creating accounts, changing roles (which **immediately revokes** active sessions), or deactivating accounts (immediate revocation + login block).
3. Under **التدقيق ورصد الشذوذ**, CEO can verify the SHA-256 tamper-evident audit chain, anchor signed external checkpoints, triage open fraud/security anomalies (`Resolved` / `False Positive`), export Audit CSV, and inspect live API latency metrics (`P50 / P95 / P99`).

---

## 3. Maintenance Freeze & Incident Behavior
- When `ARKANOS_READ_ONLY_FREEZE=1` is enabled by operations (e.g., during planned database migration), a gold **READ-ONLY FREEZE** banner appears at the top of the workspace: all write actions return HTTP `503` cleanly while dashboards, statements, vouchers, and CSV exports remain fully accessible.
- If PostgreSQL experiences a transient outage, API requests return a clean `503 DATABASE_UNAVAILABLE` message with a correlation ID (`X-Correlation-ID`) and recover automatically once connectivity returns.
