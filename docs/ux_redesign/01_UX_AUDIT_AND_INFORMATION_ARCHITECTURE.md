# ARKANOS ENERGY OS v5.0-ENTERPRISE
# Phase 1 & 2 — UX Audit, Information Architecture & Role-Based Navigation Blueprint

**Date:** 2026-12-18  
**Scope:** Complete UX & Information Architecture Transformation of [`arkanos_energy_os_v5_0.py`](../../arkanos_energy_os_v5_0.py)

---

## 1. Phase 1 — Existing UI/UX Audit

### 1.1 Current State Inventory & Usability Defects Identified
Prior to this redesign, ARKANOS ENERGY OS rendered **all 22 operational, financial, compliance, and intelligence panels on a single monolithic scrolling page** (`/`).

| Usability Problem | Concrete Evidence in Pre-Redesign UI | Impact on Enterprise Users |
|---|---|---|
| **Severe Page Overload** | All 6 operational KPIs, 5 financial KPIs, Trip form, Deal form, Holding transfer form, Truck/Supplier form, Maintenance form, Payment form, Add Account form, FX form, and 12 full data tables rendered vertically on one page | Extreme cognitive load, endless vertical scrolling, high error risk when switching tasks |
| **Mixed Unrelated Workflows** | Fleet maintenance, WhatsApp leads, FX rate management, customer receivables, and security anomalies lived on the same screen | Violates separation of operational domains; accountants saw unrelated layout scaffolding |
| **Overcrowded Top Header** | 10 action buttons (4 CSV exports, Audit Verify, Checkpoint, Backup, Currency, Password, Logout) crowded into `.bar` | Triggered multi-row wrapping on tablet/mobile and cluttered global chrome |
| **Missing UI for Live Enterprise Features** | Backend already implements **Double-Entry GL** (Chart of Accounts, Trial Balance, Manual Journal, Fiscal Periods, Bank Reconciliation, 10-category Reconciliation), **User & RBAC Management**, **TOTP MFA Setup**, and **System Observability Metrics (`/api/metrics`)** — yet none had dedicated UI pages! | High-value P0 financial & security features were API-only |
| **Pseudo-Navigation** | `.cat-nav` pills merely scrolled down the single giant page rather than isolating module workspaces | Users still had to mentally filter unrelated tables above and below |
| **Brand Color Overloaded as Status** | Pale gold `.ok` badges were reused for both brand accents and success status | Reduced immediate visual distinction between brand highlights and operational status |

---

## 2. Phase 2 — Target Information Architecture (Before vs. After)

### 2.1 Before → After Module Mapping

| Before (Single Page) | After (Dedicated Hash-Routed Module Pages) | Primary Users | Backend APIs |
|---|---|---|---|
| All 22 panels stacked vertically | **`#overview` Executive Overview** (4–6 core KPIs, active alerts, quick actions, concise recent activity) | All Roles (role-scoped) | `/api/dashboard-data`, `/api/finance`, `/api/alerts` |
| Deal form + Deals table mixed with trips | **`#deals` Deals & Contracts** (Qualification form, Deals table, stage progression, FCO print, `payDeal()` handoff) | CEO, Broker, Accountant (view/pay) | `/api/deals`, `/api/deals/{id}`, `/api/docs/fco/{id}`, `/api/export/deals.csv` |
| Suppliers + WhatsApp leads buried mid-page | **`#suppliers` Suppliers & Leads** (Supplier onboarding, Supplier directory, WhatsApp intake) | CEO, Broker | `/api/suppliers`, `/api/dashboard-data` |
| Payment form + Payments table buried below fleet | **`#payments` Payments & Vouchers** (Create RV/PV, 8-filter history, Payment detail modal, Approve/Reject/Reverse, Voucher print, CSV export) | CEO, Accountant | `/api/payments`, `/api/payments/{id}`, `/approve`, `/reject`, `/reverse`, `/api/docs/voucher/{id}`, `/api/export/payments.csv` |
| Accounts table + Add Account mixed with payments | **`#accounts` Payment Accounts** (Balances, pending reservations, available balance, CEO Add Account & Active toggle) | CEO, Accountant | `/api/accounts`, `/api/accounts/{id}/toggle` |
| Financial KPIs + Receivables + Cash Flow scattered | **`#receivables` Receivables & Cash Flow** (Financial summary KPIs, Customer Aging + Statements, Monthly Cash Flow) | CEO, Accountant | `/api/finance`, `/api/docs/statement` |
| *Previously API-only (no UI)* | **`#gl` General Ledger & Accounting** (Sub-tabs: Chart of Accounts & Currencies, Multi-Currency Trial Balance, Manual Journal Entry, Fiscal Periods & Closing, Bank Reconciliation & 10-Category GL Integrity Check) | CEO, Accountant | `/api/gl/accounts`, `/api/gl/currencies`, `/api/gl/trial-balance`, `/api/gl/journal`, `/api/gl/periods`, `/api/gl/periods/{p}/close`, `/api/gl/reconciliations`, `/api/gl/reconciliation-report` |
| FX + Holding transfers mixed in middle | **`#fx` Exchange Rates & Holding** (FX rate updates, immutable FX Snapshots history, Holding Capital Transfers) | CEO (edit), All (view FX) | `/api/fx`, `/api/fx/snapshots`, `/api/holding/transfer` |
| Trip form + Trips table mixed with deals | **`#trips` Trips & Waybills** (Trip dispatch, Delivery & Loss tracking, Waybill print, CSV export) | CEO, Dispatcher | `/api/trips`, `/deliver`, `/cancel`, `/api/docs/waybill/{id}`, `/api/export/trips.csv` |
| Truck add + Maintenance + Fleet table split across 3 rows | **`#fleet` Fleet & Maintenance** (Add Truck, Maintenance log, Fleet Operating Hours & Service Due status) | CEO, Dispatcher | `/api/trucks`, `/api/maintenance` |
| Data sources + AI box at very bottom | **`#intelligence` Market Intelligence & AI** (Data Sources Freshness/Reliability registry + Read-Only Permission-Filtered AI Assistant with `VERIFIED_FACT` / `SOURCE_REPORTED` / `ACCESS_RESTRICTED` badges) | All Roles (RBAC-filtered) | `/api/data/sources`, `/api/ai/query` |
| Audit + Anomalies + Header buttons scattered; Users/MFA/Metrics missing | **`#security` Security, Users & Administration** (Sub-tabs: User & RBAC Management, Security Anomalies & Audit Trail/Checkpoints/Backup, Live System Metrics `/api/metrics`, Personal TOTP MFA & Password Security) | CEO (Admin tabs), All Roles (Personal Security/MFA tab) | `/api/users`, `/api/security/permissions`, `/api/security/anomalies`, `/api/audit/verify`, `/api/audit/checkpoint`, `/api/system/backup`, `/api/metrics`, `/api/auth/mfa/*`, `/api/auth/change-password` |

*(Scope honesty: Modules not backed by backend tables — such as Warehouse Stock Inventory or Vessel AIS Maps — are intentionally omitted rather than mocked as fake placeholder pages.)*

---

## 3. Navigation Hierarchy & Role-Based Experience

### Desktop App Shell (RTL Arabic)
- **Collapsible Start Sidebar (`264px` expanded / `76px` collapsed):**
  - Brand identity (`ARKANOS ENERGY OS` · `5.0-ENTERPRISE`)
  - Grouped expandable categories:
    1. **الإدارة التنفيذية (Executive):** نظرة عامة (`#overview`)
    2. **العمليات التجارية (Commercial):** الصفقات والعقود (`#deals`), الموردون والعملاء (`#suppliers`)
    3. **الإدارة المالية والمحاسبة (Finance & GL):** المدفوعات والسندات (`#payments`), الحسابات البنكية (`#accounts`), الذمم والتدفق النقدي (`#receivables`), الأستاذ العام والميزان (`#gl`), الصرف والقابضة (`#fx`)
    4. **اللوجستيات والأسطول (Logistics):** الرحلات والبوالص (`#trips`), الأسطول والصيانة (`#fleet`)
    5. **الذكاء والبيانات (Intelligence):** السوق والذكاء التحليلي (`#intelligence`)
    6. **الأمان والإدارة (Security & Admin):** الأمان، المستخدمون والنظام (`#security`)
- **Minimal Top Header (`64px`):**
  - Mobile drawer toggle (`<= 1024px`) + Desktop sidebar collapse toggle
  - Active Page Breadcrumb (`المجموعة / الصفحة الحالية`)
  - Compact Global Quick Search (routes straight to `#payments` filter or searches active view)
  - Display Currency selector (`USD`/`SAR`/`AED`/`SDG`) + Live SSE status dot
  - User Profile dropdown / quick links (Role badge, MFA/Password, Logout)
- **Mobile & Tablet Layout (`<= 1024px`):**
  - Sidebar transforms into a smooth slide-in overlay drawer (`#sidebar_backdrop`).
  - Header remains single-row, compact, and uncluttered.
  - Tables scroll cleanly inside cards without causing body horizontal overflow.

### Role-Derived Visibility (UX Convenience — Backend Remains Sole Authority)
- **`holding_ceo`:** Full access to all 12 dedicated pages.
- **`accountant`:** `#overview`, `#deals` (view & collect), `#payments`, `#accounts` (view), `#receivables`, `#gl` (view/recon), `#intelligence`, `#security` (Personal MFA/Password only).
- **`broker`:** `#overview`, `#deals`, `#suppliers`, `#intelligence`, `#security` (Personal MFA/Password only).
- **`dispatcher`:** `#overview`, `#trips`, `#fleet`, `#intelligence`, `#security` (Personal MFA/Password only).

---

## 4. Design System Tokens

- **Brand Palette:** Primary Gold `#C49230` (hover `#AD7E24`, text-on-light `#8F6618`), Light Gold `#E8D5AA`, Pale Gold `#F8F4EA`, Main `#FFFFFF`, Secondary `#F3F4F6`, Primary Text `#252525`, Secondary Text `#777777`, Border `#E8E5DF`.
- **Distinct Semantic Status Tokens (Never Overloaded by Brand Gold):**
  - **Success (`badge-success` / `.ok`):** `#F0FDF4` bg · `#166534` text · `#BBF7D0` border (with `✓` / dot indicator)
  - **Warning (`badge-warn` / `.warn`):** `#FFFBEB` bg · `#B45309` text · `#FDE68A` border (with `•` indicator)
  - **Error (`badge-error` / `.no`):** `#FEF2F2` bg · `#B91C1C` text · `#FECACA` border (with `!` indicator)
  - **Info (`badge-info`):** `#EFF6FF` bg · `#1D4ED8` text · `#BFDBFE` border
