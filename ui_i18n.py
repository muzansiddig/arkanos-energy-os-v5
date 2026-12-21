"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — Complete Bilingual (AR / EN) I18N Engine

Provides 100% Arabic <-> English translation across:
- All 12 module views, headers, forms, labels, placeholders, selects, tables, modals & subtabs
- Dynamic JS renderers (KPIs, badges, alerts, activity feed, accounts, GL, security, metrics)
- Alerts, toasts, confirm/prompt dialogs, and API error messages
- Automatic RTL (ar) <-> LTR (en) document direction & localStorage persistence
"""
from __future__ import annotations

import hashlib
import json

I18N_EN_EXACT: dict[str, str] = {
    # Navigation & Shell
    "التنقل الرئيسي": "Main Navigation",
    "القائمة": "Menu",
    "تبديل القائمة": "Toggle Menu",
    "عملة العرض": "Display Currency",
    "الإدارة التنفيذية": "Executive",
    "نظرة عامة": "Overview",
    "العمليات التجارية": "Commercial Operations",
    "الصفقات والعقود": "Deals & Contracts",
    "الموردون والعملاء": "Suppliers & Leads",
    "الموردون وعملاء الواتساب": "Suppliers & WhatsApp Leads",
    "الإدارة المالية والمحاسبة": "Finance & Accounting",
    "المدفوعات والسندات": "Payments & Vouchers",
    "الحسابات البنكية": "Bank Accounts",
    "الحسابات البنكية والخزائن": "Bank Accounts & Treasuries",
    "الذمم والتدفق النقدي": "Receivables & Cash Flow",
    "الأستاذ العام والميزان": "General Ledger",
    "الصرف وتحويل القابضة": "FX & Holding Transfers",
    "أسعار الصرف وتحويلات القابضة": "FX Rates & Holding Transfers",
    "اللوجستيات والأسطول": "Logistics & Fleet",
    "الرحلات والبوالص": "Trips & Waybills",
    "الأسطول والصيانة": "Fleet & Maintenance",
    "الذكاء والأمان": "Intelligence & Security",
    "السوق والذكاء التحليلي": "Market & Analytics AI",
    "الأمان والإدارة": "Security & Admin",
    "الأمان وإدارة النظام": "Security & System Admin",
    "تسجيل الخروج": "Sign Out",
    "تسجيل الدخول": "Sign In",
    "بحث سريع بالسند / المرجع...": "Quick search voucher / ref...",
    "وضع الصيانة (القراءة فقط): تم إيقاف إدخال العمليات المالية مؤقتاً للحفاظ على سلامة البيانات، مع استمرار التقارير وتصدير CSV.": (
        "Read-Only Maintenance Mode: Financial write operations are temporarily paused for data safety; reports and CSV exports remain active."
    ),

    # Login & Modals
    "اسم المستخدم": "Username",
    "أدخل اسم المستخدم": "Enter username",
    "كلمة المرور": "Password",
    "أدخل كلمة المرور": "Enter password",
    "رمز التحقق الثنائي TOTP (عند التفعيل)": "2FA TOTP Code (if enabled)",
    "اختياري — 6 أرقام": "Optional — 6 digits",
    "تفاصيل الدفعة": "Payment Details",
    "تفاصيل الدفعة والسند": "Payment & Voucher Details",
    "إغلاق": "Close",

    # Overview
    "لوحة القيادة التنفيذية": "Executive Dashboard",
    "ملخص الأداء التشغيلي والمالي والتنبيهات النشطة حسب صلاحياتك.": (
        "Operational & financial performance summary and live alerts scoped to your role."
    ),
    "صافي أرباح النقل": "Net Freight Profit",
    "هوامش الصفقات المؤهلة": "Qualified Deal Margins",
    "الصفقات المؤهلة": "Qualified Deals",
    "شاحنات في الطريق": "Trucks In Transit",
    "رصيد احتياطي الصيانة": "Maintenance Reserve Balance",
    "المحول للقابضة": "Transferred to Holding",
    "التنبيهات والرقابة الفورية": "Real-Time Alerts & Controls",
    "أحدث النشاطات والوصول السريع": "Recent Activity & Quick Access",
    "صفقة جديدة": "New Deal",
    "تسجيل وتأهيل صفقة": "Create & qualify a deal",
    "المدفوعات والاعتمادات": "Payments & Approvals",
    "السندات والموافقات": "Vouchers & approvals",
    "الرحلات والأسطول": "Trips & Fleet",
    "إدارة الرحلات والبوالص والفاقد": "Manage trips, waybills & loss",
    "قيود القيد المزدوج": "Double-entry ledger",

    # Deals
    "الصفقات والعقود التجارية": "Commercial Deals & Contracts",
    "تأهيل صفقات البواخر والصهاريج والبراميل ومتابعة مراحل الوثائق والتحصيل.": (
        "Qualify vessel, tanker, and drum deals and track documentation and collections."
    ),
    "تصدير CSV الصفقات": "Export Deals CSV",
    "تسجيل الصفقة": "Submit Deal",
    "النوع": "Type",
    "باخرة B2B": "B2B Vessel",
    "صهاريج B2C": "B2C Tanker Truck",
    "براميل/زيوت B2C": "B2C Drums / Lubes",
    "العملة": "Currency",
    "العميل": "Client",
    "شركة تعدين / مستورد": "Mining Co. / Importer",
    "المنتج": "Product",
    "الكمية": "Volume",
    "سعر الوحدة": "Unit Price",
    "العمولة/الهامش للوحدة": "Commission / Unit Margin",
    "الوجهة": "Delivery Location",
    "الدفع": "Payment Terms",
    "نقدي/تحويل عند التسليم": "Cash / Transfer on Delivery",
    "تاريخ الاستحقاق (اختياري)": "Due Date (Optional)",
    "المورد (اختياري)": "Supplier (Optional)",
    "بدون مورد": "No Supplier",
    "تجاوز الحد الأدنى (CEO)": "Override Margin Floor (CEO)",
    "سجل الصفقات": "Deals Register",
    "الهامش": "Margin",
    "الوثائق والتحصيل": "Docs & Settlement",
    "إجراءات": "Actions",
    "الحالة": "Status",

    # Suppliers & WhatsApp
    "اعتماد الموردين الموثقين ومتابعة استفسارات وطلبات العملاء الواتساب.": (
        "Approve verified suppliers and track incoming WhatsApp customer inquiries."
    ),
    "اعتماد الموردين الموثقين ومتابعة استفسارات وطلبات العملاء الواردة عبر الواتساب.": (
        "Approve verified suppliers and track incoming WhatsApp customer inquiries."
    ),
    "إضافة مورد جديد": "Add New Supplier",
    "اسم المورد": "Supplier Name",
    "مورد معتمد": "Verified Supplier",
    "الدولة": "Country",
    "الإمارات / السعودية": "UAE / Saudi Arabia",
    "حفظ المورد": "Save Supplier",
    "دليل الموردين": "Suppliers Directory",
    "الاسم": "Name",
    "الوسطاء": "Chain Hops",
    "توثيق POP": "POP Verified",
    "طلبات وعملاء الواتساب": "WhatsApp Leads & Inquiries",
    "الوقت": "Time",
    "المرسل": "Sender",
    "الرسالة": "Message",
    "الجدية": "Intent",

    # Payments
    "المدفوعات، السندات والاعتمادات": "Payments, Vouchers & Approvals",
    "إنشاء سندات القبض والصرف مع ترحيل تلقائي للأستاذ العام وفصل الصلاحيات.": (
        "Issue receipt & payment vouchers with automatic GL posting and segregation of duties."
    ),
    "تصدير CSV المدفوعات": "Export Payments CSV",
    "تسجيل دفعة": "Record Payment",
    "تسجيل دفعة (سند قبض / صرف)": "Record Payment (Receipt / Disbursement)",
    "الدفعات التي تتجاوز حد الاعتماد (للمحاسب) تنتظر موافقة المدير التنفيذي.": (
        "Accountant payments above the approval threshold await CEO approval."
    ),
    "التصنيف": "Category",
    "قبض صفقة (وارد)": "Deal Receipt (IN)",
    "قبض نولون (وارد)": "Freight Receipt (IN)",
    "سداد مورد (صادر)": "Supplier Payment (OUT)",
    "وقود (صادر)": "Fuel (OUT)",
    "نثريات سائق (صادر)": "Driver Allowance (OUT)",
    "صيانة (صادر)": "Maintenance (OUT)",
    "رواتب (صادر)": "Payroll (OUT)",
    "مصروفات أخرى (صادر)": "Other Expense (OUT)",
    "المبلغ": "Amount",
    "طريقة الدفع": "Payment Method",
    "نقدي": "Cash",
    "تحويل بنكي": "Bank Transfer",
    "محفظة إلكترونية": "Mobile Wallet",
    "شيك": "Cheque",
    "الحساب المالي": "Financial Account",
    "الصفقة المرتبطة": "Linked Deal",
    "الرحلة المرتبطة": "Linked Trip",
    "المورد المرتبط": "Linked Supplier",
    "الطرف الآخر": "Counterparty",
    "اسم الدافع/المستلم": "Payer / Payee Name",
    "رقم المرجع": "Reference No.",
    "رقم العملية": "Transaction Reference",
    "ملاحظات": "Notes",
    "تفاصيل اختيارية": "Optional details",
    "حفظ الدفعة": "Save Payment",
    "سجل المدفوعات": "Payments Ledger",
    "بحث بالسند / الطرف / المرجع": "Search voucher / counterparty / ref",
    "كل الحالات": "All Statuses",
    "مؤكدة": "Confirmed",
    "بانتظار الاعتماد": "Pending Approval",
    "مرفوضة": "Rejected",
    "معكوسة": "Reversed",
    "وارد + صادر": "IN + OUT",
    "وارد (قبض)": "IN (Receipt)",
    "صادر (صرف)": "OUT (Disbursement)",
    "كل التصنيفات": "All Categories",
    "قبض صفقة": "Deal Receipt",
    "قبض نولون": "Freight Receipt",
    "سداد مورد": "Supplier Payment",
    "وقود": "Fuel",
    "نثريات سائق": "Driver Allowance",
    "صيانة": "Maintenance",
    "رواتب": "Payroll",
    "مصروفات أخرى": "Other Expense",
    "كل العملات": "All Currencies",
    "كل الحسابات": "All Accounts",
    "من تاريخ": "From Date",
    "إلى تاريخ": "To Date",
    "السند": "Voucher",
    "التاريخ": "Date",
    "الطريقة / الحساب": "Method / Account",
    "الربط": "Linked Entity",
    "المنشئ / الاعتماد": "Created / Approved By",

    # Accounts & Treasury
    "متابعة الأرصدة المؤكدة، الحجوزات المعلّقة، والأرصدة المتاحة لكل عملة.": (
        "Monitor confirmed balances, pending reservations, and available liquidity per currency."
    ),
    "إضافة حساب مالي (CEO)": "Add Financial Account (CEO)",
    "اسم الحساب": "Account Name",
    "بنك الخرطوم - الجاري": "e.g. Operating USD Bank Account",
    "خزينة نقدية": "Cash Treasury",
    "حساب بنكي": "Bank Account",
    "تسهيل LC": "LC Facility",
    "البنك / الجهة": "Bank / Institution",
    "اسم البنك": "Bank name",
    "آخر 4 أرقام من الحساب (لا تُدخل الرقم الكامل)": "Last 4 digits (do not enter full account no.)",
    "مثال: 4321": "e.g. 4321",
    "إضافة حساب": "Add Account",
    "دليل الحسابات والأرصدة": "Accounts & Balances Directory",
    "الحساب / البنك": "Account / Bank",
    "الرصيد المؤكد / المتاح": "Confirmed / Available Balance",
    "تحويل داخلي بين الحسابات (Treasury Transfer · CEO)": "Internal Treasury Transfer (CEO)",
    "من حساب": "From Account",
    "إلى حساب": "To Account",
    "المبلغ (بعملة الحساب المصدر)": "Amount (Source Currency)",
    "بيان التحويل": "Transfer Memo",
    "تغذية حساب / تحويل خزينة": "Treasury funding / sweep",
    "تنفيذ التحويل وترحيل القيد": "Execute Transfer & Post GL",

    # Receivables & Cash Flow
    "الذمم المالية والتدفق النقدي": "Receivables & Cash Flow",
    "ملخص الأرصدة، أعمار الديون المستحقة، وكشوفات العملاء والتدفق النقدي الشهري.": (
        "Liquidity summary, customer aging schedule, account statements, and monthly cash flow."
    ),
    "ذمم العملاء (أعمار الديون)": "Customer Receivables (Aging)",
    "الصفقة": "Deal",
    "المتبقي": "Balance Due",
    "الاستحقاق / العمر": "Due Date / Age",
    "كشف": "Statement",
    "التدفق النقدي الشهري": "Monthly Cash Flow",
    "الشهر": "Month",
    "وارد": "Inflow",
    "صادر": "Outflow",
    "الصافي": "Net",

    # General Ledger
    "الأستاذ العام والمحاسبة (القيد المزدوج)": "General Ledger & Double-Entry Accounting",
    "دليل الحسابات، ميزان المراجعة متعدد العملات، القيود اليومية، إغلاق الفترات، ومطابقة البنوك.": (
        "Chart of Accounts, multi-currency Trial Balance, Financial Statements, Journal Entries, Period Closing & Bank Reconciliation."
    ),
    "تحديث الأستاذ العام": "Refresh General Ledger",
    "ميزان المراجعة والتدقيق": "Trial Balance & Reconciliation",
    "القوائم المالية (الدخل والميزانية)": "Financial Statements (P&L & Balance Sheet)",
    "دليل الحسابات والعملات": "Chart of Accounts & Currencies",
    "قيد يومي يدوي": "Manual Journal Entry",
    "الفترات المحاسبية": "Fiscal Periods",
    "مطابقة كشف البنك": "Bank Reconciliation",
    "ميزان المراجعة (Trial Balance)": "Trial Balance",
    "رقم الحساب": "Account Code",
    "مدين": "Debit",
    "دائن": "Credit",
    "الرصيد الصافي": "Net Balance",
    "بالدولار الوظيفي (مدين / دائن)": "Functional USD (Dr / Cr)",
    "قائمة الدخل (Income Statement · USD)": "Income Statement (P&L · USD)",
    "الحساب": "Account",
    "البند": "Line Item",
    "الرصيد (USD)": "Balance (USD)",
    "الميزانية العمومية (Balance Sheet · USD)": "Balance Sheet (USD)",
    "دليل حسابات الأستاذ العام (COA)": "Chart of Accounts (COA)",
    "الرمز": "Code",
    "الطبيعة": "Normal Side",
    "سجل العملات ودقة الكسور العشرية": "Currency Precision Registry",
    "الخانات العشرية": "Minor Units",
    "سياسة التقريب": "Rounding Policy",
    "عملة وظيفية": "Functional Eligible",
    "ترحيل قيد يومي متوازن (CEO)": "Post Balanced Journal Entry (CEO)",
    "تاريخ القيد": "Entry Date",
    "البيان / الوصف": "Description / Memo",
    "قيد تسوية أو ضخ رأس مال": "Adjusting entry or capital injection",
    "الحساب المدين (Debit)": "Debit Account",
    "الحساب الدائن (Credit)": "Credit Account",
    "المبلغ المتوازن": "Balanced Amount",
    "ترحيل القيد المحاسبي": "Post Journal Entry",
    "إغلاق فترة محاسبية (CEO)": "Close Fiscal Period (CEO)",
    "الفترة (YYYY-MM)": "Period (YYYY-MM)",
    "ملاحظة الإغلاق": "Closing Note",
    "إقفال شهري معتمد": "Audited monthly close",
    "إغلاق الفترة نهائياً": "Permanently Close Period",
    "الفترة": "Period",
    "أغلقت بواسطة": "Closed By",
    "وقت الإغلاق": "Closed At",
    "ملاحظة": "Note",
    "تسجيل مطابقة كشف بنك": "Record Bank Reconciliation",
    "تاريخ الكشف": "Statement Date",
    "الرصيد الختامي بكشف البنك": "Bank Statement Closing Balance",
    "تنفيذ المطابقة": "Run Reconciliation",
    "سجل المطابقات البنكية": "Bank Reconciliations History",
    "كشف البنك": "Bank Statement",
    "الرصيد الدفتري": "Book Balance",
    "الفرق": "Variance",

    # FX & Holding
    "إدارة أسعار الصرف الرسمية (مع لقطات تاريخية غير قابلة للتعديل) وتوزيعات رأس المال لـ ARKANOS HOLDING.": (
        "Manage official exchange rates (with immutable historical snapshots) and ARKANOS HOLDING capital allocations."
    ),
    "تحديث أسعار الصرف (مقابل 1 USD)": "Update Exchange Rates (per 1 USD)",
    "السعر مقابل 1 USD": "Rate per 1 USD",
    "مثال: 3.75": "e.g. 3.75",
    "حفظ السعر وتوثيق اللقطة": "Save Rate & Record Snapshot",
    "لكل 1 USD": "Per 1 USD",
    "آخر تحديث": "Last Updated",
    "بواسطة": "Updated By",
    "تحويل الأرباح إلى ARKANOS HOLDING": "Transfer Profits to ARKANOS HOLDING",
    "احتياطي ذهب": "Gold Reserve",
    "رأس مال عامل": "Working Capital",
    "توسع": "Expansion",
    "تسوية شهرية": "Monthly settlement",
    "اعتماد التحويل للقابضة": "Approve Holding Transfer",

    # Trips & Fleet
    "توجيه الشاحنات، حساب صافي الأرباح والاحتياطي، ومتابعة التسليم الفعلي ونسب الفاقد.": (
        "Dispatch tankers, compute net profit & maintenance reserves, and track delivery loss ratios."
    ),
    "تصدير CSV الرحلات": "Export Trips CSV",
    "تسجيل رحلة نقل جديدة": "Dispatch New Trip",
    "لوحة الشاحنة": "Truck Plate",
    "خ 4521": "e.g. SD-4521",
    "السائق": "Driver",
    "اسم السائق": "Driver name",
    "المسار": "Route",
    "بورتسودان -> عطبرة": "Port Sudan -> Atbara",
    "اللترات المحمّلة": "Loaded Liters",
    "ساعات الرحلة": "Trip Hours",
    "النولون": "Freight Revenue",
    "تكلفة الوقود": "Fuel Cost",
    "نثريات السائق": "Driver Allowance",
    "مخصص صيانة (فارغ = 25% تلقائي)": "Maint. Reserve (blank = 25% auto)",
    "تلقائي 25%": "Auto 25%",
    "حفظ الرحلة": "Save Trip",
    "سجل الرحلات والفاقد": "Trips & Transit Loss Log",
    "الشاحنة": "Truck",
    "محمّل": "Loaded",
    "مُسلّم": "Delivered",
    "الفاقد": "Loss",
    "صافي الربح": "Net Profit",
    "التسليم": "Delivery",
    "التسليم وحساب الفاقد": "Delivery & Loss",
    "الأسطول وجدول الصيانة": "Fleet & Maintenance Schedule",
    "متابعة ساعات التشغيل، مواعيد تغيير الزيت، وتكاليف واحتياطيات الصيانة.": (
        "Track operating hours, oil service intervals, maintenance costs, and reserves."
    ),
    "إضافة شاحنة للأسطول": "Add Truck to Fleet",
    "خ 9900": "e.g. SD-9900",
    "دورة الزيت (ساعات)": "Oil Service Interval (hrs)",
    "إضافة شاحنة": "Add Truck",
    "تسجيل عملية صيانة": "Log Maintenance Service",
    "تغيير زيت": "Oil Change",
    "إطارات": "Tires",
    "فرامل": "Brakes",
    "محرك": "Engine",
    "أخرى": "Other",
    "التكلفة": "Cost",
    "ساعات التشغيل عند الصيانة": "Operating Hours at Service",
    "حفظ الصيانة": "Save Maintenance",
    "حالة الأسطول ومواعيد الصيانة": "Fleet Status & Service Due",
    "اللوحة": "Plate",
    "ساعات منذ الصيانة": "Hours Since Service",
    "الدورة": "Interval",
    "الاحتياطي": "Reserve",

    # Intelligence
    "استخبارات السوق والذكاء التحليلي": "Market Intelligence & Analytics AI",
    "مراقبة حداثة وموثوقية مصادر البيانات الخارجية والاستعلام التحليلي المقيّد بالصلاحيات (للقراءة فقط).": (
        "Monitor external data source freshness & reliability and query role-restricted read-only analytics AI."
    ),
    "سجل مصادر البيانات الخارجية": "External Data Sources Registry",
    "المصدر": "Source",
    "الفئة": "Category",
    "الحداثة": "Freshness",
    "الموثوقية": "Reliability",
    "المساعد التحليلي المقيّد بالصلاحيات (Read-Only AI)": "Role-Restricted Analytics Assistant (Read-Only AI)",
    "يعمل بوضع القراءة فقط؛ يميّز بين الحقائق الموثّقة والتقارير الخارجية والمقيدة، ويحظر أوامر التعديل أو حقن الأوامر.": (
        "Operates strictly read-only; separates verified facts from external/restricted sources and blocks mutations or prompt injection."
    ),
    "مثال: ما هي أسعار الصرف الحالية أو أرصدة المدفوعات؟": "e.g. What are the current FX rates or payment balances?",
    "تشغيل الاستعلام التحليلي": "Run Analytics Query",

    # Security & Admin
    "الأمان، المستخدمون وإدارة النظام": "Security, Users & System Admin",
    "حماية الحساب الشخصي (TOTP MFA)، إدارة المستخدمين والصلاحيات، سجل التدقيق الرقابي، ومراقبة صحة النظام.": (
        "Manage account security (TOTP MFA), users & RBAC permissions, tamper-evident audit log, and system health."
    ),
    "فحص سلامة السجل": "Verify Audit Chain",
    "نقطة تحقق خارجية": "Anchor Checkpoint",
    "نسخة احتياطية": "Create Backup",
    "CSV التدقيق": "Audit CSV",
    "حسابي والمصادقة الثنائية (MFA)": "My Account & 2FA (MFA)",
    "المستخدمون والصلاحيات": "Users & Roles",
    "التدقيق ورصد الشذوذ": "Audit & Anomaly Detection",
    "صحة ومؤشرات النظام": "System Health & Metrics",
    "كلمة المرور والمصادقة الثنائية (TOTP MFA)": "Password & Two-Factor Auth (TOTP MFA)",
    "تغيير كلمة المرور": "Change Password",
    "إعداد رمز TOTP جديد": "Setup New TOTP Secret",
    "تفعيل MFA": "Enable MFA",
    "تعطيل MFA": "Disable MFA",
    "رمز التحقق (6 أرقام من تطبيق المصادقة)": "Verification Code (6 digits from Authenticator)",
    "صلاحيات دوري الحالية (RBAC Deny-by-Default)": "My Current Role Permissions (RBAC Deny-by-Default)",
    "إنشاء مستخدم جديد (CEO)": "Create New User (CEO)",
    "كلمة المرور (10 أحرف على الأقل)": "Password (min 10 characters)",
    "الدور": "Role",
    "إنشاء المستخدم": "Create User",
    "إدارة المستخدمين": "User Management",
    "المستخدم": "User",
    "رصد الشذوذ الأمني والاحتيال المالي": "Security Anomalies & Fraud Detection",
    "القاعدة": "Rule",
    "الخطورة": "Severity",
    "الملخص": "Summary",
    "إجراء": "Action",
    "سجل التدقيق الرقابي (Audit Trail)": "Tamper-Evident Audit Trail",
    "الإجراء": "Action",
    "الكيان": "Entity",
    "التفاصيل": "Details",
    "أداء مسارات API الحية (P50 / P95 / P99 ms)": "Live API Route Latency (P50 / P95 / P99 ms)",
    "تحديث": "Refresh",
    "المسار": "Route",
    "الطلبات": "Requests",
    "الأخطاء": "Errors",

    # Bank / Static Labels & Dynamic JS exact strings
    "بنك الإمارات": "UAE Bank",
    "بنك السعودية": "Saudi Bank",
    "غير مؤكد": "Unverified",
    "مقيد": "Restricted",
    "بلا سعر": "No FX Rate",
    "لا توجد نشاطات حديثة بعد": "No recent activity yet",
    "لا توجد رحلات": "No trips found",
    "لا توجد صفقات": "No deals found",
    "لا يوجد سجل": "No audit entries",
    "لا توجد شاحنات": "No trucks registered",
    "لا يوجد موردون": "No suppliers found",
    "لا توجد رسائل": "No WhatsApp leads yet",
    "لا توجد تحويلات": "No holding transfers yet",
    "لا توجد دفعات": "No payments found",
    "لا توجد ذمم": "No open receivables",
    "لا توجد حركة": "No cash flow activity",
    "لا توجد قيود مرحّلة بعد": "No posted journal entries yet",
    "لا توجد فترات مسجّلة": "No fiscal periods recorded",
    "لا توجد مطابقات بنكية بعد": "No bank reconciliations yet",
    "لا توجد إيرادات أو مصروفات مرحّلة بعد": "No posted revenues or expenses yet",
    "لا توجد أرصدة ميزانية مرحّلة بعد": "No posted balance sheet accounts yet",
    "لا توجد مصادر": "No external sources registered",
    "✓ لا توجد تنبيهات نشطة": "✓ No active alerts",
    "✓ لا توجد أنماط شاذة مفتوحة": "✓ No open security anomalies",
    "سعر الجنيه السوداني غير مضبوط؛ لن يدخل في الإجماليات": "SDG FX rate is not set; excluded from consolidated totals",
    "لا يوجد حساب مناسب": "No matching active account",
    "لا يوجد حساب مناسب للعملة وطريقة الدفع": "No active account matches currency & payment method",
    "إجمالي أرصدة الحسابات": "Total Account Balances",
    "ذمم العملاء المستحقة": "Customer Receivables",
    "إجمالي الوارد المؤكد": "Total Confirmed Inflows",
    "إجمالي الصادر المؤكد": "Total Confirmed Outflows",
    "دفعات بانتظار الاعتماد": "Payments Pending Approval",
    "توازن ميزان المراجعة": "Trial Balance Status",
    "✓ متوازن 100%": "✓ 100% Balanced",
    "! غير متوازن": "! Unbalanced",
    "الإجمالي الوظيفي (USD)": "Functional Total (USD)",
    "مطابقة الدفعات مع الأستاذ العام": "Payments-to-GL Reconciliation",
    "إجمالي الإيرادات (USD)": "Total Revenue (USD)",
    "إجمالي المصروفات (USD)": "Total Expenses (USD)",
    "صافي الدخل (Net Income)": "Net Income (USD)",
    "معادلة الميزانية (الأصول = الخصوم + الملكية)": "Accounting Equation (A = L + E)",
    "✓ متطابقة 100%": "✓ 100% Balanced",
    "! غير متطابقة": "! Out of Balance",
    "إيراد": "Revenue",
    "مصروف": "Expense",
    "أصول": "Asset",
    "خصوم": "Liability",
    "ملكية": "Equity",
    "✓ نشط": "✓ Active",
    "موقوف": "Inactive",
    "✓ مفعّل": "✓ Active",
    "تبديل": "Toggle",
    "تبديل الحالة": "Toggle Status",
    "مؤهلة": "Eligible",
    "مغلقة": "Closed",
    "✓ مفتوحة": "✓ Open",
    "✓ متطابق": "✓ Balanced",
    "! فرق": "! Variance",
    "! مستحقة": "! Service Due",
    "✓ سليمة": "✓ Healthy",
    "✓ موثق": "✓ Verified",
    "عرض": "View",
    "سند": "Voucher",
    "اعتماد": "Approve",
    "رفض": "Reject",
    "عكس": "Reverse",
    "ترقية": "Advance",
    "تحصيل": "Collect",
    "تحصيل دفعة": "Collect Payment",
    "دفعة": "Pay",
    "إلغاء": "Cancel",
    "تسليم": "Deliver",
    "بوليصة": "Waybill",
    "كاذب": "False Positive",
    "زمن استجابة القاعدة": "DB Ping Latency",
    "الجلسات النشطة / SSE": "Active Sessions / SSE",
    "استهلاك الذاكرة (RSS)": "Process Memory (RSS)",
    "سلامة الأستاذ العام": "GL Integrity",
    "✓ سليم": "✓ Healthy",
    "الاتجاه / التصنيف": "Direction / Category",
    "الطريقة": "Method",
    "المرجع": "Reference",
    "المنشئ": "Created By",
    "الاعتماد": "Approved By",
    "قرار الإدارة": "Management Decision",
    "ملاحظة القرار": "Decision Note",
    "سعر الصرف المسجّل": "Recorded FX Rate",
    "المفتاح السري:": "Secret Key:",
    "لم تتوفر نتائج مطابقة": "No matching verified results found",
    "العملية قيد التنفيذ بالفعل، يرجى الانتظار...": "Operation already in progress, please wait...",
    "انتهت الجلسة": "Session expired — please sign in again",
    "أدخل مبلغاً موجباً": "Enter a positive amount",
    "أدخل سعرًا صالحًا": "Enter a valid positive exchange rate",
    "اختر حسابين مختلفين للتحويل": "Select two different accounts for transfer",
    "تم إنشاء المستخدم": "User created successfully",
    "تم تحديث حالة المستخدم وإلغاء جلساته النشطة": "User status updated and active sessions revoked",
    "تم الإلغاء": "Cancelled successfully",
    "تم تسجيل الصيانة": "Maintenance logged successfully",
    "تمت الإضافة": "Added successfully",
    "تسجيل الدفعات من صلاحية المحاسب أو المدير التنفيذي": "Recording payments requires Accountant or CEO role",
    "المتاح:": "Available:",
    "خزينة": "Cash",
    "بنك": "Bank",
    "محفظة": "Wallet",
    "تأكيد تحويل الأرباح إلى ARKANOS HOLDING؟": "Confirm profit transfer to ARKANOS HOLDING?",
    "تأكيد تنفيذ التحويل الداخلي وترحيل القيد في الأستاذ العام؟": "Confirm internal treasury transfer and GL journal posting?",
    "إلغاء هذه الرحلة؟": "Cancel this trip?",
    "إلغاء هذه الصفقة؟": "Cancel this deal?",
    "سبب الرفض:": "Rejection reason:",
    "سبب عكس الدفعة (إلزامي، 3 أحرف على الأقل):": "Reversal reason (mandatory, min 3 characters):",
    "أدخل اللترات المُسلّمة فعلياً:": "Enter actual delivered liters:",
    "كلمة المرور الحالية:": "Current password:",
    "كلمة المرور الجديدة (10 أحرف على الأقل):": "New password (min 10 characters):",
    "ملاحظة الإجراء الرقابي:": "Audit decision note:",
    "خطأ": "Error",
    # Alert types
    "فاقد": "Loss",
    "رحلة متأخرة": "Delayed Trip",
    "ذمم": "Receivables",
    "رقابة": "Control",
    "أمان": "Security",
    "سعر الصرف": "FX Rate",
}


def build_i18n_dict_js() -> str:
    """Return cacheable standalone JS defining the AR->EN translation dictionary."""
    return "window.__ARKANOS_I18N_EN=" + json.dumps(I18N_EN_EXACT, ensure_ascii=False, separators=(",", ":")) + ";"


I18N_ASSET_JS: str = build_i18n_dict_js()
I18N_ASSET_HASH: str = hashlib.sha256(I18N_ASSET_JS.encode("utf-8")).hexdigest()[:10]
I18N_ASSET_PATH: str = f"/assets/i18n-{I18N_ASSET_HASH}.js"


def build_i18n_js() -> str:
    """Return the lightweight inline AR/EN runtime; English dictionary loads lazily on demand."""
    return f"""
    /* ==================== BILINGUAL AR / EN ENGINE (LAZY DICT) ==================== */
    let LANG = (typeof localStorage !== 'undefined' && localStorage.getItem('arkanos_lang')) || 'ar';
    if (LANG !== 'en' && LANG !== 'ar') LANG = 'ar';
    let I18N_EN = (typeof window !== 'undefined' && window.__ARKANOS_I18N_EN) || {{}};
    let _I18N_LOAD_PROMISE = null;
    function ensureI18nLoaded() {{
      if (Object.keys(I18N_EN).length > 0) return Promise.resolve(I18N_EN);
      if (typeof window !== 'undefined' && window.__ARKANOS_I18N_EN) {{
        I18N_EN = window.__ARKANOS_I18N_EN;
        return Promise.resolve(I18N_EN);
      }}
      if (_I18N_LOAD_PROMISE) return _I18N_LOAD_PROMISE;
      _I18N_LOAD_PROMISE = new Promise((resolve) => {{
        const sc = document.createElement('script');
        sc.src = '{I18N_ASSET_PATH}';
        sc.async = true;
        sc.onload = () => {{ I18N_EN = window.__ARKANOS_I18N_EN || {{}}; resolve(I18N_EN); }};
        sc.onerror = () => resolve(I18N_EN);
        document.head.appendChild(sc);
      }});
      return _I18N_LOAD_PROMISE;
    }}
    const I18N_REGEX = [
      [/^صفقة #(\\d+)/g, 'Deal #$1'],
      [/^رحلة #(\\d+)/g, 'Trip #$1'],
      [/^مورد #(\\d+)/g, 'Supplier #$1'],
      [/المتاح:\\s*/g, 'Available: '],
      [/·\\s*متاح:\\s*/g, '· Avail: '],
      [/\\(المتاح:\\s*/g, '(Avail: '],
      [/·\\s*استحقاق:?\\s*/g, '· Due: '],
      [/·\\s*بلا سعر:\\s*/g, '· No FX: '],
      [/\\(بلا سعر\\)/g, '(No FX)'],
      [/متأخرة\\s+(\\d+)\\s+يوم/g, 'Overdue $1d'],
      [/^(\\d+)\\s+يوم$/g, '$1d'],
      [/·\\s*(\\d+)\\s+يوم\\s+\\(/g, '· $1d ('],
      [/^\\((\\d+)\\s+من\\s+(\\d+)\\)$/g, '($1 of $2)'],
      [/^(\\d+)\\s+دفعة بانتظار الاعتماد$/g, '$1 pending approval'],
      [/^✓\\s*(\\d+)\\s+قيد مطابق$/g, '✓ $1 reconciled'],
      [/^!\\s*(\\d+)\\s+فروقات$/g, '! $1 discrepancies'],
      [/^!\\s*(\\d+)\\s+خلل$/g, '! $1 issues'],
      [/^المصادر:\\s*/g, 'Sources: '],
      [/لا يوجد$/g, 'None'],
      [/^الدفعات التي تتجاوز\\s+([\\d,]+)\\s+USD\\s+\\(للمحاسب\\)\\s+تنتظر موافقة المدير التنفيذي\\.$/g,
       'Accountant payments exceeding $1 USD require CEO approval.'],
      [/^تم الحفظ \\| صافي الربح:\\s*/g, 'Saved | Net Profit: '],
      [/^تم التسليم \\| الفاقد:\\s*/g, 'Delivered | Loss: '],
      [/^تنبيه: الفاقد تجاوز الحد\\s*\\(([^)]+)\\)$/g, 'Warning: Loss exceeded tolerance ($1)'],
      [/^تم ترحيل القيد\\s+(\\S+)\\s+بنجاح$/g, 'Journal entry $1 posted successfully'],
      [/^تم التحويل\\s+(\\S+)\\s+بنجاح$/g, 'Transfer $1 completed successfully'],
      [/^نتيجة المطابقة:\\s*(\\S+)\\s*\\|\\s*الفرق:\\s*(.+)$/g, 'Reconciliation: $1 | Variance: $2'],
      [/^تأكيد اعتماد الدفعة #(\\d+)؟$/g, 'Confirm approval of payment #$1?'],
      [/^تأكيد إغلاق الفترة المحاسبية\\s+(\\S+)؟.*$/g, 'Confirm permanent close of fiscal period $1? Posting to it will be blocked.'],
      [/^سجل التدقيق سليم \\((\\d+) سطر موثّق\\)$/g, 'Audit chain verified ($1 signed records)'],
      [/^تم توثيق نقطة تحقق #(\\d+) حتى السطر #(\\d+)$/g, 'External checkpoint #$1 anchored through entry #$2'],
      [/^(\\d+)\\s+دفعة بانتظار اعتماد المدير التنفيذي$/g, '$1 payment(s) awaiting CEO approval'],
      [/^(\\d+)\\s+صفقة متأخرة السداد.*$/g, '$1 deal(s) have overdue receivables'],
      [/^(\\d+)\\s+صفقة بتجاوز حد الهامش خلال 7 أيام$/g, '$1 deal(s) with margin-floor override in last 7 days'],
      [/^(\\d+)\\s+دفعة معكوسة خلال 7 أيام$/g, '$1 reversed payment(s) in last 7 days'],
      [/^بيانات غير صالحة:\\s*/g, 'Invalid input: '],
    ];

    function translateText(str) {{
      if (LANG !== 'en' || !str) return str;
      const trimmed = str.trim();
      if (!trimmed) return str;
      if (Object.prototype.hasOwnProperty.call(I18N_EN, trimmed)) {{
        return str.replace(trimmed, I18N_EN[trimmed]);
      }}
      let out = trimmed;
      for (const [rx, rep] of I18N_REGEX) {{
        out = out.replace(rx, rep);
      }}
      // Fallback piece replacement for compound strings like "صفقة #1 — Client (Diesel)"
      if (out !== trimmed) return str.replace(trimmed, out);
      if (/[\\u0600-\\u06FF]/.test(out)) {{
        for (const [ar, en] of Object.entries(I18N_EN)) {{
          if (ar.length >= 3 && out.includes(ar)) out = out.split(ar).join(en);
        }}
        return str.replace(trimmed, out);
      }}
      return str;
    }}

    function t(ar, en) {{
      if (LANG !== 'en') return ar;
      return en !== undefined ? en : translateText(ar);
    }}

    let _I18N_APPLYING = false;
    let _I18N_EVER_EN = false;
    let _i18nObs = null;
    let _i18nTimer = 0;

    function _obsConnect() {{
      if (_i18nObs && LANG === 'en' && document.body) {{
        _i18nObs.observe(document.body, {{ childList: true, subtree: true }});
      }}
    }}

    function applyI18n(root = document.body) {{
      if (_I18N_APPLYING || !root) return;
      _I18N_APPLYING = true;
      if (_i18nObs) _i18nObs.disconnect();
      try {{
        const targetDir = LANG === 'en' ? 'ltr' : 'rtl';
        if (document.documentElement.lang !== LANG) document.documentElement.lang = LANG;
        if (document.documentElement.dir !== targetDir) document.documentElement.dir = targetDir;
        const btnLabel = LANG === 'en' ? 'العربية' : 'EN';
        const b1 = $('lang_toggle_btn'); if (b1 && b1.textContent !== btnLabel) b1.textContent = btnLabel;
        const b2 = $('login_lang_btn'); if (b2 && b2.textContent !== btnLabel) b2.textContent = btnLabel;
        if (LANG === 'ar' && !_I18N_EVER_EN) return;
        if (LANG === 'en') _I18N_EVER_EN = true;

        // Attributes: placeholder, title, aria-label
        const attrEls = root.querySelectorAll ? root.querySelectorAll('[placeholder],[title],[aria-label]') : [];
        attrEls.forEach(el => {{
          ['placeholder', 'title', 'aria-label'].forEach(attr => {{
            const cur = el.getAttribute(attr);
            if (!cur) return;
            const key = 'i18nOrig_' + attr.replace('-', '_');
            if (!el.dataset[key] && /[\\u0600-\\u06FF]/.test(cur)) el.dataset[key] = cur;
            const orig = el.dataset[key];
            if (orig) {{
              const nextVal = LANG === 'en' ? translateText(orig) : orig;
              if (cur !== nextVal) el.setAttribute(attr, nextVal);
            }}
          }});
        }});

        // Text nodes across the subtree
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
        let node;
        while ((node = walker.nextNode())) {{
          const parent = node.parentElement;
          if (!parent || parent.tagName === 'SCRIPT' || parent.tagName === 'STYLE' || parent.tagName === 'CODE') continue;
          if (parent.id === 'lang_toggle_btn' || parent.id === 'login_lang_btn') continue;
          const val = node.nodeValue;
          if (!val || !val.trim()) continue;
          if (!node._i18nOrig && /[\\u0600-\\u06FF]/.test(val)) node._i18nOrig = val;
          if (node._i18nOrig) {{
            const target = LANG === 'en' ? translateText(node._i18nOrig) : node._i18nOrig;
            if (node.nodeValue !== target) node.nodeValue = target;
          }}
        }}
      }} finally {{
        if (_i18nObs) _i18nObs.takeRecords();
        _I18N_APPLYING = false;
        _obsConnect();
      }}
    }}

    async function setLang(next) {{
      LANG = next === 'en' ? 'en' : 'ar';
      try {{ localStorage.setItem('arkanos_lang', LANG); }} catch (_) {{}}
      if (_i18nObs && LANG !== 'en') _i18nObs.disconnect();
      if (LANG === 'en') await ensureI18nLoaded();
      applyI18n(document.body);
      if (ROUTE_META[CURRENT_ROUTE] && $('crumb_group') && $('crumb_title')) {{
        $('crumb_group').textContent = translateText(ROUTE_META[CURRENT_ROUTE][0]);
        $('crumb_title').textContent = translateText(ROUTE_META[CURRENT_ROUTE][1]);
      }}
      if ($('app') && !$('app').classList.contains('hidden')) {{
        refresh().then(() => {{
          if (CURRENT_ROUTE === 'gl') loadGL();
          if (CURRENT_ROUTE === 'security') loadSecurityModule();
          applyI18n(document.body);
        }}).catch(() => applyI18n(document.body));
      }}
    }}

    function toggleLang() {{
      setLang(LANG === 'en' ? 'ar' : 'en');
    }}

    if (typeof MutationObserver !== 'undefined') {{
      _i18nObs = new MutationObserver(() => {{
        if (LANG !== 'en' || _I18N_APPLYING) return;
        if (_i18nTimer) return;
        _i18nTimer = setTimeout(() => {{
          _i18nTimer = 0;
          if (LANG === 'en' && !_I18N_APPLYING) applyI18n(document.body);
        }}, 40);
      }});
      _obsConnect();
    }}

    if (LANG === 'en') {{
      ensureI18nLoaded().then(() => applyI18n(document.body));
    }}
"""
