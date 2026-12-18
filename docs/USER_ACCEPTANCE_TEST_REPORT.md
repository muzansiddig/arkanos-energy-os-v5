# ARKANOS ENERGY OS v5.0-ENTERPRISE — User Acceptance Test (UAT) Report

## 1. Test Scope & Environment

- **Target Application**: `arkanos_energy_os_v5_0.py` (`version="5.0-ENTERPRISE"`) served live via `uvicorn arkanos_energy_os_v5_0:app --host 127.0.0.1 --port 8099 --workers 1`
- **Database**: Clean isolated SQLite UAT database (`uat_v5.db`)
- **Viewports Tested**:
  - Desktop: `1280×800`
  - Mobile: `390×844`
- **Roles Verified Live**: `holding_ceo`, `accountant`, `broker`, `dispatcher`
- **Host-Verified Origin**: `http://127.0.0.1:8099` (`blocked_origins: none`)

---

## 2. Defect Discovered & Resolved During UAT (Round 1 → Round 2)

During initial live browser UAT (Round 1), real browser execution uncovered a **critical frontend defect** invisible to API-only tests:
- **Root Cause**: In `UI_HTML`'s `req(url, opts={})` helper, `...opts` was spread *after* `headers: {...}`, causing requests that supplied `headers: {'Idempotency-Key': genKey()}` (`addAccount`, `addPayment`, `approvePay`, `rejectPay`, `reversePay`, `addHoldingTransfer`) to overwrite the default `X-Requested-With: arkanos` and `Content-Type: application/json` headers and fail with `HTTP 403 CSRF`.
- **Minor UX Findings Also Fixed**:
  1. `#acc_ref` had `maxlength="6"`, truncating pasted full account numbers instead of letting the backend validation toast fire. Updated to `maxlength="24"`.
  2. `#pnl_fleet_sup` was visible to `accountant`, and both truck/supplier inputs appeared to `broker`/`dispatcher`. Scoped `#pnl_fleet_sup` (`!acc`), `#box_add_truck` (`ceo || ops`), and `#box_add_sup` (`ceo || broker`).
  3. Receivables table and overdue alert now display explicit overdue days (`متأخرة 17 يوم`) matching contractual `due_date`.
- **Resolution & Regression Protection**: Fixed `req()` to destructure `const { headers = {}, ...rest } = opts` and merge headers after `...rest`, added regression assertions in `test_arkanos_v5_0.py`, restarted the UAT server on a clean database, and re-executed the entire UAT suite in Round 2.

---

## 3. Round 2 Final Browser UAT Results

| UAT ID | Scenario | Viewport / Role | Expected Behavior | Observed Result | Status |
|---|---|---|---|---|---|
| UAT-01 | Login screen, Arabic RTL, version badge | Desktop / Anon → CEO | `dir="rtl"`, `5.0-ENTERPRISE`, login succeeds, all CEO panels visible, `#t_col` absent from trip form | Verified `dir="rtl"`, `ARKANOS ENERGY OS 5.0-ENTERPRISE`, role badge `holding_ceo`, `#t_col` count = `0` | **PASS** |
| UAT-02 | Operational setup (Truck, Supplier, Trip, Deal with `due_date`) | Desktop / CEO | Truck `UAT-TRK-1`, Supplier `UAT Refinery`, Trip #1 (`1500 SAR`), Deal #1 (`20,000 USD`, `due_date: 2026-12-01`) persisted & displayed | All 4 created (`HTTP 200`); Trip #1 `net_profit: 475 SAR`; Deal #1 `QUALIFIED`; overdue alert & `متأخرة 17 يوم` displayed | **PASS** |
| UAT-03 | Account reference restriction & account creation | Desktop / CEO | `1234567890` rejected (`400`) with clear toast; `4321` accepted (`200`) and masked `••••4321` | `1234567890` returned `400` + exact Arabic error toast; `ENBD USD` created with masked `••••4321` | **PASS** |
| UAT-04 | `payDeal()` redirect & USD 3,000 confirmed receipt | Desktop / CEO | Clicking `دفعة` pre-fills `DEAL_RECEIPT` & Deal #1; saving creates `RV-000001` (`CONFIRMED`), Deal #1 `3000 USD · PARTIAL`, USD balance `3,000`, receivable `17,000 USD` | Verified `RV-000001` (`مؤكدة`), Deal #1 `3000 USD · PARTIAL`, balance `3,000`, receivable `17,000 USD` | **PASS** |
| UAT-05 | Accountant RBAC & pending queue (`6,000 USD` IN + `7,000 USD` OUT) | Desktop / Accountant | Finance visible; CEO/ops forms & `#pnl_fleet_sup` hidden; over-threshold entries become `PENDING`, alerts show `2`, balance/deal unchanged | All visibility checks passed; `RV-000002` & `PV-000003` entered `بانتظار الاعتماد`, alerts showed `2`, balance stayed `3,000` | **PASS** |
| UAT-06 | Payment History filter (`#f_status`) & View Detail modal (`#pay_modal`) | Desktop / Accountant | Filtering `PENDING` shows 2 rows; reset shows 3; clicking `عرض` opens modal with voucher & FX metadata | Filter showed exactly 2 rows (`PV-000003`, `RV-000002`); modal displayed `RV-000001`, `3000 USD`, `1.000000 (system)` | **PASS** |
| UAT-07 | Executive Approve, Reject & Reversal reconciliation | Desktop / CEO | Approve `6,000` → balance `9,000`, Deal #1 `9000`; Reject `7,000` → `مرفوضة`, balance `9,000`; Reverse `3,000` → `REV-000004`, Deal #1 `6000`, exact balance `6,000`, Cash Flow net `6,000` | Exact match: approved → `9,000` (avail `2,000`), rejected → avail `9,000`, reversed → `REV-000004`, Deal #1 `6000 USD`, balance `6,000`, Cash Flow `2026-12 USD` In `9,000` / Out `3,000` / Net `6,000` | **PASS** |
| UAT-08 | Audit Verify button (`#btn_verify`) | Desktop / CEO | Verifies SHA-256 chain & displays verified row count toast | Returned `ok: true`, `checked: 11`, toast `"سجل التدقيق سليم (11 سطر موثّق)"` | **PASS** |
| UAT-09 | Printable Voucher & Customer Statement | Desktop / CEO | Voucher #1 marks `معكوسة — ليس سندًا نهائيًا` + reason; Statement shows paid `6000.00`, remaining `14000.00`, confirmed `RV-000002`, separated non-confirmed `RV-000001` | Both rendered valid RTL Arabic HTML (`HTTP 200`) with exact data and status separation | **PASS** |
| UAT-10 | Broker & Dispatcher role visibility | Desktop / Broker & Dispatcher | Broker sees Deals/Suppliers (`#box_add_sup`), hides Finance/Trucks/Trip profit; Dispatcher sees Trips/Trucks/Maint (`#box_add_truck`), hides Finance/Deals/Suppliers | Verified exact panel visibility & KPI masking (`مقيد`) for both roles | **PASS** |
| UAT-11 | Mobile responsiveness (`390×844`) | Mobile / CEO | Zero page-level horizontal overflow; forms stack vertically; tables contained inside `.pnl` | Verified `body` width `375.2px`, panels `355.2px`, zero horizontal overflow, clean vertical stacking | **PASS** |

## 4. Console & Network Telemetry (Round 2)

- **JavaScript Console Errors**: `0`
- **Uncaught Page Errors**: `0`
- **Unexpected HTTP Errors**: `0`
- **Verdict**: **ACCEPTED (11 / 11 UAT scenarios PASSED)**
