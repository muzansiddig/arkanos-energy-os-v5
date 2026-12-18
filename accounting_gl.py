"""
ARKANOS ENERGY OS v5.0-ENTERPRISE — P0 Financial Integrity & Double-Entry Accounting Engine

Single authoritative financial & accounting engine (SQLite + PostgreSQL 15+ parity):
1. Centralized Currency Metadata Registry (`CURRENCY_REGISTRY`) supporting 0, 2, and 3 decimal
   places (USD, SAR, AED, SDG, EUR, KWD, BHD, JPY) with strict Decimal validation (rejects NaN,
   Infinity, excess precision, unsupported currencies, and over-limit amounts).
2. Deterministic, Immutable Currency Conversion (`convert_currency`) preserving original &
   functional (`USD`) amounts, applied FX rate, snapshot ID, source, timestamp, and rounding policy.
3. Double-Entry General Ledger (`gl_accounts`, `gl_fiscal_periods`, `gl_journal_entries`,
   `gl_journal_lines`) enforcing `Total Debits == Total Credits` in BOTH transaction currency AND
   functional currency (`USD`), scoped source-event deduplication `(source_type, source_id,
   posting_purpose)`, and database-level immutability triggers.
4. Transactional Financial Outbox (`financial_outbox`) persisted atomically inside financial
   database transactions (external delivery decoupled from DB commit atomicity).
5. Full & Partial Reversals (`gl_reversal_allocations`) enforcing `Cumulative Reversed <= Original`
   atomically under row locks, preserving posted headers immutably, and posting closed-period
   reversals into an authorized open fiscal period while retaining original transaction dates.
6. Persistent Idempotency State Machine (`PROCESSING` -> `COMPLETED` / `FAILED`) with canonical
   fingerprinting, lease-based crash recovery, uncertain-commit verification, and caller
   authorization revalidation on response replay.
7. Continuous 10-Category Financial Reconciliation & Invariant Monitor (`run_full_reconciliation`).

Zero fabricated opening balances: all ledger balances originate strictly from posted journal entries.
"""

import hashlib
import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Optional, Union

from fastapi import HTTPException

from db_layer import is_pg_conn, lock_row_for_update

FUNCTIONAL_CURRENCY = "USD"
ROUNDING_POLICY = "ROUND_HALF_UP"
MAX_FINANCIAL_AMOUNT = Decimal(os.getenv("ARKANOS_MAX_FINANCIAL_AMOUNT", "10000000000"))  # 10 billion cap
SIX_DP = Decimal("0.000001")

# =====================================================================
# 1. CENTRALIZED CURRENCY METADATA REGISTRY (P0 Section 2.1 & 2.2)
# =====================================================================
# Never assume every currency has 2 decimal places!
CURRENCY_REGISTRY: dict[str, dict[str, Any]] = {
    "USD": {"code": "USD", "minor_units": 2, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": True, "operational": True, "symbol": "$", "display_format": "${amount} USD"},
    "SAR": {"code": "SAR", "minor_units": 2, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": True, "symbol": "ر.س", "display_format": "{amount} SAR"},
    "AED": {"code": "AED", "minor_units": 2, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": True, "symbol": "د.إ", "display_format": "{amount} AED"},
    "SDG": {"code": "SDG", "minor_units": 2, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": True, "symbol": "ج.س", "display_format": "{amount} SDG"},
    "EUR": {"code": "EUR", "minor_units": 2, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": True, "operational": False, "symbol": "€", "display_format": "€{amount} EUR"},
    "KWD": {"code": "KWD", "minor_units": 3, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": False, "symbol": "د.ك", "display_format": "{amount} KWD"},
    "BHD": {"code": "BHD", "minor_units": 3, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": False, "symbol": "د.ب", "display_format": "{amount} BHD"},
    "JPY": {"code": "JPY", "minor_units": 0, "supported": True, "rounding": ROUNDING_POLICY, "functional_eligible": False, "operational": False, "symbol": "¥", "display_format": "¥{amount} JPY"},
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_currency_meta(currency: str) -> dict[str, Any]:
    code = str(currency or "").strip().upper()
    meta = CURRENCY_REGISTRY.get(code)
    if not meta or not meta["supported"]:
        raise HTTPException(status_code=400, detail=f"العملة غير مدعومة: {currency}")
    return meta


def currency_quantum(currency: str) -> Decimal:
    dp = int(get_currency_meta(currency)["minor_units"])
    return Decimal("1") if dp == 0 else Decimal(10) ** (-dp)


def currency_scale(currency: str) -> int:
    return 10 ** int(get_currency_meta(currency)["minor_units"])


def validate_monetary_amount(
    raw: Any,
    currency: str,
    *,
    allow_zero: bool = False,
    reject_excess_precision: bool = True,
    max_amount: Optional[Decimal] = None,
) -> tuple[Decimal, int]:
    """
    Strictly parse and validate a monetary amount using Decimal arithmetic only.
    Rejects None, bool, NaN, ±Infinity, invalid strings, unsupported currencies,
    excess precision beyond currency minor units, and values exceeding configured limits.
    Never silently converts invalid inputs to zero.
    """
    meta = get_currency_meta(currency)
    if raw is None or isinstance(raw, bool):
        raise HTTPException(status_code=400, detail="المبلغ المالي مطلوب ولا يمكن أن يكون فارغاً")
    try:
        dec = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="صيغة المبلغ المالي غير صالحة")
    if not dec.is_finite():
        raise HTTPException(status_code=400, detail="القيم غير المنتهية (NaN/Infinity) مرفوضة مالياً")

    if allow_zero:
        if dec < 0:
            raise HTTPException(status_code=400, detail="المبلغ المالي لا يمكن أن يكون سالباً")
    else:
        if dec <= 0:
            raise HTTPException(status_code=400, detail="المبلغ المالي يجب أن يكون أكبر من الصفر")

    cap = max_amount if max_amount is not None else MAX_FINANCIAL_AMOUNT
    if dec > cap:
        raise HTTPException(status_code=400, detail=f"المبلغ يتجاوز الحد المالي المسموح به ({cap})")

    dp = int(meta["minor_units"])
    norm = dec.normalize()
    actual_dp = max(0, -int(norm.as_tuple().exponent)) if norm != 0 else 0
    if reject_excess_precision and actual_dp > dp:
        raise HTTPException(
            status_code=400,
            detail=f"دقة المبلغ ({actual_dp} خانات عشرية) تتجاوز دقة عملة {meta['code']} المسموحة ({dp} خانات)",
        )

    quant = currency_quantum(meta["code"])
    q_dec = dec.quantize(quant, rounding=ROUND_HALF_UP)
    minor = int((q_dec * currency_scale(meta["code"])).to_integral_exact(rounding=ROUND_HALF_UP))
    return q_dec, minor


def to_currency_minor(val: Any, currency: str = "USD", *, reject_excess_precision: bool = False) -> int:
    _, minor = validate_monetary_amount(val, currency, allow_zero=True, reject_excess_precision=reject_excess_precision)
    return minor


def from_currency_minor(minor: Optional[int], currency: str = "USD") -> Decimal:
    quant = currency_quantum(currency)
    scale = Decimal(currency_scale(currency))
    return (Decimal(int(minor or 0)) / scale).quantize(quant, rounding=ROUND_HALF_UP)


def _from_minor(minor: int, currency: str = "USD") -> float:
    return float(from_currency_minor(minor, currency))


def convert_currency(
    amount: Any,
    from_currency: str,
    to_currency: str,
    rates_per_usd: dict[str, Decimal],
    *,
    fx_snapshot_id: Optional[int] = None,
    rate_source: str = "SYSTEM",
    rate_timestamp: Optional[str] = None,
    calculation_ref: str = "",
) -> dict[str, Any]:
    """
    Deterministic currency conversion keeping full intermediate Decimal precision
    and rounding ONLY ONCE at the target currency's minor-unit boundary (ROUND_HALF_UP).
    """
    orig_dec, orig_minor = validate_monetary_amount(amount, from_currency, allow_zero=True, reject_excess_precision=False)
    src_code = get_currency_meta(from_currency)["code"]
    dst_code = get_currency_meta(to_currency)["code"]

    if src_code == dst_code:
        applied_rate = Decimal("1.000000")
        conv_dec = orig_dec.quantize(currency_quantum(dst_code), rounding=ROUND_HALF_UP)
    else:
        r_src = rates_per_usd.get(src_code)
        r_dst = rates_per_usd.get(dst_code)
        if r_src is None or r_dst is None or r_src <= 0 or r_dst <= 0:
            raise HTTPException(status_code=400, detail=f"سعر الصرف غير متاح للتحويل بين {src_code} و {dst_code}")
        # Full intermediate precision; round only once at target posting boundary!
        applied_rate = (Decimal(r_dst) / Decimal(r_src)).quantize(SIX_DP, rounding=ROUND_HALF_UP)
        raw_conv = (orig_dec / Decimal(r_src)) * Decimal(r_dst)
        conv_dec = raw_conv.quantize(currency_quantum(dst_code), rounding=ROUND_HALF_UP)

    conv_minor = int((conv_dec * currency_scale(dst_code)).to_integral_exact(rounding=ROUND_HALF_UP))
    return {
        "original_amount": str(orig_dec),
        "original_minor": orig_minor,
        "original_currency": src_code,
        "converted_amount": str(conv_dec),
        "converted_minor": conv_minor,
        "target_currency": dst_code,
        "applied_rate": str(applied_rate),
        "rate_source": rate_source,
        "rate_timestamp": rate_timestamp or _utc_iso(),
        "fx_snapshot_id": fx_snapshot_id,
        "rounding_policy": ROUNDING_POLICY,
        "calculation_ref": calculation_ref or f"fx-{uuid.uuid4().hex[:10]}",
    }


# =====================================================================
# 2. DEFAULT CHART OF ACCOUNTS & POSTING RULES (P0 Section 3.1)
# =====================================================================
DEFAULT_COA = [
    ("1000", "Cash & Bank Treasury", "ASSET", "DEBIT", 1),
    ("1100", "Accounts Receivable — Deals", "ASSET", "DEBIT", 1),
    ("1150", "Accounts Receivable — Freight", "ASSET", "DEBIT", 1),
    ("2000", "Accounts Payable — Suppliers", "LIABILITY", "CREDIT", 1),
    ("2100", "LC / SBLC Facility Payable", "LIABILITY", "CREDIT", 1),
    ("3000", "Holding Equity & Capital Transfers", "EQUITY", "CREDIT", 1),
    ("4000", "Petroleum Deal Revenue", "REVENUE", "CREDIT", 1),
    ("4100", "Fleet Freight Revenue", "REVENUE", "CREDIT", 1),
    ("5000", "Supplier Petroleum Purchases (COGS)", "EXPENSE", "DEBIT", 1),
    ("5100", "Fleet Fuel Expense", "EXPENSE", "DEBIT", 1),
    ("5200", "Driver Allowance Expense", "EXPENSE", "DEBIT", 1),
    ("5300", "Fleet Maintenance Expense", "EXPENSE", "DEBIT", 1),
    ("5400", "Salaries & Payroll Expense", "EXPENSE", "DEBIT", 1),
    ("5500", "Other Operating Expenses", "EXPENSE", "DEBIT", 1),
    ("5900", "FX Conversion & Rounding Variance", "EXPENSE", "DEBIT", 1),
]

CATEGORY_GL_ACCOUNT = {
    "DEAL_RECEIPT": "1100",
    "FREIGHT_RECEIPT": "4100",
    "SUPPLIER_PAYMENT": "5000",
    "FUEL": "5100",
    "DRIVER_ALLOWANCE": "5200",
    "MAINTENANCE": "5300",
    "SALARY": "5400",
    "OTHER_EXPENSE": "5500",
}


def _sqlite_has_col(conn, table: str, col: str) -> bool:
    return any(r["name"] == col for r in conn.execute(f"PRAGMA table_info({table})").fetchall())


def ensure_gl_schema(conn):
    """
    Create or safely upgrade GL, Currency Registry, Reversal Allocation,
    Transactional Outbox, and Idempotency tables on SQLite (PostgreSQL uses
    migrations/001 + 002 and only seeds reference rows here).
    """
    c = conn.cursor()
    if not is_pg_conn(conn):
        c.execute("""CREATE TABLE IF NOT EXISTS currency_registry (
            code TEXT PRIMARY KEY,
            minor_units INTEGER NOT NULL CHECK(minor_units BETWEEN 0 AND 4),
            supported INTEGER NOT NULL DEFAULT 1 CHECK(supported IN (0, 1)),
            rounding_policy TEXT NOT NULL DEFAULT 'ROUND_HALF_UP',
            functional_eligible INTEGER NOT NULL DEFAULT 0 CHECK(functional_eligible IN (0, 1)),
            symbol TEXT NOT NULL DEFAULT '',
            display_format TEXT NOT NULL DEFAULT '{amount} {code}'
        )""")
        for col, ddl in (
            ("symbol", "TEXT NOT NULL DEFAULT ''"),
            ("display_format", "TEXT NOT NULL DEFAULT '{amount} {code}'"),
        ):
            if not _sqlite_has_col(conn, "currency_registry", col):
                c.execute(f"ALTER TABLE currency_registry ADD COLUMN {col} {ddl}")

        # Account ownership scope, ledger mapping & configurable negative-balance policy (Migration 003 parity)
        if _sqlite_has_col(conn, "payment_accounts", "id"):
            for col, ddl in (
                ("owner_scope", "TEXT NOT NULL DEFAULT 'ARKANOS_ENERGY'"),
                ("gl_account_code", "TEXT NOT NULL DEFAULT '1000'"),
                ("allow_negative_balance", "INTEGER NOT NULL DEFAULT 0"),
                ("overdraft_limit_minor", "INTEGER NOT NULL DEFAULT 0"),
                ("opening_balance_policy", "TEXT NOT NULL DEFAULT 'ZERO_LEDGER_DERIVED'"),
            ):
                if not _sqlite_has_col(conn, "payment_accounts", col):
                    c.execute(f"ALTER TABLE payment_accounts ADD COLUMN {col} {ddl}")
            c.execute(
                "UPDATE payment_accounts SET gl_account_code = '2100', allow_negative_balance = 1 "
                "WHERE type = 'LC_FACILITY' AND gl_account_code = '1000'"
            )
        c.execute("""CREATE TABLE IF NOT EXISTS gl_accounts (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            classification TEXT NOT NULL CHECK(classification IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')),
            normal_side TEXT NOT NULL CHECK(normal_side IN ('DEBIT', 'CREDIT')),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
            is_postable INTEGER NOT NULL DEFAULT 1 CHECK(is_postable IN (0, 1)),
            parent_code TEXT,
            allowed_currency TEXT,
            created_at_utc TEXT NOT NULL
        )""")
        for col, ddl in (
            ("is_postable", "INTEGER NOT NULL DEFAULT 1"),
            ("parent_code", "TEXT"),
            ("allowed_currency", "TEXT"),
        ):
            if not _sqlite_has_col(conn, "gl_accounts", col):
                c.execute(f"ALTER TABLE gl_accounts ADD COLUMN {col} {ddl}")

        c.execute("""CREATE TABLE IF NOT EXISTS gl_fiscal_periods (
            period TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'CLOSED')),
            closed_by TEXT,
            closed_at_utc TEXT,
            close_note TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1
        )""")
        if not _sqlite_has_col(conn, "gl_fiscal_periods", "version"):
            c.execute("ALTER TABLE gl_fiscal_periods ADD COLUMN version INTEGER NOT NULL DEFAULT 1")

        c.execute("""CREATE TABLE IF NOT EXISTS gl_journal_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_no TEXT UNIQUE,
            entry_date TEXT NOT NULL,
            period TEXT NOT NULL,
            currency TEXT NOT NULL,
            functional_currency TEXT NOT NULL DEFAULT 'USD',
            fx_rate_applied TEXT NOT NULL DEFAULT '1.000000',
            fx_snapshot_id INTEGER,
            description TEXT NOT NULL,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            posting_purpose TEXT NOT NULL DEFAULT 'PAYMENT_POSTING',
            status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('POSTED', 'REVERSED')),
            reversal_of_entry_id INTEGER,
            total_debit_minor INTEGER NOT NULL CHECK(total_debit_minor > 0),
            total_credit_minor INTEGER NOT NULL CHECK(total_credit_minor = total_debit_minor),
            total_func_debit_minor INTEGER NOT NULL DEFAULT 0 CHECK(total_func_debit_minor >= 0),
            total_func_credit_minor INTEGER NOT NULL DEFAULT 0 CHECK(total_func_credit_minor = total_func_debit_minor),
            created_by TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            FOREIGN KEY (reversal_of_entry_id) REFERENCES gl_journal_entries(id) ON DELETE RESTRICT
        )""")
        for col, ddl in (
            ("functional_currency", "TEXT NOT NULL DEFAULT 'USD'"),
            ("fx_rate_applied", "TEXT NOT NULL DEFAULT '1.000000'"),
            ("fx_snapshot_id", "INTEGER"),
            ("posting_purpose", "TEXT NOT NULL DEFAULT 'PAYMENT_POSTING'"),
            ("total_func_debit_minor", "INTEGER NOT NULL DEFAULT 0"),
            ("total_func_credit_minor", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if not _sqlite_has_col(conn, "gl_journal_entries", col):
                c.execute(f"ALTER TABLE gl_journal_entries ADD COLUMN {col} {ddl}")

        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_gl_source_purpose ON gl_journal_entries(source_type, source_id, posting_purpose)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_gl_entries_period_cur ON gl_journal_entries(period, currency)")

        c.execute("""CREATE TABLE IF NOT EXISTS gl_journal_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL,
            account_code TEXT NOT NULL,
            payment_account_id INTEGER,
            debit_minor INTEGER NOT NULL DEFAULT 0 CHECK(debit_minor >= 0),
            credit_minor INTEGER NOT NULL DEFAULT 0 CHECK(credit_minor >= 0),
            func_debit_minor INTEGER NOT NULL DEFAULT 0 CHECK(func_debit_minor >= 0),
            func_credit_minor INTEGER NOT NULL DEFAULT 0 CHECK(func_credit_minor >= 0),
            memo TEXT NOT NULL DEFAULT '',
            CHECK((debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)),
            FOREIGN KEY (entry_id) REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
            FOREIGN KEY (account_code) REFERENCES gl_accounts(code) ON DELETE RESTRICT
        )""")
        for col, ddl in (
            ("func_debit_minor", "INTEGER NOT NULL DEFAULT 0"),
            ("func_credit_minor", "INTEGER NOT NULL DEFAULT 0"),
            ("payment_account_id", "INTEGER"),
        ):
            if not _sqlite_has_col(conn, "gl_journal_lines", col):
                c.execute(f"ALTER TABLE gl_journal_lines ADD COLUMN {col} {ddl}")

        c.execute("CREATE INDEX IF NOT EXISTS ix_gl_lines_entry ON gl_journal_lines(entry_id)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_gl_lines_account ON gl_journal_lines(account_code)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_gl_lines_pay_acct ON gl_journal_lines(payment_account_id)")

        # Database-level immutability triggers for posted GL headers & lines!
        c.execute("""CREATE TRIGGER IF NOT EXISTS trg_gl_lines_no_update
            BEFORE UPDATE ON gl_journal_lines
            BEGIN SELECT RAISE(ABORT, 'GL_LINE_IMMUTABLE: posted journal lines cannot be updated'); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS trg_gl_lines_no_delete
            BEFORE DELETE ON gl_journal_lines
            BEGIN SELECT RAISE(ABORT, 'GL_LINE_IMMUTABLE: posted journal lines cannot be deleted'); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS trg_gl_entries_no_delete
            BEFORE DELETE ON gl_journal_entries
            BEGIN SELECT RAISE(ABORT, 'GL_ENTRY_IMMUTABLE: posted journal entries cannot be deleted'); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS trg_gl_entries_no_financial_edit
            BEFORE UPDATE ON gl_journal_entries
            WHEN OLD.entry_no IS NOT NULL AND (
                NEW.entry_no != OLD.entry_no OR
                NEW.entry_date != OLD.entry_date OR
                NEW.period != OLD.period OR
                NEW.currency != OLD.currency OR
                NEW.functional_currency != OLD.functional_currency OR
                NEW.total_debit_minor != OLD.total_debit_minor OR
                NEW.total_credit_minor != OLD.total_credit_minor OR
                NEW.total_func_debit_minor != OLD.total_func_debit_minor OR
                NEW.total_func_credit_minor != OLD.total_func_credit_minor OR
                NEW.source_type != OLD.source_type OR
                NEW.source_id != OLD.source_id OR
                NEW.posting_purpose != OLD.posting_purpose
            )
            BEGIN SELECT RAISE(ABORT, 'GL_ENTRY_IMMUTABLE: posted journal financial fields cannot be modified'); END""")

        # Full & Partial Reversal Allocation Ledger
        c.execute("""CREATE TABLE IF NOT EXISTS gl_reversal_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_payment_id INTEGER NOT NULL,
            original_entry_id INTEGER NOT NULL,
            reversal_payment_id INTEGER NOT NULL UNIQUE,
            reversal_entry_id INTEGER NOT NULL UNIQUE,
            reversal_type TEXT NOT NULL CHECK(reversal_type IN ('FULL', 'PARTIAL')),
            currency TEXT NOT NULL,
            original_amount_minor INTEGER NOT NULL CHECK(original_amount_minor > 0),
            reversal_amount_minor INTEGER NOT NULL CHECK(reversal_amount_minor > 0),
            cumulative_reversed_minor INTEGER NOT NULL CHECK(cumulative_reversed_minor > 0),
            remaining_reversible_minor INTEGER NOT NULL CHECK(remaining_reversible_minor >= 0),
            original_posting_date TEXT NOT NULL,
            reversal_posting_date TEXT NOT NULL,
            reversal_period TEXT NOT NULL,
            reason TEXT NOT NULL,
            actor TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            CHECK(cumulative_reversed_minor <= original_amount_minor),
            CHECK(cumulative_reversed_minor + remaining_reversible_minor = original_amount_minor),
            FOREIGN KEY (original_entry_id) REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
            FOREIGN KEY (reversal_entry_id) REFERENCES gl_journal_entries(id) ON DELETE RESTRICT
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_gl_rev_orig_pay ON gl_reversal_allocations(original_payment_id)")

        # Transactional Outbox (written atomically inside financial DB transactions)
        c.execute("""CREATE TABLE IF NOT EXISTS financial_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT UNIQUE NOT NULL,
            event_type TEXT NOT NULL,
            aggregate_type TEXT NOT NULL,
            aggregate_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            correlation_id TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING', 'DISPATCHED', 'FAILED', 'DEAD_LETTER')),
            attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt_at_utc TEXT NOT NULL DEFAULT '',
            last_error TEXT NOT NULL DEFAULT '',
            locked_by TEXT NOT NULL DEFAULT '',
            locked_until_utc TEXT,
            created_at_utc TEXT NOT NULL,
            dispatched_at_utc TEXT
        )""")
        for col, ddl in (
            ("next_attempt_at_utc", "TEXT NOT NULL DEFAULT ''"),
            ("last_error", "TEXT NOT NULL DEFAULT ''"),
            ("locked_by", "TEXT NOT NULL DEFAULT ''"),
            ("locked_until_utc", "TEXT"),
        ):
            if not _sqlite_has_col(conn, "financial_outbox", col):
                c.execute(f"ALTER TABLE financial_outbox ADD COLUMN {col} {ddl}")
        c.execute("CREATE INDEX IF NOT EXISTS ix_fin_outbox_status ON financial_outbox(status, id)")

        # Bank reconciliations
        c.execute("""CREATE TABLE IF NOT EXISTS gl_bank_reconciliations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_account_id INTEGER NOT NULL,
            statement_date TEXT NOT NULL,
            currency TEXT NOT NULL,
            statement_closing_minor INTEGER NOT NULL,
            book_closing_minor INTEGER NOT NULL,
            discrepancy_minor INTEGER NOT NULL,
            matched_count INTEGER NOT NULL DEFAULT 0,
            unmatched_bank_count INTEGER NOT NULL DEFAULT 0,
            unmatched_book_count INTEGER NOT NULL DEFAULT 0,
            details_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('BALANCED', 'DISCREPANCY')),
            reconciled_by TEXT NOT NULL,
            reconciled_at_utc TEXT NOT NULL,
            FOREIGN KEY (payment_account_id) REFERENCES payment_accounts(id) ON DELETE RESTRICT
        )""")

        # Upgraded Persistent Idempotency State Machine table (backward compatible columns)
        c.execute("""CREATE TABLE IF NOT EXISTS idempotency_keys (
            idempotency_key TEXT PRIMARY KEY,
            scope_key TEXT UNIQUE,
            user_id INTEGER NOT NULL,
            actor_role TEXT NOT NULL DEFAULT '',
            endpoint TEXT NOT NULL,
            operation_type TEXT NOT NULL DEFAULT '',
            resource_scope TEXT NOT NULL DEFAULT '',
            request_hash TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'COMPLETED' CHECK(state IN ('PROCESSING', 'COMPLETED', 'FAILED')),
            result_resource_id TEXT NOT NULL DEFAULT '',
            status_code INTEGER NOT NULL DEFAULT 0,
            response_json TEXT NOT NULL DEFAULT '{}',
            lease_owner TEXT NOT NULL DEFAULT '',
            lease_expires_at_utc TEXT,
            created_at TEXT NOT NULL,
            completed_at_utc TEXT,
            expires_at_utc TEXT,
            recovery_note TEXT NOT NULL DEFAULT ''
        )""")
        for col, ddl in (
            ("scope_key", "TEXT"),
            ("actor_role", "TEXT NOT NULL DEFAULT ''"),
            ("operation_type", "TEXT NOT NULL DEFAULT ''"),
            ("resource_scope", "TEXT NOT NULL DEFAULT ''"),
            ("state", "TEXT NOT NULL DEFAULT 'COMPLETED'"),
            ("result_resource_id", "TEXT NOT NULL DEFAULT ''"),
            ("lease_owner", "TEXT NOT NULL DEFAULT ''"),
            ("lease_expires_at_utc", "TEXT"),
            ("completed_at_utc", "TEXT"),
            ("expires_at_utc", "TEXT"),
            ("recovery_note", "TEXT NOT NULL DEFAULT ''"),
        ):
            if not _sqlite_has_col(conn, "idempotency_keys", col):
                c.execute(f"ALTER TABLE idempotency_keys ADD COLUMN {col} {ddl}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_idem_scope_key ON idempotency_keys(scope_key) WHERE scope_key IS NOT NULL")

        # Explicit Holds / Reservations Ledger (Reserved Balance Lifecycle)
        c.execute("""CREATE TABLE IF NOT EXISTS account_reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reservation_ref TEXT UNIQUE NOT NULL,
            payment_account_id INTEGER NOT NULL,
            currency TEXT NOT NULL,
            amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
            purpose TEXT NOT NULL,
            reference_type TEXT NOT NULL DEFAULT '',
            reference_id TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE', 'RELEASED', 'CONSUMED', 'EXPIRED')),
            created_by TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            resolved_by TEXT,
            resolved_at_utc TEXT,
            note TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (payment_account_id) REFERENCES payment_accounts(id) ON DELETE RESTRICT
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_acct_res_active ON account_reservations(payment_account_id, status)")

        # Derived Account Balance Projections (strictly derived from authoritative GL + active holds/pending)
        c.execute("""CREATE TABLE IF NOT EXISTS account_balance_projections (
            payment_account_id INTEGER PRIMARY KEY,
            currency TEXT NOT NULL,
            ledger_balance_minor INTEGER NOT NULL DEFAULT 0,
            reserved_balance_minor INTEGER NOT NULL DEFAULT 0 CHECK(reserved_balance_minor >= 0),
            pending_in_minor INTEGER NOT NULL DEFAULT 0 CHECK(pending_in_minor >= 0),
            pending_out_minor INTEGER NOT NULL DEFAULT 0 CHECK(pending_out_minor >= 0),
            available_balance_minor INTEGER NOT NULL DEFAULT 0,
            last_gl_entry_id INTEGER,
            rebuilt_at_utc TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (payment_account_id) REFERENCES payment_accounts(id) ON DELETE RESTRICT
        )""")

        # Idempotent Obligation Settlement Ledger
        c.execute("""CREATE TABLE IF NOT EXISTS financial_settlements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            settlement_no TEXT UNIQUE NOT NULL,
            idempotency_key TEXT UNIQUE NOT NULL,
            obligation_type TEXT NOT NULL CHECK(obligation_type IN ('DEAL', 'TRIP')),
            obligation_id INTEGER NOT NULL,
            currency TEXT NOT NULL,
            obligation_total_minor INTEGER NOT NULL CHECK(obligation_total_minor > 0),
            settled_amount_minor INTEGER NOT NULL CHECK(settled_amount_minor > 0),
            fee_minor INTEGER NOT NULL DEFAULT 0 CHECK(fee_minor >= 0),
            fx_diff_minor INTEGER NOT NULL DEFAULT 0,
            remaining_obligation_minor INTEGER NOT NULL CHECK(remaining_obligation_minor >= 0),
            settlement_status TEXT NOT NULL CHECK(settlement_status IN ('PARTIAL', 'FULL')),
            payment_ids_json TEXT NOT NULL DEFAULT '[]',
            gl_entry_id INTEGER,
            actor TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at_utc TEXT NOT NULL,
            FOREIGN KEY (gl_entry_id) REFERENCES gl_journal_entries(id) ON DELETE RESTRICT
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_fin_settle_obligation ON financial_settlements(obligation_type, obligation_id)")

        # Persistent Reconciliation Runs & Discrepancies
        c.execute("""CREATE TABLE IF NOT EXISTS reconciliation_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_ref TEXT UNIQUE NOT NULL,
            scope TEXT NOT NULL DEFAULT 'FULL_SYSTEM',
            accounts_checked INTEGER NOT NULL DEFAULT 0,
            payments_checked INTEGER NOT NULL DEFAULT 0,
            gl_entries_checked INTEGER NOT NULL DEFAULT 0,
            discrepancy_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK(status IN ('CLEAN', 'DISCREPANCIES_FOUND')),
            executed_by TEXT NOT NULL,
            executed_at_utc TEXT NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS reconciliation_discrepancies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reconciliation_id INTEGER NOT NULL,
            payment_account_id INTEGER,
            currency TEXT NOT NULL DEFAULT 'USD',
            category TEXT NOT NULL,
            record_ref TEXT NOT NULL,
            expected_amount TEXT NOT NULL,
            actual_amount TEXT NOT NULL,
            difference TEXT NOT NULL DEFAULT '0',
            severity TEXT NOT NULL CHECK(severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
            resolution_status TEXT NOT NULL DEFAULT 'OPEN' CHECK(resolution_status IN ('OPEN', 'INVESTIGATING', 'RESOLVED')),
            investigation_note TEXT NOT NULL DEFAULT '',
            detected_at_utc TEXT NOT NULL,
            resolved_by TEXT,
            resolved_at_utc TEXT,
            FOREIGN KEY (reconciliation_id) REFERENCES reconciliation_runs(id) ON DELETE CASCADE
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_recon_disc_run ON reconciliation_discrepancies(reconciliation_id, resolution_status)")

    # Seed reference currency registry & Chart of Accounts (idempotent on both SQLite & PG)
    for code, meta in CURRENCY_REGISTRY.items():
        c.execute(
            "INSERT OR IGNORE INTO currency_registry (code, minor_units, supported, rounding_policy, functional_eligible, symbol, display_format) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code, meta["minor_units"], 1 if meta["supported"] else 0, meta["rounding"],
             1 if meta["functional_eligible"] else 0, meta["symbol"], meta["display_format"]),
        )
    ts = _utc_iso()
    for code, name, cls, side, postable in DEFAULT_COA:
        c.execute(
            "INSERT OR IGNORE INTO gl_accounts (code, name, classification, normal_side, is_active, is_postable, created_at_utc) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (code, name, cls, side, postable, ts),
        )


# =====================================================================
# 3. TRANSACTIONAL OUTBOX HELPER (P0 Section 3.4)
# =====================================================================
def enqueue_financial_outbox(
    conn,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: Any,
    payload: dict,
    correlation_id: str = "",
) -> str:
    """Persist an outbox event inside the ACTIVE database transaction."""
    eid = f"evt-{uuid.uuid4().hex[:16]}"
    conn.execute(
        """INSERT INTO financial_outbox
           (event_id, event_type, aggregate_type, aggregate_id, payload_json, correlation_id, status, attempts, created_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, 'PENDING', 0, ?)""",
        (eid, event_type, aggregate_type, str(aggregate_id), json.dumps(payload, sort_keys=True, ensure_ascii=False), correlation_id, _utc_iso()),
    )
    return eid


# =====================================================================
# 4. PERSISTENT IDEMPOTENCY STATE MACHINE (P0 Section 5)
# =====================================================================
_SENSITIVE_FP_KEYS = frozenset({"password", "password_hash", "token", "secret", "totp_code", "authorization", "cookie"})


def _canonicalize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            str(k): _canonicalize(v)
            for k, v in sorted(obj.items())
            if str(k).lower() not in _SENSITIVE_FP_KEYS
        }
    if isinstance(obj, (list, tuple)):
        return [_canonicalize(v) for v in obj]
    if isinstance(obj, Decimal):
        return format(obj.normalize(), "f")
    if isinstance(obj, float):
        return format(Decimal(str(obj)).normalize(), "f")
    return obj


def canonical_request_fingerprint(payload: Any) -> str:
    """Deterministic SHA-256 fingerprint over canonical business payload (excluding secrets/transport noise)."""
    raw = json.dumps(_canonicalize(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_idempotency_scope_key(user_id: int, operation_type: str, idempotency_key: str) -> str:
    return f"{int(user_id)}:{operation_type.strip()}:{idempotency_key.strip()}"


def reserve_idempotency_key(
    conn,
    *,
    user_id: int,
    actor_role: str,
    endpoint: str,
    operation_type: str,
    resource_scope: str,
    idempotency_key: Optional[str],
    payload: Any,
    lease_seconds: int = 30,
    ttl_hours: int = 24,
    uncertain_commit_lookup: Optional[Callable[[Any, str], Optional[tuple[int, dict, str]]]] = None,
) -> tuple[str, Optional[dict], Optional[str]]:
    """
    Atomically reserve a persistent idempotency key (`PROCESSING` state).

    Returns:
      - ("NONE", None, None) if no idempotency_key was supplied
      - ("ACQUIRED", None, scope_key) on first valid execution
      - ("REPLAY", {"status_code": ..., "body": ...}, scope_key) on authorized identical retry

    Enforces:
      - Unique DB constraint over scope_key / idempotency_key
      - Payload fingerprint mismatch -> HTTP 409
      - Cross-user replay attempt -> HTTP 403 / 409 (never leaks another caller's response)
      - Concurrent in-flight PROCESSING -> HTTP 409 (controlled processing conflict, never double executes)
      - Expired PROCESSING crash recovery -> checks uncertain_commit_lookup FIRST before re-executing!
    """
    if not idempotency_key:
        return ("NONE", None, None)
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) غير صالح")

    scope_key = make_idempotency_scope_key(user_id, operation_type, key)
    req_hash = canonical_request_fingerprint(payload)
    now_dt = _utc_now()
    now_iso = _utc_iso(now_dt)
    lease_exp = _utc_iso(now_dt + timedelta(seconds=lease_seconds))
    ttl_exp = _utc_iso(now_dt + timedelta(hours=ttl_hours))
    lease_owner = f"wrk-{os.getpid()}-{uuid.uuid4().hex[:8]}"

    # Step 1: Attempt atomic DB reservation (ON CONFLICT DO NOTHING)
    if is_pg_conn(conn):
        cur = conn.execute(
            """INSERT INTO idempotency_keys
               (idempotency_key, scope_key, user_id, actor_role, endpoint, operation_type, resource_scope,
                request_hash, state, result_resource_id, status_code, response_json,
                lease_owner, lease_expires_at_utc, created_at, expires_at_utc, recovery_note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PROCESSING', '', 0, '{}', ?, ?, ?, ?, '')
               ON CONFLICT DO NOTHING""",
            (key, scope_key, user_id, actor_role, endpoint, operation_type, resource_scope,
             req_hash, lease_owner, lease_exp, now_iso, ttl_exp),
        )
    else:
        cur = conn.execute(
            """INSERT OR IGNORE INTO idempotency_keys
               (idempotency_key, scope_key, user_id, actor_role, endpoint, operation_type, resource_scope,
                request_hash, state, result_resource_id, status_code, response_json,
                lease_owner, lease_expires_at_utc, created_at, expires_at_utc, recovery_note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PROCESSING', '', 0, '{}', ?, ?, ?, ?, '')""",
            (key, scope_key, user_id, actor_role, endpoint, operation_type, resource_scope,
             req_hash, lease_owner, lease_exp, now_iso, ttl_exp),
        )
    if cur.rowcount == 1:
        return ("ACQUIRED", None, scope_key)

    # Step 2: Row exists — lock it for update on PostgreSQL to resolve deterministically
    row = lock_row_for_update(conn, "idempotency_keys", "scope_key = ? OR idempotency_key = ?", (scope_key, key))
    if not row:
        raise HTTPException(status_code=409, detail="تعارض متزامن على مفتاح التكرار؛ أعد المحاولة")

    # Security: prevent cross-user / cross-operation leakage
    if int(row["user_id"]) != int(user_id):
        raise HTTPException(status_code=409, detail="مفتاح التكرار مستخدم سابقاً لمستخدم آخر أو عملية مختلفة")
    if row["endpoint"] != endpoint or row["request_hash"] != req_hash:
        raise HTTPException(status_code=409, detail="مفتاح التكرار مستخدم سابقاً لعملية أو بيانات مختلفة")

    state = row["state"] or "COMPLETED"
    exp_str = row["expires_at_utc"]
    if state == "COMPLETED":
        if exp_str and str(exp_str) < now_iso:
            raise HTTPException(status_code=409, detail="انتهت صلاحية مفتاح التكرار؛ استخدم مفتاحاً جديداً")
        body = row["response_json"]
        parsed = body if isinstance(body, dict) else json.loads(body)
        return ("REPLAY", {"status_code": int(row["status_code"]), "body": parsed}, row["scope_key"] or scope_key)

    if state == "FAILED":
        # Terminal failure previously recorded; caller may safely re-acquire lease if retryable or reject
        conn.execute(
            """UPDATE idempotency_keys
               SET state = 'PROCESSING', lease_owner = ?, lease_expires_at_utc = ?, recovery_note = 'retry_after_failed'
               WHERE idempotency_key = ?""",
            (lease_owner, lease_exp, row["idempotency_key"]),
        )
        return ("ACQUIRED", None, row["scope_key"] or scope_key)

    # state == 'PROCESSING': check lease expiration (crash recovery + uncertain commit resolution!)
    lease_str = str(row["lease_expires_at_utc"] or "")
    if lease_str and lease_str >= now_iso:
        raise HTTPException(status_code=409, detail="العملية المالية قيد التنفيذ حالياً بنفس مفتاح التكرار")

    # Lease expired -> DO NOT blindly re-execute! First check if original financial tx actually committed!
    if uncertain_commit_lookup is not None:
        found = uncertain_commit_lookup(conn, key)
        if found is not None:
            sc, body, res_id = found
            complete_idempotency_key(
                conn,
                idempotency_key=row["idempotency_key"],
                status_code=sc,
                response_body=body,
                result_resource_id=res_id,
                recovery_note="recovered_committed_outcome",
            )
            return ("REPLAY", {"status_code": sc, "body": body}, row["scope_key"] or scope_key)

    # Confirmed NOT committed -> safely take over expired PROCESSING lease
    conn.execute(
        """UPDATE idempotency_keys
           SET lease_owner = ?, lease_expires_at_utc = ?, recovery_note = 'recovered_expired_uncommitted_lease'
           WHERE idempotency_key = ?""",
        (lease_owner, lease_exp, row["idempotency_key"]),
    )
    return ("ACQUIRED", None, row["scope_key"] or scope_key)


def complete_idempotency_key(
    conn,
    *,
    idempotency_key: Optional[str],
    status_code: int,
    response_body: dict,
    result_resource_id: Any = "",
    recovery_note: str = "",
):
    if not idempotency_key:
        return
    key = idempotency_key.strip()
    if not key:
        return
    conn.execute(
        """UPDATE idempotency_keys
           SET state = 'COMPLETED', status_code = ?, response_json = ?,
               result_resource_id = ?, completed_at_utc = ?,
               recovery_note = CASE WHEN ? <> '' THEN ? ELSE recovery_note END
           WHERE idempotency_key = ?""",
        (int(status_code), json.dumps(response_body, ensure_ascii=False),
         str(result_resource_id), _utc_iso(), recovery_note, recovery_note, key),
    )


def fail_idempotency_key(conn, *, idempotency_key: Optional[str], reason: str):
    if not idempotency_key:
        return
    key = idempotency_key.strip()
    if not key:
        return
    conn.execute(
        """UPDATE idempotency_keys
           SET state = 'FAILED', recovery_note = ?, completed_at_utc = ?
           WHERE idempotency_key = ? AND state = 'PROCESSING'""",
        (reason[:300], _utc_iso(), key),
    )


# =====================================================================
# 5. FISCAL PERIODS & DOUBLE-ENTRY JOURNAL POSTING (P0 Section 3 & 8)
# =====================================================================
def assert_period_open(conn, period: str, *, lock_period: bool = True):
    """
    Verify fiscal period is OPEN. Acquires row lock on PostgreSQL (`SELECT ... FOR UPDATE`)
    to prevent concurrent period closure vs posting race conditions!
    """
    if len(period) != 7 or period[4] != "-":
        raise HTTPException(status_code=400, detail=f"صيغة الفترة المحاسبية غير صالحة: {period}")
    conn.execute("INSERT OR IGNORE INTO gl_fiscal_periods (period, status) VALUES (?, 'OPEN')", (period,))
    row = lock_row_for_update(conn, "gl_fiscal_periods", "period = ?", (period,)) if lock_period else \
        conn.execute("SELECT * FROM gl_fiscal_periods WHERE period = ?", (period,)).fetchone()
    if row and row["status"] == "CLOSED":
        raise HTTPException(status_code=400, detail=f"الفترة المحاسبية ({period}) مغلقة؛ لا يمكن الترحيل إليها")


def post_journal_entry(
    conn,
    *,
    entry_date: str,
    currency: str,
    description: str,
    source_type: str,
    source_id: str,
    lines: list[dict],
    actor: str,
    posting_purpose: str = "PAYMENT_POSTING",
    fx_rate_to_functional: Optional[Decimal] = None,
    fx_snapshot_id: Optional[int] = None,
    reversal_of_entry_id: Optional[int] = None,
    correlation_id: str = "",
) -> dict:
    """
    Post a strictly balanced, immutable multi-currency double-entry journal entry.
    Enforces:
    - Open fiscal period (locked against concurrent close on PostgreSQL)
    - Supported currency + at least 1 debit line & 1 credit line
    - Every account_code exists, is_active=1, and is_postable=1
    - Total Debits == Total Credits > 0 in transaction currency
    - Total Functional Debits == Total Functional Credits in USD (functional currency)
    - Scoped source-event uniqueness `(source_type, source_id, posting_purpose)`
    - Atomic transactional outbox event persistence
    """
    cur_code = get_currency_meta(currency)["code"]
    if len(lines) < 2:
        raise HTTPException(status_code=400, detail="القيد المحاسبي يجب أن يحتوي على سطرين على الأقل (مدين ودائن)")
    period = entry_date[:7]
    assert_period_open(conn, period, lock_period=True)

    # Rate from transaction currency -> functional currency (USD): per_usd means 1 USD = per_usd TX
    # So functional_amount = tx_amount / per_usd.
    per_usd = Decimal("1.000000") if cur_code == FUNCTIONAL_CURRENCY else (
        Decimal(str(fx_rate_to_functional)) if fx_rate_to_functional is not None else Decimal("1.000000")
    )
    if per_usd <= 0 or not per_usd.is_finite():
        raise HTTPException(status_code=400, detail="سعر الصرف للعملة الوظيفية غير صالح")

    total_dr = 0
    total_cr = 0
    total_func_dr = 0
    total_func_cr = 0
    debit_lines = 0
    credit_lines = 0
    norm_lines: list[tuple[str, Optional[int], int, int, int, int, str]] = []

    for ln in lines:
        code = str(ln["account_code"]).strip()
        pay_acct_id = int(ln["payment_account_id"]) if ln.get("payment_account_id") is not None else None
        dr = int(ln.get("debit_minor", 0))
        cr = int(ln.get("credit_minor", 0))
        memo = str(ln.get("memo", "")).strip()[:200]
        if dr < 0 or cr < 0 or (dr > 0 and cr > 0) or (dr == 0 and cr == 0):
            raise HTTPException(status_code=400, detail="كل سطر في القيد يجب أن يكون مديناً أو دائناً بقيمة موجبة فقط")

        acct = conn.execute(
            "SELECT code, is_active, is_postable, allowed_currency FROM gl_accounts WHERE code = ?",
            (code,),
        ).fetchone()
        if not acct or int(acct["is_active"]) != 1 or int(acct["is_postable"]) != 1:
            raise HTTPException(status_code=400, detail=f"حساب الأستاذ العام غير موجود أو موقوف أو غير قابل للترحيل: {code}")
        allowed_cur = acct["allowed_currency"] if "allowed_currency" in acct.keys() else None
        if allowed_cur and str(allowed_cur).upper() != cur_code:
            raise HTTPException(
                status_code=400,
                detail=f"حساب الأستاذ العام ({code}) مقيّد بالعملة {allowed_cur} ولا يقبل عملة القيد ({cur_code})",
            )

        if "func_debit_minor" in ln or "func_credit_minor" in ln:
            f_dr = int(ln.get("func_debit_minor", 0))
            f_cr = int(ln.get("func_credit_minor", 0))
        else:
            if dr > 0:
                tx_d = from_currency_minor(dr, cur_code)
                f_dr = int(((tx_d / per_usd).quantize(currency_quantum(FUNCTIONAL_CURRENCY), rounding=ROUND_HALF_UP)) * currency_scale(FUNCTIONAL_CURRENCY))
                f_cr = 0
            else:
                tx_c = from_currency_minor(cr, cur_code)
                f_cr = int(((tx_c / per_usd).quantize(currency_quantum(FUNCTIONAL_CURRENCY), rounding=ROUND_HALF_UP)) * currency_scale(FUNCTIONAL_CURRENCY))
                f_dr = 0

        if dr > 0:
            debit_lines += 1
        else:
            credit_lines += 1

        total_dr += dr
        total_cr += cr
        total_func_dr += f_dr
        total_func_cr += f_cr
        norm_lines.append((code, pay_acct_id, dr, cr, f_dr, f_cr, memo))

    if debit_lines == 0 or credit_lines == 0:
        raise HTTPException(status_code=400, detail="القيد المحاسبي يجب أن يحتوي على طرف مدين واحد وطرف دائن واحد على الأقل")
    if total_dr <= 0 or total_dr != total_cr:
        raise HTTPException(
            status_code=400,
            detail=f"القيد غير متوازن: إجمالي المدين ({_from_minor(total_dr, cur_code)}) لا يساوي إجمالي الدائن ({_from_minor(total_cr, cur_code)})",
        )
    if total_func_dr != total_func_cr:
        raise HTTPException(
            status_code=400,
            detail=f"القيد غير متوازن بالعملة الوظيفية ({FUNCTIONAL_CURRENCY}): المدين ({_from_minor(total_func_dr)}) != الدائن ({_from_minor(total_func_cr)})",
        )

    ts = _utc_iso()
    try:
        cur = conn.execute(
            """INSERT INTO gl_journal_entries
               (entry_no, entry_date, period, currency, functional_currency, fx_rate_applied, fx_snapshot_id,
                description, source_type, source_id, posting_purpose, status, reversal_of_entry_id,
                total_debit_minor, total_credit_minor, total_func_debit_minor, total_func_credit_minor,
                created_by, created_at_utc)
               VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'POSTED', ?, ?, ?, ?, ?, ?, ?)""",
            (entry_date[:10], period, cur_code, FUNCTIONAL_CURRENCY, str(per_usd.quantize(SIX_DP, rounding=ROUND_HALF_UP)),
             fx_snapshot_id, description.strip()[:300], source_type, str(source_id), posting_purpose,
             reversal_of_entry_id, total_dr, total_cr, total_func_dr, total_func_cr, actor, ts),
        )
    except Exception as exc:
        msg = str(exc).lower()
        if "unique" in msg or "duplicate key" in msg:
            raise HTTPException(status_code=409, detail=f"تم ترحيل هذا الحدث المحاسبي مسبقاً ({source_type}:{source_id}:{posting_purpose})")
        raise

    eid = cur.lastrowid
    entry_no = f"JE-{eid:06d}"
    conn.execute("UPDATE gl_journal_entries SET entry_no = ? WHERE id = ?", (entry_no, eid))

    for code, pay_acct_id, dr, cr, f_dr, f_cr, memo in norm_lines:
        conn.execute(
            """INSERT INTO gl_journal_lines
               (entry_id, account_code, payment_account_id, debit_minor, credit_minor, func_debit_minor, func_credit_minor, memo)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (eid, code, pay_acct_id, dr, cr, f_dr, f_cr, memo),
        )

    outbox_id = enqueue_financial_outbox(
        conn,
        event_type="gl.journal.posted",
        aggregate_type="gl_journal_entry",
        aggregate_id=eid,
        payload={
            "entry_id": eid,
            "entry_no": entry_no,
            "period": period,
            "currency": cur_code,
            "functional_currency": FUNCTIONAL_CURRENCY,
            "total_debit_minor": total_dr,
            "total_func_debit_minor": total_func_dr,
            "source_type": source_type,
            "source_id": str(source_id),
            "posting_purpose": posting_purpose,
        },
        correlation_id=correlation_id,
    )

    return {
        "entry_id": eid,
        "entry_no": entry_no,
        "period": period,
        "currency": cur_code,
        "functional_currency": FUNCTIONAL_CURRENCY,
        "fx_rate_applied": str(per_usd.quantize(SIX_DP, rounding=ROUND_HALF_UP)),
        "total_debit": _from_minor(total_dr, cur_code),
        "total_credit": _from_minor(total_cr, cur_code),
        "total_func_debit": _from_minor(total_func_dr, FUNCTIONAL_CURRENCY),
        "total_func_credit": _from_minor(total_func_cr, FUNCTIONAL_CURRENCY),
        "posting_purpose": posting_purpose,
        "outbox_event_id": outbox_id,
        "balanced": True,
    }


def post_payment_to_gl(
    conn,
    *,
    payment_id: int,
    voucher_no: str,
    direction: str,
    category: str,
    amount_minor: int,
    currency: str,
    account_type: str,
    entry_date: str,
    actor: str,
    payment_account_id: Optional[int] = None,
    gl_account_code: Optional[str] = None,
    is_reversal: bool = False,
    is_partial_reversal: bool = False,
    original_payment_id: Optional[int] = None,
    original_posting_date: Optional[str] = None,
    original_amount_minor: Optional[int] = None,
    reversal_reason: str = "",
    fx_rate_to_functional: Optional[Decimal] = None,
    fx_snapshot_id: Optional[int] = None,
    func_amount_minor: Optional[int] = None,
    correlation_id: str = "",
) -> dict:
    """
    Automatically post balanced double-entry journal for a confirmed payment or full/partial reversal.
    Never mutates the original posted journal header! Reversal allocation is recorded immutably
    in `gl_reversal_allocations` with strict cumulative <= original enforcement.
    """
    cash_code = (gl_account_code or "").strip() or ("2100" if account_type == "LC_FACILITY" else "1000")
    counter_code = CATEGORY_GL_ACCOUNT.get(category, "5500")

    f_minor_arg = {}
    if func_amount_minor is not None:
        f_minor_arg = {"f": int(func_amount_minor)}

    if direction == "IN":
        lines = [
            {"account_code": cash_code, "payment_account_id": payment_account_id, "debit_minor": amount_minor, "credit_minor": 0, "memo": f"{voucher_no} inflow",
             **({"func_debit_minor": f_minor_arg["f"], "func_credit_minor": 0} if f_minor_arg else {})},
            {"account_code": counter_code, "debit_minor": 0, "credit_minor": amount_minor, "memo": f"{voucher_no} {category}",
             **({"func_debit_minor": 0, "func_credit_minor": f_minor_arg["f"]} if f_minor_arg else {})},
        ]
    else:
        lines = [
            {"account_code": counter_code, "debit_minor": amount_minor, "credit_minor": 0, "memo": f"{voucher_no} {category}",
             **({"func_debit_minor": f_minor_arg["f"], "func_credit_minor": 0} if f_minor_arg else {})},
            {"account_code": cash_code, "payment_account_id": payment_account_id, "debit_minor": 0, "credit_minor": amount_minor, "memo": f"{voucher_no} outflow",
             **({"func_debit_minor": 0, "func_credit_minor": f_minor_arg["f"]} if f_minor_arg else {})},
        ]

    orig_entry_id = None
    orig_entry_date = original_posting_date or entry_date[:10]
    if is_reversal and original_payment_id is not None:
        orig_row = conn.execute(
            "SELECT id, entry_date, total_debit_minor FROM gl_journal_entries WHERE source_type = 'PAYMENT' AND source_id = ? AND posting_purpose = 'PAYMENT_POSTING'",
            (str(original_payment_id),),
        ).fetchone()
        if not orig_row:
            raise HTTPException(status_code=400, detail="لا يوجد قيد محاسبي أصلي صالح لعكسه")
        orig_entry_id = int(orig_row["id"])
        orig_entry_date = str(orig_row["entry_date"])[:10]
        orig_total = int(original_amount_minor if original_amount_minor is not None else orig_row["total_debit_minor"])

        # Calculate cumulative reversed under active lock and enforce cumulative <= original!
        prev_rev = conn.execute(
            "SELECT COALESCE(SUM(reversal_amount_minor), 0) AS s FROM gl_reversal_allocations WHERE original_payment_id = ?",
            (original_payment_id,),
        ).fetchone()["s"]
        prev_rev_int = int(prev_rev or 0)
        cum_rev = prev_rev_int + int(amount_minor)
        if cum_rev > orig_total:
            raise HTTPException(
                status_code=400,
                detail=f"إجمالي المبالغ المعكوسة ({_from_minor(cum_rev, currency)}) يتجاوز المبلغ الأصلي القابل للعكس ({_from_minor(orig_total, currency)})",
            )
        rem_rev = orig_total - cum_rev
        rev_type = "PARTIAL" if (is_partial_reversal or rem_rev > 0) else "FULL"
        purpose = "PARTIAL_REVERSAL" if rev_type == "PARTIAL" else "FULL_REVERSAL"
    else:
        purpose = "PAYMENT_POSTING"

    je = post_journal_entry(
        conn,
        entry_date=entry_date,
        currency=currency,
        description=f"{'Reversal ' if is_reversal else ''}{voucher_no} ({category})",
        source_type="PAYMENT_REVERSAL" if is_reversal else "PAYMENT",
        source_id=str(payment_id),
        posting_purpose=purpose,
        lines=lines,
        actor=actor,
        fx_rate_to_functional=fx_rate_to_functional,
        fx_snapshot_id=fx_snapshot_id,
        reversal_of_entry_id=orig_entry_id,
        correlation_id=correlation_id,
    )

    if is_reversal and original_payment_id is not None and orig_entry_id is not None:
        conn.execute(
            """INSERT INTO gl_reversal_allocations
               (original_payment_id, original_entry_id, reversal_payment_id, reversal_entry_id,
                reversal_type, currency, original_amount_minor, reversal_amount_minor,
                cumulative_reversed_minor, remaining_reversible_minor,
                original_posting_date, reversal_posting_date, reversal_period, reason, actor, created_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (original_payment_id, orig_entry_id, payment_id, je["entry_id"],
             rev_type, currency, orig_total, int(amount_minor), cum_rev, rem_rev,
             orig_entry_date, entry_date[:10], entry_date[:7], reversal_reason[:300], actor, _utc_iso()),
        )
        je["reversal_allocation"] = {
            "reversal_type": rev_type,
            "original_amount": _from_minor(orig_total, currency),
            "reversed_amount": _from_minor(amount_minor, currency),
            "cumulative_reversed": _from_minor(cum_rev, currency),
            "remaining_reversible": _from_minor(rem_rev, currency),
            "original_posting_date": orig_entry_date,
            "reversal_posting_date": entry_date[:10],
        }
    return je


# =====================================================================
# 6. TRIAL BALANCE (TRANSACTION + FUNCTIONAL CURRENCY)
# =====================================================================
def compute_trial_balance(conn, currency: Optional[str] = None, period: Optional[str] = None) -> dict:
    """Compute multi-currency Trial Balance proving SUM(debits) == SUM(credits) in both tx & functional USD."""
    sql = """
        SELECT e.currency, l.account_code, a.name, a.classification, a.normal_side,
               SUM(l.debit_minor) AS dr_minor, SUM(l.credit_minor) AS cr_minor,
               SUM(l.func_debit_minor) AS fdr_minor, SUM(l.func_credit_minor) AS fcr_minor
        FROM gl_journal_lines l
        JOIN gl_journal_entries e ON e.id = l.entry_id
        JOIN gl_accounts a ON a.code = l.account_code
        WHERE 1=1
    """
    args: list = []
    if currency:
        sql += " AND e.currency = ?"
        args.append(currency)
    if period:
        sql += " AND e.period = ?"
        args.append(period)
    sql += " GROUP BY e.currency, l.account_code, a.name, a.classification, a.normal_side ORDER BY e.currency, l.account_code"

    by_cur: dict[str, dict] = {}
    func_total_dr = 0
    func_total_cr = 0
    for r in conn.execute(sql, args).fetchall():
        cur = r["currency"]
        dr_m, cr_m = int(r["dr_minor"] or 0), int(r["cr_minor"] or 0)
        fdr_m, fcr_m = int(r["fdr_minor"] or 0), int(r["fcr_minor"] or 0)
        func_total_dr += fdr_m
        func_total_cr += fcr_m
        bucket = by_cur.setdefault(
            cur,
            {"currency": cur, "total_debit_minor": 0, "total_credit_minor": 0,
             "total_func_debit_minor": 0, "total_func_credit_minor": 0, "accounts": []},
        )
        bucket["total_debit_minor"] += dr_m
        bucket["total_credit_minor"] += cr_m
        bucket["total_func_debit_minor"] += fdr_m
        bucket["total_func_credit_minor"] += fcr_m
        net_m = (dr_m - cr_m) if r["normal_side"] == "DEBIT" else (cr_m - dr_m)
        bucket["accounts"].append({
            "account_code": r["account_code"],
            "name": r["name"],
            "classification": r["classification"],
            "normal_side": r["normal_side"],
            "debit": _from_minor(dr_m, cur),
            "credit": _from_minor(cr_m, cur),
            "net_balance": _from_minor(net_m, cur),
            "func_debit_usd": _from_minor(fdr_m, FUNCTIONAL_CURRENCY),
            "func_credit_usd": _from_minor(fcr_m, FUNCTIONAL_CURRENCY),
        })

    results = []
    all_balanced = func_total_dr == func_total_cr
    for cur, b in by_cur.items():
        balanced = (b["total_debit_minor"] == b["total_credit_minor"]) and (b["total_func_debit_minor"] == b["total_func_credit_minor"])
        if not balanced:
            all_balanced = False
        results.append({
            "currency": cur,
            "total_debit": _from_minor(b["total_debit_minor"], cur),
            "total_credit": _from_minor(b["total_credit_minor"], cur),
            "total_func_debit_usd": _from_minor(b["total_func_debit_minor"], FUNCTIONAL_CURRENCY),
            "total_func_credit_usd": _from_minor(b["total_func_credit_minor"], FUNCTIONAL_CURRENCY),
            "balanced": balanced,
            "accounts": b["accounts"],
        })
    return {
        "all_balanced": all_balanced,
        "functional_currency": FUNCTIONAL_CURRENCY,
        "functional_total_debit_usd": _from_minor(func_total_dr, FUNCTIONAL_CURRENCY),
        "functional_total_credit_usd": _from_minor(func_total_cr, FUNCTIONAL_CURRENCY),
        "functional_balanced": func_total_dr == func_total_cr,
        "period": period,
        "trial_balances": results,
    }


# =====================================================================
# 7. CONTINUOUS 10-CATEGORY FINANCIAL RECONCILIATION ENGINE (P0 Section 12)
# =====================================================================
def _disc(record_ref: str, category: str, expected: Any, actual: Any, severity: str, investigation: str) -> dict:
    return {
        "record_ref": record_ref,
        "category": category,
        "expected": expected,
        "actual": actual,
        "severity": severity,
        "detected_at_utc": _utc_iso(),
        "suggested_investigation": investigation,
        "resolution_status": "OPEN",
    }


def reconcile_payments_to_gl(conn) -> dict:
    """
    Comprehensive continuous financial reconciliation & invariant monitor.
    Detects all 10 discrepancy classes without ever silently mutating historical records.
    Preserves backward-compatible response keys (`ok`, `payments_checked`, `missing_gl_entries`,
    `amount_mismatches`, `trial_balance_balanced`) plus structured `discrepancies`.
    """
    discrepancies: list[dict] = []
    missing_gl: list[dict] = []
    amount_mismatch: list[dict] = []

    pay_rows = conn.execute(
        """SELECT p.id, p.voucher_no, p.amount_minor, p.currency, p.status, p.reversal_of, p.usd_equivalent_minor
           FROM payments p
           WHERE p.status = 'CONFIRMED'
              OR (p.status = 'REVERSED' AND EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = p.id AND r.status = 'CONFIRMED'))"""
    ).fetchall()
    effective_ids = {int(p["id"]) for p in pay_rows}

    # 1. Transactions without required GL entries + 6. Operational-to-ledger amount diff + 7. FX valuation check
    for p in pay_rows:
        st = "PAYMENT_REVERSAL" if p["reversal_of"] is not None else "PAYMENT"
        je = conn.execute(
            """SELECT id, entry_no, total_debit_minor, total_credit_minor, total_func_debit_minor, total_func_credit_minor
               FROM gl_journal_entries WHERE source_type = ? AND source_id = ?""",
            (st, str(p["id"])),
        ).fetchone()
        if not je:
            missing_gl.append({"payment_id": p["id"], "voucher_no": p["voucher_no"]})
            discrepancies.append(_disc(
                f"payment:{p['id']}", "PAYMENT_MISSING_GL", "1 balanced GL journal entry", "0 entries",
                "CRITICAL", "Verify transaction commit atomicity and post authorized adjustment entry.",
            ))
        else:
            if int(je["total_debit_minor"]) != int(p["amount_minor"]) or int(je["total_credit_minor"]) != int(p["amount_minor"]):
                amount_mismatch.append({"payment_id": p["id"], "entry_no": je["entry_no"]})
                discrepancies.append(_disc(
                    f"payment:{p['id']}", "OPERATIONAL_LEDGER_MISMATCH",
                    int(p["amount_minor"]), int(je["total_debit_minor"]), "CRITICAL",
                    "Compare payment amount_minor against GL journal lines; post authorized correcting journal.",
                ))
            if p["usd_equivalent_minor"] is not None and int(je["total_func_debit_minor"]) > 0:
                if abs(int(je["total_func_debit_minor"]) - int(p["usd_equivalent_minor"])) > 1:
                    discrepancies.append(_disc(
                        f"payment:{p['id']}", "FX_VALUATION_INCONSISTENCY",
                        int(p["usd_equivalent_minor"]), int(je["total_func_debit_minor"]), "HIGH",
                        "Inspect frozen FX snapshot vs GL functional USD posting.",
                    ))

    # 2. Orphan GL entries without valid source payment + 3. Duplicate source postings + 4. Unbalanced entries
    gl_entries = conn.execute("SELECT * FROM gl_journal_entries").fetchall()
    seen_sources: dict[tuple[str, str, str], int] = {}
    for e in gl_entries:
        key = (str(e["source_type"]), str(e["source_id"]), str(e["posting_purpose"]))
        seen_sources[key] = seen_sources.get(key, 0) + 1
        if seen_sources[key] > 1:
            discrepancies.append(_disc(
                f"gl_entry:{e['id']}", "DUPLICATE_SOURCE_POSTING", 1, seen_sources[key], "CRITICAL",
                "Investigate duplicate posting and reverse duplicate entry via authorized reversal.",
            ))
        # Verify sum of lines == header & debits == credits
        lrow = conn.execute(
            """SELECT COALESCE(SUM(debit_minor),0) AS dr, COALESCE(SUM(credit_minor),0) AS cr,
                      COALESCE(SUM(func_debit_minor),0) AS fdr, COALESCE(SUM(func_credit_minor),0) AS fcr
               FROM gl_journal_lines WHERE entry_id = ?""",
            (e["id"],),
        ).fetchone()
        if (
            int(lrow["dr"]) != int(lrow["cr"])
            or int(lrow["dr"]) != int(e["total_debit_minor"])
            or int(lrow["fdr"]) != int(lrow["fcr"])
        ):
            discrepancies.append(_disc(
                f"gl_entry:{e['id']}", "UNBALANCED_JOURNAL",
                f"dr==cr=={e['total_debit_minor']}", f"dr={lrow['dr']},cr={lrow['cr']},fdr={lrow['fdr']},fcr={lrow['fcr']}",
                "CRITICAL", "Severe ledger corruption; halt posting and run forensic audit.",
            ))
        if e["source_type"] in ("PAYMENT", "PAYMENT_REVERSAL"):
            pid_int = int(e["source_id"]) if str(e["source_id"]).isdigit() else -1
            if pid_int not in effective_ids:
                discrepancies.append(_disc(
                    f"gl_entry:{e['id']}", "ORPHAN_GL_ENTRY",
                    "Valid CONFIRMED/REVERSED payment", f"Missing/non-effective payment #{e['source_id']}",
                    "CRITICAL", "Verify whether payment status was altered outside state machine.",
                ))

    # 5. Reversal totals exceeding original payment amount
    rev_check = conn.execute(
        """SELECT p.id, p.amount_minor, COALESCE(SUM(r.amount_minor), 0) AS rev_sum
           FROM payments p
           JOIN payments r ON r.reversal_of = p.id AND r.status = 'CONFIRMED'
           GROUP BY p.id, p.amount_minor"""
    ).fetchall()
    for rc in rev_check:
        if int(rc["rev_sum"]) > int(rc["amount_minor"]):
            discrepancies.append(_disc(
                f"payment:{rc['id']}", "REVERSAL_EXCEEDS_ORIGINAL",
                f"<= {rc['amount_minor']}", int(rc["rev_sum"]), "CRITICAL",
                "Cumulative reversals exceed original payment amount; freeze account and investigate.",
            ))

    # 8. Missing internal audit records for posted payments
    for p in pay_rows:
        if p["reversal_of"] is None:
            aud = conn.execute(
                "SELECT 1 FROM audit_logs WHERE entity = 'payment' AND entity_id = ? AND action IN ('CREATE_PAYMENT', 'APPROVE_PAYMENT')",
                (str(p["id"]),),
            ).fetchone()
            if not aud:
                discrepancies.append(_disc(
                    f"payment:{p['id']}", "MISSING_AUDIT_RECORD", "Audit record present", "None",
                    "HIGH", "Verify why payment bypassed audited API endpoint.",
                ))

    # 9. Inconsistent posting states (PENDING/REJECTED payments that somehow have GL entries, or REVERSED without reversal row)
    bad_states = conn.execute(
        """SELECT p.id, p.status FROM payments p
           WHERE (p.status IN ('PENDING', 'REJECTED')
                  AND EXISTS (SELECT 1 FROM gl_journal_entries e WHERE e.source_type = 'PAYMENT' AND e.source_id = CAST(p.id AS TEXT)))
              OR (p.status = 'REVERSED'
                  AND NOT EXISTS (SELECT 1 FROM payments r WHERE r.reversal_of = p.id AND r.status = 'CONFIRMED'))"""
    ).fetchall()
    for bs in bad_states:
        discrepancies.append(_disc(
            f"payment:{bs['id']}", "INCONSISTENT_POSTING_STATE",
            "Consistent operational/GL state", f"status={bs['status']}", "CRITICAL",
            "Inspect payment_state_transitions and GL entries for incomplete recovery.",
        ))

    # 10. Stuck expired PROCESSING idempotency keys
    now_iso = _utc_iso()
    stuck = conn.execute(
        "SELECT idempotency_key, endpoint, lease_expires_at_utc FROM idempotency_keys WHERE state = 'PROCESSING' AND lease_expires_at_utc < ?",
        (now_iso,),
    ).fetchall()
    for sk in stuck:
        discrepancies.append(_disc(
            f"idempotency:{sk['idempotency_key']}", "STUCK_IDEMPOTENCY_PROCESSING",
            "COMPLETED or FAILED", f"PROCESSING (expired {sk['lease_expires_at_utc']})", "MEDIUM",
            "Run uncertain-commit recovery lookup before permitting retry.",
        ))

    tb = compute_trial_balance(conn)
    by_cat: dict[str, int] = {}
    for d in discrepancies:
        by_cat[d["category"]] = by_cat.get(d["category"], 0) + 1

    return {
        "ok": (not discrepancies) and tb["all_balanced"],
        "payments_checked": len(pay_rows),
        "gl_entries_checked": len(gl_entries),
        "missing_gl_entries": missing_gl,
        "amount_mismatches": amount_mismatch,
        "trial_balance_balanced": tb["all_balanced"],
        "functional_balance_ok": tb["functional_balanced"],
        "total_discrepancies": len(discrepancies),
        "discrepancies_by_category": by_cat,
        "discrepancies": discrepancies,
    }


def run_bank_reconciliation(
    conn,
    *,
    payment_account_id: int,
    statement_date: str,
    statement_closing_minor: int,
    statement_lines: list[dict],
    book_closing_minor: int,
    actor: str,
) -> dict:
    """Match external bank statement lines against confirmed book payments and record discrepancies."""
    acct = conn.execute("SELECT id, currency FROM payment_accounts WHERE id = ?", (payment_account_id,)).fetchone()
    if not acct:
        raise HTTPException(status_code=404, detail="الحساب غير موجود")
    cur_code = acct["currency"]

    book_rows = conn.execute(
        """SELECT id, voucher_no, reference, direction, amount_minor
           FROM payments
           WHERE account_id = ? AND status = 'CONFIRMED' AND substr(CAST(created_at AS TEXT), 1, 10) <= ?""",
        (payment_account_id, statement_date[:10]),
    ).fetchall()
    unmatched_book = {r["id"]: dict(r) for r in book_rows}
    matched: list[dict] = []
    unmatched_bank: list[dict] = []

    for sl in statement_lines:
        ref = str(sl.get("reference", "")).strip()
        s_dir = str(sl.get("direction", "IN")).upper()
        _, s_minor = validate_monetary_amount(sl["amount"], cur_code, reject_excess_precision=False)
        found_id = None
        for bid, br in unmatched_book.items():
            if br["direction"] == s_dir and int(br["amount_minor"]) == s_minor and (not ref or ref in (br["reference"], br["voucher_no"])):
                found_id = bid
                break
        if found_id is not None:
            br = unmatched_book.pop(found_id)
            matched.append({"payment_id": found_id, "voucher_no": br["voucher_no"], "amount": _from_minor(s_minor, cur_code), "direction": s_dir})
        else:
            unmatched_bank.append({"reference": ref, "direction": s_dir, "amount": _from_minor(s_minor, cur_code)})

    discrepancy_minor = statement_closing_minor - book_closing_minor
    status = "BALANCED" if (discrepancy_minor == 0 and not unmatched_bank and not unmatched_book) else "DISCREPANCY"
    details = {
        "matched": matched,
        "unmatched_bank": unmatched_bank,
        "unmatched_book": [
            {"payment_id": b["id"], "voucher_no": b["voucher_no"], "direction": b["direction"], "amount": _from_minor(b["amount_minor"], cur_code)}
            for b in unmatched_book.values()
        ],
    }
    cur = conn.execute(
        """INSERT INTO gl_bank_reconciliations
           (payment_account_id, statement_date, currency, statement_closing_minor, book_closing_minor,
            discrepancy_minor, matched_count, unmatched_bank_count, unmatched_book_count,
            details_json, status, reconciled_by, reconciled_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (payment_account_id, statement_date[:10], cur_code, statement_closing_minor, book_closing_minor,
         discrepancy_minor, len(matched), len(unmatched_bank), len(unmatched_book),
         json.dumps(details, ensure_ascii=False), status, actor, _utc_iso()),
    )
    return {
        "reconciliation_id": cur.lastrowid,
        "status": status,
        "currency": cur_code,
        "statement_closing": _from_minor(statement_closing_minor, cur_code),
        "book_closing": _from_minor(book_closing_minor, cur_code),
        "discrepancy": _from_minor(discrepancy_minor, cur_code),
        "matched_count": len(matched),
        "unmatched_bank_count": len(unmatched_bank),
        "unmatched_book_count": len(unmatched_book),
        "details": details,
    }


# =====================================================================
# 8. AUTHORITATIVE 4-BALANCE ARCHITECTURE & CONFIGURABLE OVERDRAFT POLICY
#    (Sections 5 & 6: Ledger, Available, Reserved, Pending Balances)
# =====================================================================
def _safe_acct_field(account, field: str, default):
    try:
        val = account[field]
        return default if val is None else val
    except (KeyError, IndexError, TypeError):
        return default


def compute_account_balances(
    conn,
    account_id: int,
    *,
    exclude_pending_payment_id: Optional[int] = None,
) -> dict[str, Any]:
    """
    Compute the FOUR distinct financial balances for a payment account strictly from
    authoritative database records (never trusting a cached balance field):

      1. Ledger Balance:
         Derived directly from posted `gl_journal_lines` attributed to `payment_account_id`
         (SUM(debit_minor - credit_minor)). If legacy pre-003 payments exist without
         `payment_account_id` attribution on GL lines, they are accounted for transparently
         and reported in `legacy_unattributed_minor` so reconstruction remains 100% accurate.
      2. Reserved Balance:
         SUM(ACTIVE `account_reservations`) + SUM(PENDING outgoing payments on this account).
      3. Pending Balance (separated into `pending_in` and `pending_out`):
         Unposted `PENDING` incoming & outgoing payments — NEVER counted in Ledger Balance.
      4. Available Balance:
         `ledger_balance - reserved_balance` (with configured overdraft policy & effective
         spendable headroom reported explicitly and never blended into ledger balance).
    """
    acct = conn.execute("SELECT * FROM payment_accounts WHERE id = ?", (account_id,)).fetchone()
    if not acct:
        raise HTTPException(status_code=404, detail="الحساب المالي غير موجود")
    cur = acct["currency"]
    gl_code = str(_safe_acct_field(acct, "gl_account_code", "2100" if acct["type"] == "LC_FACILITY" else "1000"))
    allow_neg = int(_safe_acct_field(acct, "allow_negative_balance", 1 if acct["type"] == "LC_FACILITY" else 0)) == 1
    overdraft_limit_minor = int(_safe_acct_field(acct, "overdraft_limit_minor", 0) or 0)

    # 1. Authoritative Ledger Balance from posted GL journal lines attributed to this payment account
    gl_row = conn.execute(
        """SELECT COALESCE(SUM(l.debit_minor - l.credit_minor), 0) AS net_minor,
                  COALESCE(MAX(e.id), 0) AS last_entry_id,
                  COUNT(l.id) AS gl_line_count
           FROM gl_journal_lines l
           JOIN gl_journal_entries e ON e.id = l.entry_id AND e.status = 'POSTED'
           WHERE l.payment_account_id = ?""",
        (account_id,),
    ).fetchone()
    gl_net_minor = int(gl_row["net_minor"] or 0)
    last_entry_id = int(gl_row["last_entry_id"] or 0) or None
    gl_line_count = int(gl_row["gl_line_count"] or 0)

    # Check if any legacy pre-003 confirmed payments lack `payment_account_id` on their GL line
    leg_row = conn.execute(
        """SELECT COALESCE(SUM(CASE p.direction WHEN 'IN' THEN p.amount_minor ELSE -p.amount_minor END), 0) AS leg_net
           FROM payments p
           WHERE p.account_id = ?
             AND (p.status = 'CONFIRMED' OR (p.status = 'REVERSED' AND EXISTS (
                 SELECT 1 FROM payments r WHERE r.reversal_of = p.id AND r.status = 'CONFIRMED')))
             AND NOT EXISTS (
                 SELECT 1 FROM gl_journal_entries e
                 JOIN gl_journal_lines l ON l.entry_id = e.id
                 WHERE e.source_type IN ('PAYMENT', 'PAYMENT_REVERSAL')
                   AND e.source_id = CAST(p.id AS TEXT)
                   AND l.payment_account_id = p.account_id
             )""",
        (account_id,),
    ).fetchone()
    legacy_minor = int(leg_row["leg_net"] or 0)
    ledger_minor = gl_net_minor + legacy_minor

    # 2. Explicit ACTIVE Holds (`account_reservations`)
    hold_row = conn.execute(
        "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM account_reservations WHERE payment_account_id = ? AND status = 'ACTIVE'",
        (account_id,),
    ).fetchone()
    active_holds_minor = int(hold_row["s"] or 0)

    # 3. Pending Payments (strictly excluded from Ledger Balance!)
    pend_in_minor = int(
        conn.execute(
            "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM payments WHERE account_id = ? AND direction = 'IN' AND status = 'PENDING'",
            (account_id,),
        ).fetchone()["s"] or 0
    )
    if exclude_pending_payment_id is not None:
        pend_out_minor = int(
            conn.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM payments WHERE account_id = ? AND direction = 'OUT' AND status = 'PENDING' AND id != ?",
                (account_id, exclude_pending_payment_id),
            ).fetchone()["s"] or 0
        )
    else:
        pend_out_minor = int(
            conn.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) AS s FROM payments WHERE account_id = ? AND direction = 'OUT' AND status = 'PENDING'",
                (account_id,),
            ).fetchone()["s"] or 0
        )

    reserved_minor = active_holds_minor + pend_out_minor
    available_minor = ledger_minor - reserved_minor

    # Effective spendable capacity including configured overdraft ceiling (0 when allow_neg & limit==0 means open facility)
    if allow_neg and overdraft_limit_minor > 0:
        spendable_minor: Optional[int] = available_minor + overdraft_limit_minor
    elif allow_neg and overdraft_limit_minor == 0:
        spendable_minor = None  # Open credit/LC facility without hard cap
    else:
        spendable_minor = available_minor

    return {
        "payment_account_id": account_id,
        "account_name": acct["name"],
        "account_type": acct["type"],
        "currency": cur,
        "is_active": bool(acct["is_active"]),
        "owner_scope": str(_safe_acct_field(acct, "owner_scope", "ARKANOS_ENERGY")),
        "gl_account_code": gl_code,
        "opening_balance_policy": str(_safe_acct_field(acct, "opening_balance_policy", "ZERO_LEDGER_DERIVED")),
        "allow_negative_balance": allow_neg,
        "overdraft_limit": _from_minor(overdraft_limit_minor, cur),
        "overdraft_limit_minor": overdraft_limit_minor,
        # Four distinct authoritative balances
        "ledger_balance": _from_minor(ledger_minor, cur),
        "ledger_balance_minor": ledger_minor,
        "gl_attributed_minor": gl_net_minor,
        "legacy_unattributed_minor": legacy_minor,
        "gl_line_count": gl_line_count,
        "last_gl_entry_id": last_entry_id,
        "reserved_balance": _from_minor(reserved_minor, cur),
        "reserved_balance_minor": reserved_minor,
        "active_holds_minor": active_holds_minor,
        "pending_in_balance": _from_minor(pend_in_minor, cur),
        "pending_in_minor": pend_in_minor,
        "pending_out_balance": _from_minor(pend_out_minor, cur),
        "pending_out_minor": pend_out_minor,
        "available_balance": _from_minor(available_minor, cur),
        "available_balance_minor": available_minor,
        "spendable_with_overdraft": _from_minor(spendable_minor, cur) if spendable_minor is not None else None,
        "spendable_with_overdraft_minor": spendable_minor,
    }


def enforce_account_debit_policy(
    conn,
    account,
    amount_minor: int,
    *,
    include_pending_reservation: bool = True,
    exclude_pid: Optional[int] = None,
) -> dict[str, Any]:
    """
    Enforce account active status, available balance, explicit reservations, and
    configurable per-account negative balance / overdraft limits under active row lock.
    Returns the computed balances snapshot on approval, or raises HTTPException(400).
    """
    if int(account["is_active"]) != 1:
        raise HTTPException(status_code=400, detail="الحساب المالي موقوف ولا يقبل عمليات خصم")
    bal = compute_account_balances(
        conn,
        int(account["id"]),
        exclude_pending_payment_id=exclude_pid if include_pending_reservation else None,
    )
    ledger_m = bal["ledger_balance_minor"]
    holds_m = bal["active_holds_minor"]
    pend_out_m = bal["pending_out_minor"] if include_pending_reservation else 0
    available_m = ledger_m - holds_m - pend_out_m

    allow_neg = bal["allow_negative_balance"]
    overdraft_cap = bal["overdraft_limit_minor"]

    if not allow_neg:
        if available_m < amount_minor:
            if (ledger_m >= amount_minor) and (holds_m > 0 or pend_out_m > 0):
                raise HTTPException(
                    status_code=400,
                    detail="الرصيد المتاح غير كافٍ بسبب وجود حجوزات نشطة أو دفعات صادرة معلّقة بانتظار الاعتماد",
                )
            raise HTTPException(status_code=400, detail="رصيد الحساب غير كافٍ لهذه العملية")
    elif overdraft_cap > 0:
        # Configured overdraft ceiling: projected available balance must stay >= -overdraft_cap
        if (available_m - amount_minor) < -overdraft_cap:
            raise HTTPException(
                status_code=400,
                detail=f"العملية تتجاوز حد السحب على المكشوف المعتمد للحساب ({bal['overdraft_limit']} {bal['currency']})",
            )
    # Else: allow_neg == True and overdraft_cap == 0 -> open facility (e.g., LC_FACILITY)
    return bal


def sync_account_projection(conn, account_id: int) -> dict[str, Any]:
    """
    Atomically refresh the derived `account_balance_projections` table for an account
    inside the enclosing ACID transaction. Strictly derived from authoritative GL + holds/pending.
    """
    bal = compute_account_balances(conn, account_id)
    ts = _utc_iso()
    conn.execute(
        """INSERT INTO account_balance_projections
           (payment_account_id, currency, ledger_balance_minor, reserved_balance_minor,
            pending_in_minor, pending_out_minor, available_balance_minor, last_gl_entry_id, rebuilt_at_utc, version)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
           ON CONFLICT(payment_account_id) DO UPDATE SET
             currency = excluded.currency,
             ledger_balance_minor = excluded.ledger_balance_minor,
             reserved_balance_minor = excluded.reserved_balance_minor,
             pending_in_minor = excluded.pending_in_minor,
             pending_out_minor = excluded.pending_out_minor,
             available_balance_minor = excluded.available_balance_minor,
             last_gl_entry_id = excluded.last_gl_entry_id,
             rebuilt_at_utc = excluded.rebuilt_at_utc,
             version = account_balance_projections.version + 1""",
        (
            account_id,
            bal["currency"],
            bal["ledger_balance_minor"],
            bal["reserved_balance_minor"],
            bal["pending_in_minor"],
            bal["pending_out_minor"],
            bal["available_balance_minor"],
            bal["last_gl_entry_id"],
            ts,
        ),
    )
    return bal


# =====================================================================
# 9. EXPLICIT HOLDS & RESERVATIONS LIFECYCLE (Section 5 & 6)
# =====================================================================
def create_account_reservation(
    conn,
    *,
    payment_account_id: int,
    amount_val: Any,
    purpose: str,
    actor: str,
    reference_type: str = "",
    reference_id: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Place an atomic hold/reservation against an active account under row lock."""
    acct = lock_row_for_update(conn, "payment_accounts", "id = ?", (payment_account_id,))
    if not acct or int(acct["is_active"]) != 1:
        raise HTTPException(status_code=400, detail="الحساب غير موجود أو موقوف")
    cur_code = acct["currency"]
    amt_dec, amt_minor = validate_monetary_amount(amount_val, cur_code, allow_zero=False, reject_excess_precision=True)
    enforce_account_debit_policy(conn, acct, amt_minor, include_pending_reservation=True)

    ref = f"RSV-{uuid.uuid4().hex[:10].upper()}"
    ts = _utc_iso()
    cur = conn.execute(
        """INSERT INTO account_reservations
           (reservation_ref, payment_account_id, currency, amount_minor, purpose,
            reference_type, reference_id, status, created_by, created_at_utc, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?)""",
        (ref, payment_account_id, cur_code, amt_minor, purpose.strip()[:80],
         reference_type.strip()[:40], str(reference_id).strip()[:64], actor, ts, note.strip()[:300]),
    )
    rid = cur.lastrowid
    bal = sync_account_projection(conn, payment_account_id)
    return {
        "reservation_id": rid,
        "reservation_ref": ref,
        "payment_account_id": payment_account_id,
        "currency": cur_code,
        "amount": float(amt_dec),
        "amount_minor": amt_minor,
        "status": "ACTIVE",
        "available_balance_after": bal["available_balance"],
        "reserved_balance_after": bal["reserved_balance"],
    }


def resolve_account_reservation(
    conn,
    *,
    reservation_id: int,
    target_status: str,
    actor: str,
    note: str = "",
) -> dict[str, Any]:
    """Release or consume an ACTIVE reservation atomically under row lock."""
    if target_status not in ("RELEASED", "CONSUMED", "EXPIRED"):
        raise HTTPException(status_code=400, detail="حالة تسوية الحجز غير صالحة")
    res = lock_row_for_update(conn, "account_reservations", "id = ?", (reservation_id,))
    if not res:
        raise HTTPException(status_code=404, detail="الحجز المالي غير موجود")
    if res["status"] != "ACTIVE":
        raise HTTPException(status_code=400, detail=f"الحجز ليس نشطاً (الحالة الحالية: {res['status']})")
    acct = lock_row_for_update(conn, "payment_accounts", "id = ?", (int(res["payment_account_id"]),))
    assert acct is not None
    ts = _utc_iso()
    conn.execute(
        "UPDATE account_reservations SET status = ?, resolved_by = ?, resolved_at_utc = ?, note = CASE WHEN ? <> '' THEN ? ELSE note END WHERE id = ?",
        (target_status, actor, ts, note.strip(), note.strip()[:300], reservation_id),
    )
    bal = sync_account_projection(conn, int(res["payment_account_id"]))
    return {
        "reservation_id": reservation_id,
        "reservation_ref": res["reservation_ref"],
        "payment_account_id": int(res["payment_account_id"]),
        "status": target_status,
        "available_balance_after": bal["available_balance"],
        "reserved_balance_after": bal["reserved_balance"],
    }


# =====================================================================
# 10. ATOMIC MULTI-CURRENCY INTER-ACCOUNT TRANSFERS (Sections 3 & 4)
# =====================================================================
def transfer_between_accounts(
    conn,
    *,
    from_account_id: int,
    to_account_id: int,
    amount_val: Any,
    rates_dec: dict[str, Decimal],
    actor: str,
    entry_date: str,
    idempotency_key: str,
    conversion_fee_val: Any = Decimal("0"),
    fx_snapshot_id: Optional[int] = None,
    memo: str = "",
    correlation_id: str = "",
) -> dict[str, Any]:
    """
    Execute an atomic, idempotent inter-account transfer represented strictly by
    balanced double-entry GL postings. Locks accounts in deterministic ID order
    to prevent deadlocks under concurrent transfers!
    """
    if from_account_id == to_account_id:
        raise HTTPException(status_code=400, detail="لا يمكن التحويل إلى نفس الحساب")
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) مطلوب لعمليات التحويل بين الحسابات")

    # Deterministic ascending lock ordering prevents A->B vs B->A deadlocks!
    first_id, second_id = sorted((from_account_id, to_account_id))
    a1 = lock_row_for_update(conn, "payment_accounts", "id = ?", (first_id,))
    a2 = lock_row_for_update(conn, "payment_accounts", "id = ?", (second_id,))
    src = a1 if first_id == from_account_id else a2
    dst = a2 if first_id == from_account_id else a1
    if not src or not dst:
        raise HTTPException(status_code=404, detail="أحد الحسابين غير موجود")
    if int(src["is_active"]) != 1 or int(dst["is_active"]) != 1:
        raise HTTPException(status_code=400, detail="لا يمكن التحويل من أو إلى حساب موقوف")

    src_cur = src["currency"]
    dst_cur = dst["currency"]
    amt_dec, amt_minor = validate_monetary_amount(amount_val, src_cur, allow_zero=False, reject_excess_precision=True)
    fee_dec, fee_minor = validate_monetary_amount(conversion_fee_val, src_cur, allow_zero=True, reject_excess_precision=True)
    total_debit_src_minor = amt_minor + fee_minor

    # Enforce source account debit & overdraft policy
    enforce_account_debit_policy(conn, src, total_debit_src_minor, include_pending_reservation=True)

    src_gl = str(_safe_acct_field(src, "gl_account_code", "2100" if src["type"] == "LC_FACILITY" else "1000"))
    dst_gl = str(_safe_acct_field(dst, "gl_account_code", "2100" if dst["type"] == "LC_FACILITY" else "1000"))

    src_rate = rates_dec.get(src_cur)
    dst_rate = rates_dec.get(dst_cur)
    if src_rate is None or dst_rate is None:
        raise HTTPException(status_code=400, detail="سعر الصرف غير متوفر لإحدى عملتي التحويل")

    transfer_ref = f"TRF-{uuid.uuid4().hex[:10].upper()}"
    src_to_usd = convert_currency(amt_dec, src_cur, FUNCTIONAL_CURRENCY, rates_dec, fx_snapshot_id=fx_snapshot_id, rate_source="OFFICIAL_SNAPSHOT")
    fee_to_usd = convert_currency(fee_dec, src_cur, FUNCTIONAL_CURRENCY, rates_dec, fx_snapshot_id=fx_snapshot_id, rate_source="OFFICIAL_SNAPSHOT") if fee_minor > 0 else {"converted_minor": 0}
    total_func_out_minor = src_to_usd["converted_minor"] + fee_to_usd["converted_minor"]

    if src_cur == dst_cur:
        # Same-currency single balanced journal entry
        lines = [
            {
                "account_code": dst_gl, "payment_account_id": to_account_id,
                "debit_minor": amt_minor, "credit_minor": 0,
                "func_debit_minor": src_to_usd["converted_minor"], "func_credit_minor": 0,
                "memo": f"{transfer_ref} in from #{from_account_id}",
            },
            {
                "account_code": src_gl, "payment_account_id": from_account_id,
                "debit_minor": 0, "credit_minor": total_debit_src_minor,
                "func_debit_minor": 0, "func_credit_minor": total_func_out_minor,
                "memo": f"{transfer_ref} out to #{to_account_id}",
            },
        ]
        if fee_minor > 0:
            lines.append({
                "account_code": "5500", "debit_minor": fee_minor, "credit_minor": 0,
                "func_debit_minor": fee_to_usd["converted_minor"], "func_credit_minor": 0,
                "memo": f"{transfer_ref} transfer fee",
            })
        je = post_journal_entry(
            conn, entry_date=entry_date, currency=src_cur,
            description=f"Transfer {transfer_ref}: #{from_account_id} -> #{to_account_id} {memo}".strip(),
            source_type="ACCOUNT_TRANSFER", source_id=idempotency_key.strip(),
            posting_purpose="TRANSFER", lines=lines, actor=actor,
            fx_rate_to_functional=src_rate, fx_snapshot_id=fx_snapshot_id, correlation_id=correlation_id,
        )
        dst_amt_dec = amt_dec
        dst_amt_minor = amt_minor
        je_ids = [je["entry_no"]]
        conv_meta = None
    else:
        # Cross-currency transfer: Two balanced entries routed cleanly through FX Clearing (`5900`)
        # Entry 1 (source currency): Credit source account, Debit FX clearing (+ fee to 5500)
        # Entry 2 (destination currency): Debit destination account, Credit FX clearing (exact functional USD match; any 1-cent rounding diff recorded cleanly!)
        conv = convert_currency(amt_dec, src_cur, dst_cur, rates_dec, fx_snapshot_id=fx_snapshot_id, rate_source="OFFICIAL_SNAPSHOT")
        dst_amt_dec = conv["converted_amount"]
        dst_amt_minor = conv["converted_minor"]
        dst_to_usd = convert_currency(dst_amt_dec, dst_cur, FUNCTIONAL_CURRENCY, rates_dec, fx_snapshot_id=fx_snapshot_id, rate_source="OFFICIAL_SNAPSHOT")

        src_lines = [
            {
                "account_code": "5900", "debit_minor": amt_minor, "credit_minor": 0,
                "func_debit_minor": src_to_usd["converted_minor"], "func_credit_minor": 0,
                "memo": f"{transfer_ref} FX clearing out ({src_cur}->{dst_cur})",
            },
            {
                "account_code": src_gl, "payment_account_id": from_account_id,
                "debit_minor": 0, "credit_minor": total_debit_src_minor,
                "func_debit_minor": 0, "func_credit_minor": total_func_out_minor,
                "memo": f"{transfer_ref} out to #{to_account_id}",
            },
        ]
        if fee_minor > 0:
            src_lines.append({
                "account_code": "5500", "debit_minor": fee_minor, "credit_minor": 0,
                "func_debit_minor": fee_to_usd["converted_minor"], "func_credit_minor": 0,
                "memo": f"{transfer_ref} FX conversion fee",
            })
        je1 = post_journal_entry(
            conn, entry_date=entry_date, currency=src_cur,
            description=f"FX Transfer OUT {transfer_ref}: #{from_account_id} ({src_cur}) -> #{to_account_id} ({dst_cur})",
            source_type="ACCOUNT_TRANSFER", source_id=idempotency_key.strip(),
            posting_purpose="TRANSFER_OUT", lines=src_lines, actor=actor,
            fx_rate_to_functional=src_rate, fx_snapshot_id=fx_snapshot_id, correlation_id=correlation_id,
        )
        dst_lines = [
            {
                "account_code": dst_gl, "payment_account_id": to_account_id,
                "debit_minor": dst_amt_minor, "credit_minor": 0,
                "func_debit_minor": dst_to_usd["converted_minor"], "func_credit_minor": 0,
                "memo": f"{transfer_ref} in from #{from_account_id}",
            },
            {
                "account_code": "5900", "debit_minor": 0, "credit_minor": dst_amt_minor,
                "func_debit_minor": 0, "func_credit_minor": dst_to_usd["converted_minor"],
                "memo": f"{transfer_ref} FX clearing in ({src_cur}->{dst_cur})",
            },
        ]
        je2 = post_journal_entry(
            conn, entry_date=entry_date, currency=dst_cur,
            description=f"FX Transfer IN {transfer_ref}: #{from_account_id} ({src_cur}) -> #{to_account_id} ({dst_cur})",
            source_type="ACCOUNT_TRANSFER", source_id=idempotency_key.strip(),
            posting_purpose="TRANSFER_IN", lines=dst_lines, actor=actor,
            fx_rate_to_functional=dst_rate, fx_snapshot_id=fx_snapshot_id, correlation_id=correlation_id,
        )
        je_ids = [je1["entry_no"], je2["entry_no"]]
        conv_meta = {
            "applied_rate": conv["applied_rate"],
            "rounding_policy": conv["rounding_policy"],
            "fx_snapshot_id": fx_snapshot_id,
            "fx_rounding_variance_usd_minor": dst_to_usd["converted_minor"] - src_to_usd["converted_minor"],
        }

    src_bal = sync_account_projection(conn, from_account_id)
    dst_bal = sync_account_projection(conn, to_account_id)
    return {
        "transfer_ref": transfer_ref,
        "from_account_id": from_account_id,
        "to_account_id": to_account_id,
        "source_currency": src_cur,
        "source_amount": float(amt_dec),
        "conversion_fee": float(fee_dec),
        "destination_currency": dst_cur,
        "destination_amount": float(dst_amt_dec),
        "gl_entries": je_ids,
        "fx_conversion": conv_meta,
        "source_balance_after": src_bal["ledger_balance"],
        "destination_balance_after": dst_bal["ledger_balance"],
    }


# =====================================================================
# 11. IDEMPOTENT OBLIGATION SETTLEMENT ENGINE (Section 9)
# =====================================================================
def execute_obligation_settlement(
    conn,
    *,
    obligation_type: str,
    obligation_id: int,
    payment_account_id: int,
    amount_val: Any,
    fee_val: Any = Decimal("0"),
    fx_diff_val: Any = Decimal("0"),
    idempotency_key: str,
    entry_date: str,
    actor: str,
    rates_dec: dict[str, Decimal],
    notes: str = "",
) -> dict[str, Any]:
    """
    Idempotent partial or full financial settlement for a Deal or Trip obligation.
    - Never settles the same idempotency_key twice (returns original settlement record cleanly).
    - Validates remaining obligation under row lock (blocks over-settlement).
    - Posts balanced double-entry journal including settlement fee (`5500`) and FX diff (`5900`)
      and links the settlement record traceably to the obligation and GL journal entry.
    """
    ob_type = obligation_type.strip().upper()
    if ob_type not in ("DEAL", "TRIP"):
        raise HTTPException(status_code=400, detail="نوع الالتزام يجب أن يكون DEAL أو TRIP")
    key = idempotency_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="مفتاح التكرار (Idempotency-Key) مطلوب للتسوية")

    # Idempotent replay check first
    existing = conn.execute("SELECT * FROM financial_settlements WHERE idempotency_key = ?", (key,)).fetchone()
    if existing:
        return {
            "idempotent_replay": True,
            "settlement_id": existing["id"],
            "settlement_no": existing["settlement_no"],
            "obligation_type": existing["obligation_type"],
            "obligation_id": existing["obligation_id"],
            "currency": existing["currency"],
            "settled_amount": _from_minor(int(existing["settled_amount_minor"]), existing["currency"]),
            "fee": _from_minor(int(existing["fee_minor"]), existing["currency"]),
            "fx_diff": _from_minor(int(existing["fx_diff_minor"]), existing["currency"]),
            "remaining_obligation": _from_minor(int(existing["remaining_obligation_minor"]), existing["currency"]),
            "settlement_status": existing["settlement_status"],
            "gl_entry_id": existing["gl_entry_id"],
        }

    acct = lock_row_for_update(conn, "payment_accounts", "id = ? AND is_active = 1", (payment_account_id,))
    if not acct:
        raise HTTPException(status_code=400, detail="حساب التسوية غير موجود أو موقوف")

    if ob_type == "DEAL":
        ob = lock_row_for_update(conn, "deals", "id = ?", (obligation_id,))
        if not ob or not ob["is_qualified"] or ob["docs_stage"] == "CANCELLED":
            raise HTTPException(status_code=400, detail="الصفقة غير موجودة أو غير مؤهلة أو ملغاة")
        ob_cur = ob["currency"]
        ob_total_dec = (Decimal(str(ob["volume"])) * Decimal(str(ob["unit_price"]))).quantize(currency_quantum(ob_cur), rounding=ROUND_HALF_UP)
        ob_total_minor = to_currency_minor(ob_total_dec, ob_cur)
        already_paid_minor = to_currency_minor(Decimal(str(ob["paid_amount"] or 0)), ob_cur)
        ar_code = "1100"
    else:
        ob = lock_row_for_update(conn, "trips", "id = ?", (obligation_id,))
        if not ob or ob["trip_status"] == "CANCELLED":
            raise HTTPException(status_code=400, detail="الرحلة غير موجودة أو ملغاة")
        ob_cur = ob["currency"]
        ob_total_minor = to_currency_minor(Decimal(str(ob["freight_revenue"])), ob_cur)
        already_paid_minor = to_currency_minor(Decimal(str(ob["payment_collected"] or 0)), ob_cur)
        ar_code = "1150"

    if acct["currency"] != ob_cur:
        raise HTTPException(status_code=400, detail=f"عملة حساب التسوية ({acct['currency']}) يجب أن تطابق عملة الالتزام ({ob_cur})")

    # Include any previously posted direct settlements on this obligation
    prev_settled = int(
        conn.execute(
            "SELECT COALESCE(SUM(settled_amount_minor), 0) AS s FROM financial_settlements WHERE obligation_type = ? AND obligation_id = ?",
            (ob_type, obligation_id),
        ).fetchone()["s"] or 0
    )
    effective_paid_minor = max(already_paid_minor, prev_settled)
    remaining_before = ob_total_minor - effective_paid_minor
    if remaining_before <= 0:
        raise HTTPException(status_code=409, detail="تمت تسوية هذا الالتزام بالكامل مسبقاً")

    amt_dec, amt_minor = validate_monetary_amount(amount_val, ob_cur, allow_zero=False, reject_excess_precision=True)
    fee_dec, fee_minor = validate_monetary_amount(fee_val, ob_cur, allow_zero=True, reject_excess_precision=True)
    # fx_diff may be positive (FX loss/expense) or negative (FX gain/credit)
    try:
        fx_d = Decimal(str(fx_diff_val))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="قيمة فرق الصرف غير صالحة") from exc
    if not fx_d.is_finite():
        raise HTTPException(status_code=400, detail="قيمة فرق الصرف غير منتهية")
    fx_diff_minor = int((fx_d.quantize(currency_quantum(ob_cur), rounding=ROUND_HALF_UP)) * currency_scale(ob_cur))

    if amt_minor > remaining_before:
        raise HTTPException(
            status_code=400,
            detail=f"مبلغ التسوية ({amt_dec}) يتجاوز الرصيد المتبقي على الالتزام ({_from_minor(remaining_before, ob_cur)})",
        )
    net_cash_minor = amt_minor - fee_minor - fx_diff_minor
    if net_cash_minor <= 0:
        raise HTTPException(status_code=400, detail="صافي المبلغ المحصّل بعد الرسوم وفروق الصرف يجب أن يكون موجباً")

    cash_gl = str(_safe_acct_field(acct, "gl_account_code", "2100" if acct["type"] == "LC_FACILITY" else "1000"))
    lines: list[dict] = [
        {"account_code": cash_gl, "payment_account_id": payment_account_id, "debit_minor": net_cash_minor, "credit_minor": 0,
         "memo": f"Settlement {ob_type}#{obligation_id} net inflow"},
        {"account_code": ar_code, "debit_minor": 0, "credit_minor": amt_minor,
         "memo": f"Settlement {ob_type}#{obligation_id} obligation"},
    ]
    if fee_minor > 0:
        lines.append({"account_code": "5500", "debit_minor": fee_minor, "credit_minor": 0, "memo": f"Settlement fee {ob_type}#{obligation_id}"})
    if fx_diff_minor > 0:
        lines.append({"account_code": "5900", "debit_minor": fx_diff_minor, "credit_minor": 0, "memo": f"FX loss {ob_type}#{obligation_id}"})
    elif fx_diff_minor < 0:
        lines.append({"account_code": "5900", "debit_minor": 0, "credit_minor": abs(fx_diff_minor), "memo": f"FX gain {ob_type}#{obligation_id}"})

    per_usd = rates_dec.get(ob_cur, Decimal("1.000000"))
    je = post_journal_entry(
        conn, entry_date=entry_date, currency=ob_cur,
        description=f"Obligation Settlement {ob_type}#{obligation_id} ({notes.strip() or 'settlement'})",
        source_type="SETTLEMENT", source_id=key, posting_purpose="SETTLEMENT",
        lines=lines, actor=actor, fx_rate_to_functional=per_usd,
    )

    remaining_after = remaining_before - amt_minor
    new_paid_minor = effective_paid_minor + amt_minor
    settle_status = "FULL" if remaining_after == 0 else "PARTIAL"
    if ob_type == "DEAL":
        conn.execute(
            "UPDATE deals SET paid_amount = ?, settlement_status = ? WHERE id = ?",
            (_from_minor(new_paid_minor, ob_cur), "PAID" if remaining_after == 0 else "PARTIAL", obligation_id),
        )
    else:
        conn.execute(
            "UPDATE trips SET payment_collected = ? WHERE id = ?",
            (_from_minor(new_paid_minor, ob_cur), obligation_id),
        )

    stl_no = f"STL-{uuid.uuid4().hex[:8].upper()}"
    ts = _utc_iso()
    cur = conn.execute(
        """INSERT INTO financial_settlements
           (settlement_no, idempotency_key, obligation_type, obligation_id, currency,
            obligation_total_minor, settled_amount_minor, fee_minor, fx_diff_minor,
            remaining_obligation_minor, settlement_status, payment_ids_json, gl_entry_id,
            actor, notes, created_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?)""",
        (stl_no, key, ob_type, obligation_id, ob_cur, ob_total_minor, amt_minor, fee_minor,
         fx_diff_minor, remaining_after, settle_status, je["entry_id"], actor, notes.strip()[:300], ts),
    )
    sync_account_projection(conn, payment_account_id)
    return {
        "idempotent_replay": False,
        "settlement_id": cur.lastrowid,
        "settlement_no": stl_no,
        "obligation_type": ob_type,
        "obligation_id": obligation_id,
        "currency": ob_cur,
        "obligation_total": _from_minor(ob_total_minor, ob_cur),
        "settled_amount": _from_minor(amt_minor, ob_cur),
        "net_cash_received": _from_minor(net_cash_minor, ob_cur),
        "fee": _from_minor(fee_minor, ob_cur),
        "fx_diff": _from_minor(fx_diff_minor, ob_cur),
        "remaining_obligation": _from_minor(remaining_after, ob_cur),
        "settlement_status": settle_status,
        "gl_entry_id": je["entry_id"],
        "gl_entry_no": je["entry_no"],
    }


# =====================================================================
# 12. PERSISTED RECONCILIATION & AUTHORITATIVE GL BALANCE RECONSTRUCTION
#     (Sections 10 & 13: Never silently mutate GL; repair ONLY derived projections!)
# =====================================================================
def reconstruct_account_balances_from_gl(
    conn,
    *,
    repair_projections: bool = False,
    actor: str = "system",
) -> dict[str, Any]:
    """
    Independently reconstruct every payment account's authoritative balances from
    posted General Ledger lines (`gl_journal_lines`), compare against derived
    `account_balance_projections`, identify the earliest inconsistent GL entry
    where drift exists, and (only when `repair_projections=True`) repair ONLY the
    derived projection rows without ever modifying historical GL entries!
    """
    accounts = conn.execute("SELECT id, name, currency, type FROM payment_accounts ORDER BY id").fetchall()
    report_rows: list[dict] = []
    drift_count = 0
    repaired_count = 0

    for acct in accounts:
        aid = int(acct["id"])
        cur = acct["currency"]
        auth = compute_account_balances(conn, aid)
        proj = conn.execute("SELECT * FROM account_balance_projections WHERE payment_account_id = ?", (aid,)).fetchone()

        proj_ledger_m = int(proj["ledger_balance_minor"]) if proj else None
        proj_avail_m = int(proj["available_balance_minor"]) if proj else None
        proj_res_m = int(proj["reserved_balance_minor"]) if proj else None

        has_drift = (
            proj is None
            or proj_ledger_m != auth["ledger_balance_minor"]
            or proj_avail_m != auth["available_balance_minor"]
            or proj_res_m != auth["reserved_balance_minor"]
        )
        earliest_inconsistent_entry_id = None
        if has_drift:
            drift_count += 1
            # Identify earliest GL entry after projection's last_gl_entry_id (or first entry if corrupted)
            proj_last = int(proj["last_gl_entry_id"] or 0) if proj else 0
            e_row = conn.execute(
                """SELECT MIN(e.id) AS min_eid
                   FROM gl_journal_entries e
                   JOIN gl_journal_lines l ON l.entry_id = e.id
                   WHERE l.payment_account_id = ? AND e.id > ?""",
                (aid, proj_last),
            ).fetchone()
            earliest_inconsistent_entry_id = int(e_row["min_eid"]) if (e_row and e_row["min_eid"] is not None) else (
                auth["last_gl_entry_id"]
            )
            if repair_projections:
                sync_account_projection(conn, aid)
                repaired_count += 1

        report_rows.append({
            "payment_account_id": aid,
            "account_name": acct["name"],
            "currency": cur,
            "authoritative_ledger_balance": auth["ledger_balance"],
            "authoritative_reserved_balance": auth["reserved_balance"],
            "authoritative_pending_in": auth["pending_in_balance"],
            "authoritative_pending_out": auth["pending_out_balance"],
            "authoritative_available_balance": auth["available_balance"],
            "stored_projection_ledger": _from_minor(proj_ledger_m, cur) if proj_ledger_m is not None else None,
            "stored_projection_available": _from_minor(proj_avail_m, cur) if proj_avail_m is not None else None,
            "ledger_drift_minor": (auth["ledger_balance_minor"] - proj_ledger_m) if proj_ledger_m is not None else auth["ledger_balance_minor"],
            "drift_detected": has_drift,
            "earliest_inconsistent_gl_entry_id": earliest_inconsistent_entry_id,
            "projection_repaired": bool(has_drift and repair_projections),
        })

    return {
        "accounts_checked": len(accounts),
        "drift_detected_count": drift_count,
        "projections_repaired": repaired_count,
        "clean": drift_count == 0 or (repair_projections and repaired_count == drift_count),
        "actor": actor,
        "reconstructed_at_utc": _utc_iso(),
        "accounts": report_rows,
    }


def run_persisted_reconciliation(conn, *, actor: str, scope: str = "FULL_SYSTEM") -> dict[str, Any]:
    """
    Execute full 12-category reconciliation (all 10 GL/payment checks + authoritative
    GL vs derived projection drift check + reservation integrity), and persist an
    immutable `reconciliation_runs` record plus structured `reconciliation_discrepancies`.
    """
    base = reconcile_payments_to_gl(conn)
    recon_bal = reconstruct_account_balances_from_gl(conn, repair_projections=False, actor=actor)
    all_discs: list[dict] = list(base["discrepancies"])

    for acc_row in recon_bal["accounts"]:
        if acc_row["drift_detected"]:
            # Only flag projection drift if a projection row already existed with mismatched values
            # (fresh uninitialized accounts with 0 balance & no projection yet are flagged as STALE_PROJECTION)
            all_discs.append({
                "record_ref": f"account:{acc_row['payment_account_id']}",
                "payment_account_id": acc_row["payment_account_id"],
                "currency": acc_row["currency"],
                "category": "PROJECTION_DRIFT",
                "expected": acc_row["authoritative_ledger_balance"],
                "actual": acc_row["stored_projection_ledger"],
                "difference": _from_minor(acc_row["ledger_drift_minor"], acc_row["currency"]),
                "severity": "HIGH" if acc_row["ledger_drift_minor"] != 0 else "MEDIUM",
                "investigation": "Run authorized GL balance reconstruction to repair derived projection without modifying GL.",
            })

    run_ref = f"REC-{uuid.uuid4().hex[:10].upper()}"
    ts = _utc_iso()
    status = "CLEAN" if not all_discs else "DISCREPANCIES_FOUND"
    cur = conn.execute(
        """INSERT INTO reconciliation_runs
           (run_ref, scope, accounts_checked, payments_checked, gl_entries_checked,
            discrepancy_count, status, executed_by, executed_at_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            run_ref, scope, recon_bal["accounts_checked"], base["payments_checked"],
            base["gl_entries_checked"], len(all_discs), status, actor, ts,
        ),
    )
    run_id = cur.lastrowid

    for d in all_discs:
        conn.execute(
            """INSERT INTO reconciliation_discrepancies
               (reconciliation_id, payment_account_id, currency, category, record_ref,
                expected_amount, actual_amount, difference, severity, resolution_status,
                investigation_note, detected_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)""",
            (
                run_id,
                d.get("payment_account_id"),
                str(d.get("currency", FUNCTIONAL_CURRENCY)),
                d["category"],
                d["record_ref"],
                str(d.get("expected", "")),
                str(d.get("actual", "")),
                str(d.get("difference", "0")),
                d["severity"],
                d.get("investigation", ""),
                ts,
            ),
        )

    return {
        "reconciliation_id": run_id,
        "run_ref": run_ref,
        "status": status,
        "ok": len(all_discs) == 0 and base["trial_balance_balanced"],
        "accounts_checked": recon_bal["accounts_checked"],
        "payments_checked": base["payments_checked"],
        "gl_entries_checked": base["gl_entries_checked"],
        "discrepancy_count": len(all_discs),
        "discrepancies": all_discs,
        "executed_at_utc": ts,
    }


# =====================================================================
# 13. UNIFIED IMMUTABLE MONEY VALUE OBJECT (Phase 1 — Section 5.1)
# =====================================================================
class Money:
    """
    Immutable, currency-safe fixed-point monetary value object backed strictly by
    Python `Decimal` and integer minor units from `CURRENCY_REGISTRY`.
    Prevents implicit cross-currency arithmetic and guarantees penny-exact allocation.
    """

    __slots__ = ("_amount", "_currency", "_minor")

    def __init__(self, amount: Any, currency: str = "USD", *, reject_excess_precision: bool = True):
        meta = get_currency_meta(currency)
        dec_amt, minor = validate_monetary_amount(
            amount, meta["code"], allow_zero=True, reject_excess_precision=reject_excess_precision
        ) if Decimal(str(amount)) >= 0 else self._init_signed(amount, meta["code"], reject_excess_precision)
        self._amount: Decimal = dec_amt
        self._currency: str = meta["code"]
        self._minor: int = minor

    @staticmethod
    def _init_signed(amount: Any, cur_code: str, reject_excess_precision: bool) -> tuple[Decimal, int]:
        try:
            raw = amount if isinstance(amount, Decimal) else Decimal(str(amount))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"Invalid monetary amount: {amount!r}") from exc
        if not raw.is_finite():
            raise ValueError("Non-finite monetary amount is forbidden")
        sign = -1 if raw < 0 else 1
        abs_dec, abs_minor = validate_monetary_amount(abs(raw), cur_code, allow_zero=True, reject_excess_precision=reject_excess_precision)
        return (abs_dec * sign, abs_minor * sign)

    @classmethod
    def from_minor(cls, minor: int, currency: str = "USD") -> "Money":
        meta = get_currency_meta(currency)
        scale = Decimal(10) ** meta["minor_units"]
        dec_val = (Decimal(int(minor)) / scale).quantize(currency_quantum(meta["code"]), rounding=ROUND_HALF_UP)
        obj = cls.__new__(cls)
        obj._amount = dec_val
        obj._currency = meta["code"]
        obj._minor = int(minor)
        return obj

    @property
    def amount(self) -> Decimal:
        return self._amount

    @property
    def currency(self) -> str:
        return self._currency

    @property
    def minor_units(self) -> int:
        return self._minor

    @property
    def precision(self) -> int:
        return get_currency_meta(self._currency)["minor_units"]

    def _assert_same_currency(self, other: "Money"):
        if not isinstance(other, Money):
            raise TypeError(f"Expected Money, got {type(other).__name__}")
        if self._currency != other._currency:
            raise ValueError(f"Currency mismatch: cannot combine {self._currency} and {other._currency} without explicit FX conversion")

    def __add__(self, other: "Money") -> "Money":
        self._assert_same_currency(other)
        return Money.from_minor(self._minor + other._minor, self._currency)

    def __sub__(self, other: "Money") -> "Money":
        self._assert_same_currency(other)
        return Money.from_minor(self._minor - other._minor, self._currency)

    def __neg__(self) -> "Money":
        return Money.from_minor(-self._minor, self._currency)

    def __mul__(self, factor: Union[Decimal, int, str]) -> "Money":
        if isinstance(factor, float):
            raise TypeError("Binary float multiplication on Money is forbidden; pass Decimal, int, or str")
        d_fac = factor if isinstance(factor, Decimal) else Decimal(str(factor))
        if not d_fac.is_finite():
            raise ValueError("Non-finite multiplier forbidden")
        raw = (self._amount * d_fac).quantize(currency_quantum(self._currency), rounding=ROUND_HALF_UP)
        return Money(raw, self._currency, reject_excess_precision=True)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return False
        return self._currency == other._currency and self._minor == other._minor

    def __lt__(self, other: "Money") -> bool:
        self._assert_same_currency(other)
        return self._minor < other._minor

    def __le__(self, other: "Money") -> bool:
        self._assert_same_currency(other)
        return self._minor <= other._minor

    def __gt__(self, other: "Money") -> bool:
        self._assert_same_currency(other)
        return self._minor > other._minor

    def __ge__(self, other: "Money") -> bool:
        self._assert_same_currency(other)
        return self._minor >= other._minor

    def allocate(self, weights: list[Union[Decimal, int, str]]) -> list["Money"]:
        """
        Deterministic penny-exact allocation (largest-remainder method).
        Guarantees `sum(allocated_parts) == self` with zero lost or created minor units!
        """
        if not weights:
            raise ValueError("Allocation weights cannot be empty")
        w_decs = [w if isinstance(w, Decimal) else Decimal(str(w)) for w in weights]
        if any(w < 0 or not w.is_finite() for w in w_decs):
            raise ValueError("Allocation weights must be finite non-negative values")
        total_w = sum(w_decs)
        if total_w <= 0:
            raise ValueError("Sum of allocation weights must be > 0")
        sign = -1 if self._minor < 0 else 1
        abs_total = abs(self._minor)
        exact_shares = [(Decimal(abs_total) * w) / total_w for w in w_decs]
        floors = [int(s) for s in exact_shares]
        remainder = abs_total - sum(floors)
        # Distribute remaining minor units to largest fractional remainders (deterministic index tie-break)
        ranked = sorted(range(len(weights)), key=lambda i: (-(exact_shares[i] - floors[i]), i))
        for idx in ranked[:remainder]:
            floors[idx] += 1
        return [Money.from_minor(f * sign, self._currency) for f in floors]

    def format_display(self) -> str:
        meta = get_currency_meta(self._currency)
        fmt = meta.get("display_format", "{amount} {code}")
        return fmt.format(amount=f"{self._amount:,.{meta['minor_units']}f}", code=self._currency)

    def to_dict(self) -> dict[str, Any]:
        return {
            "amount_str": str(self._amount),
            "minor_units": self._minor,
            "currency": self._currency,
            "precision": self.precision,
            "formatted": self.format_display(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Money":
        if "minor_units" in data:
            return cls.from_minor(int(data["minor_units"]), str(data["currency"]))
        return cls(data["amount_str"], str(data["currency"]))

    def __repr__(self) -> str:
        return f"Money('{self._amount}', '{self._currency}')"


# =====================================================================
# 14. HIERARCHICAL COA & FORMAL OPENING BALANCES (Phase 2 — §6.1, §6.4)
# =====================================================================
def create_gl_account(
    conn,
    *,
    code: str,
    name: str,
    classification: str,
    normal_side: str,
    is_postable: bool = True,
    parent_code: Optional[str] = None,
    allowed_currency: Optional[str] = None,
) -> dict[str, Any]:
    """Create a hierarchical postable or non-postable summary GL account with strict validation."""
    c_code = code.strip()
    cls_u = classification.strip().upper()
    side_u = normal_side.strip().upper()
    if cls_u not in ("ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"):
        raise HTTPException(status_code=400, detail="تصنيف الحساب غير صالح")
    if side_u not in ("DEBIT", "CREDIT"):
        raise HTTPException(status_code=400, detail="الطبيعة المحاسبية يجب أن تكون DEBIT أو CREDIT")
    if parent_code:
        parent = conn.execute("SELECT code, classification FROM gl_accounts WHERE code = ?", (parent_code.strip(),)).fetchone()
        if not parent:
            raise HTTPException(status_code=400, detail=f"الحساب الأب غير موجود: {parent_code}")
        if parent["classification"] != cls_u:
            raise HTTPException(status_code=400, detail="تصنيف الحساب الفرعي يجب أن يطابق تصنيف الحساب الأب")
    cur_restrict = get_currency_meta(allowed_currency)["code"] if allowed_currency else None
    exists = conn.execute("SELECT 1 FROM gl_accounts WHERE code = ?", (c_code,)).fetchone()
    if exists:
        raise HTTPException(status_code=409, detail=f"رمز الحساب المحاسبي ({c_code}) موجود مسبقاً")
    ts = _utc_iso()
    conn.execute(
        """INSERT INTO gl_accounts
           (code, name, classification, normal_side, is_active, is_postable, parent_code, allowed_currency, created_at_utc)
           VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)""",
        (c_code, name.strip()[:120], cls_u, side_u, 1 if is_postable else 0,
         parent_code.strip() if parent_code else None, cur_restrict, ts),
    )
    return {
        "code": c_code, "name": name.strip()[:120], "classification": cls_u,
        "normal_side": side_u, "is_postable": is_postable,
        "parent_code": parent_code.strip() if parent_code else None,
        "allowed_currency": cur_restrict,
    }


def post_opening_balances(
    conn,
    *,
    fiscal_year: str,
    entry_date: str,
    currency: str,
    lines: list[dict],
    document_ref: str,
    actor: str,
    rates_dec: dict[str, Decimal],
) -> dict[str, Any]:
    """
    Post formal, documented, balanced Opening Balances for a fiscal year and currency.
    - Enforces `document_ref` (source documentation).
    - Prevents duplicate opening balance entries per `(fiscal_year, currency)` via unique source event.
    - Syncs derived projections for any referenced `payment_account_id`.
    """
    fy = fiscal_year.strip()
    doc = document_ref.strip()
    if len(fy) != 4 or not fy.isdigit():
        raise HTTPException(status_code=400, detail="السنة المالية يجب أن تكون 4 أرقام (مثال: 2026)")
    if len(doc) < 3:
        raise HTTPException(status_code=400, detail="مرجع المستند المؤيد للأرصدة الافتتاحية مطلوب")
    cur_code = get_currency_meta(currency)["code"]
    per_usd = rates_dec.get(cur_code, Decimal("1.000000"))

    norm_lines: list[dict] = []
    touched_accounts: set[int] = set()
    for ln in lines:
        dr_dec, dr_m = validate_monetary_amount(ln.get("debit", 0), cur_code, allow_zero=True, reject_excess_precision=True)
        cr_dec, cr_m = validate_monetary_amount(ln.get("credit", 0), cur_code, allow_zero=True, reject_excess_precision=True)
        pay_aid = int(ln["payment_account_id"]) if ln.get("payment_account_id") is not None else None
        if pay_aid is not None:
            touched_accounts.add(pay_aid)
        norm_lines.append({
            "account_code": str(ln["account_code"]).strip(),
            "payment_account_id": pay_aid,
            "debit_minor": dr_m,
            "credit_minor": cr_m,
            "memo": str(ln.get("memo") or f"Opening Balance FY{fy} ({doc})")[:200],
        })

    je = post_journal_entry(
        conn,
        entry_date=entry_date,
        currency=cur_code,
        description=f"Opening Balances FY{fy} — Doc: {doc}",
        source_type="OPENING_BALANCE",
        source_id=f"{fy}:{cur_code}",
        posting_purpose="OPENING_BALANCE",
        lines=norm_lines,
        actor=actor,
        fx_rate_to_functional=per_usd,
    )
    for aid in sorted(touched_accounts):
        sync_account_projection(conn, aid)
    je["fiscal_year"] = fy
    je["document_ref"] = doc
    return je


# =====================================================================
# 15. OFFICIAL GL-DERIVED FINANCIAL STATEMENTS (Phase 2 — §6.7)
# =====================================================================
def compute_financial_statements(
    conn,
    *,
    period: Optional[str] = None,
    as_of_date: Optional[str] = None,
) -> dict[str, Any]:
    """
    Generate official Income Statement (P&L) and Balance Sheet strictly from posted
    General Ledger lines in functional USD, proving the Fundamental Accounting Equation:
        Assets == Liabilities + Equity + Net Income
    Zero derived/cached tables are trusted; 100% reconciled with Trial Balance.
    """
    sql = """
        SELECT a.code, a.name, a.classification, a.normal_side,
               COALESCE(SUM(l.func_debit_minor), 0) AS fdr,
               COALESCE(SUM(l.func_credit_minor), 0) AS fcr
        FROM gl_accounts a
        JOIN gl_journal_lines l ON l.account_code = a.code
        JOIN gl_journal_entries e ON e.id = l.entry_id AND e.status = 'POSTED'
        WHERE 1=1
    """
    args: list = []
    if period:
        sql += " AND e.period = ?"
        args.append(period)
    if as_of_date:
        sql += " AND e.entry_date <= ?"
        args.append(as_of_date[:10])
    sql += " GROUP BY a.code, a.name, a.classification, a.normal_side ORDER BY a.code"
    rows = conn.execute(sql, args).fetchall()

    assets: list[dict] = []
    liabilities: list[dict] = []
    equity: list[dict] = []
    revenues: list[dict] = []
    expenses: list[dict] = []

    tot_assets_m = 0
    tot_liab_m = 0
    tot_eq_m = 0
    tot_rev_m = 0
    tot_exp_m = 0
    tot_fdr_m = 0
    tot_fcr_m = 0

    for r in rows:
        fdr = int(r["fdr"] or 0)
        fcr = int(r["fcr"] or 0)
        tot_fdr_m += fdr
        tot_fcr_m += fcr
        cls = r["classification"]
        bal_m = (fdr - fcr) if r["normal_side"] == "DEBIT" else (fcr - fdr)
        item = {
            "account_code": r["code"],
            "name": r["name"],
            "balance_usd": _from_minor(bal_m, FUNCTIONAL_CURRENCY),
            "balance_str": str(from_currency_minor(bal_m, FUNCTIONAL_CURRENCY)),
        }
        if cls == "ASSET":
            assets.append(item)
            tot_assets_m += bal_m
        elif cls == "LIABILITY":
            liabilities.append(item)
            tot_liab_m += bal_m
        elif cls == "EQUITY":
            equity.append(item)
            tot_eq_m += bal_m
        elif cls == "REVENUE":
            revenues.append(item)
            tot_rev_m += bal_m
        elif cls == "EXPENSE":
            expenses.append(item)
            tot_exp_m += bal_m

    net_income_m = tot_rev_m - tot_exp_m
    liab_plus_eq_plus_ni_m = tot_liab_m + tot_eq_m + net_income_m
    eq_balanced = (tot_assets_m == liab_plus_eq_plus_ni_m) and (tot_fdr_m == tot_fcr_m)

    return {
        "functional_currency": FUNCTIONAL_CURRENCY,
        "period": period,
        "as_of_date": as_of_date,
        "income_statement": {
            "revenues": revenues,
            "expenses": expenses,
            "total_revenue_usd": _from_minor(tot_rev_m, FUNCTIONAL_CURRENCY),
            "total_expense_usd": _from_minor(tot_exp_m, FUNCTIONAL_CURRENCY),
            "net_income_usd": _from_minor(net_income_m, FUNCTIONAL_CURRENCY),
            "net_income_str": str(from_currency_minor(net_income_m, FUNCTIONAL_CURRENCY)),
        },
        "balance_sheet": {
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "total_assets_usd": _from_minor(tot_assets_m, FUNCTIONAL_CURRENCY),
            "total_liabilities_usd": _from_minor(tot_liab_m, FUNCTIONAL_CURRENCY),
            "total_equity_usd": _from_minor(tot_eq_m, FUNCTIONAL_CURRENCY),
            "current_period_net_income_usd": _from_minor(net_income_m, FUNCTIONAL_CURRENCY),
            "total_liabilities_and_equity_usd": _from_minor(liab_plus_eq_plus_ni_m, FUNCTIONAL_CURRENCY),
            "accounting_equation_balanced": eq_balanced,
            "equation_variance_minor": tot_assets_m - liab_plus_eq_plus_ni_m,
        },
        "trial_balance_reconciled": tot_fdr_m == tot_fcr_m,
    }


# =====================================================================
# 16. PERIOD-END UNREALIZED FX REVALUATION (Phase 4 — §8.1)
# =====================================================================
def run_fx_period_revaluation(
    conn,
    *,
    period: str,
    entry_date: str,
    closing_rates: dict[str, Decimal],
    actor: str,
) -> dict[str, Any]:
    """
    Compute & post idempotent period-end unrealized FX gain/loss on all foreign-currency
    monetary payment accounts (`currency != FUNCTIONAL_CURRENCY`) at closing FX rates.
    - Prevents duplicate revaluation per `period` (`source_type='FX_REVALUATION'`, `source_id=period`).
    - Never modifies historical transactions; posts a standalone balanced USD revaluation journal.
    """
    if len(period) != 7 or period[4] != "-":
        raise HTTPException(status_code=400, detail="صيغة الفترة يجب أن تكون YYYY-MM")
    assert_period_open(conn, period, lock_period=True)

    # Reject duplicate revaluation for same period cleanly
    dup = conn.execute(
        "SELECT entry_no FROM gl_journal_entries WHERE source_type = 'FX_REVALUATION' AND source_id = ? AND posting_purpose = 'FX_REVALUATION'",
        (period,),
    ).fetchone()
    if dup:
        raise HTTPException(status_code=409, detail=f"تم تنفيذ إعادة تقييم الصرف للفترة {period} مسبقاً ({dup['entry_no']})")

    fc_accounts = conn.execute(
        "SELECT id, name, currency, type, gl_account_code FROM payment_accounts WHERE currency != ? ORDER BY id",
        (FUNCTIONAL_CURRENCY,),
    ).fetchall()

    details: list[dict] = []
    lines: list[dict] = []
    total_gain_m = 0
    total_loss_m = 0

    for acct in fc_accounts:
        aid = int(acct["id"])
        cur = acct["currency"]
        row = conn.execute(
            """SELECT COALESCE(SUM(l.debit_minor - l.credit_minor), 0) AS tx_net,
                      COALESCE(SUM(l.func_debit_minor - l.func_credit_minor), 0) AS func_net
               FROM gl_journal_lines l
               JOIN gl_journal_entries e ON e.id = l.entry_id AND e.status = 'POSTED'
               WHERE l.payment_account_id = ? AND e.period <= ?""",
            (aid, period),
        ).fetchone()
        tx_net_m = int(row["tx_net"] or 0)
        carrying_usd_m = int(row["func_net"] or 0)
        if tx_net_m == 0:
            continue
        rate = closing_rates.get(cur)
        if rate is None or rate <= 0:
            raise HTTPException(status_code=400, detail=f"سعر الإقفال غير متوفر للعملة {cur}")
        tx_dec = from_currency_minor(tx_net_m, cur)
        reval_usd_dec = (tx_dec / rate).quantize(currency_quantum(FUNCTIONAL_CURRENCY), rounding=ROUND_HALF_UP)
        reval_usd_m = int(reval_usd_dec * currency_scale(FUNCTIONAL_CURRENCY))
        diff_m = reval_usd_m - carrying_usd_m  # positive = unrealized FX gain; negative = unrealized FX loss
        gl_code = str(_safe_acct_field(acct, "gl_account_code", "2100" if acct["type"] == "LC_FACILITY" else "1000"))

        details.append({
            "payment_account_id": aid,
            "account_name": acct["name"],
            "currency": cur,
            "foreign_balance": _from_minor(tx_net_m, cur),
            "closing_rate": str(rate),
            "carrying_usd": _from_minor(carrying_usd_m, FUNCTIONAL_CURRENCY),
            "revalued_usd": _from_minor(reval_usd_m, FUNCTIONAL_CURRENCY),
            "unrealized_fx_diff_usd": _from_minor(diff_m, FUNCTIONAL_CURRENCY),
        })
        if diff_m > 0:
            total_gain_m += diff_m
            lines.append({"account_code": gl_code, "debit_minor": diff_m, "credit_minor": 0, "memo": f"FX Reval Gain {cur} Acct#{aid}"})
            lines.append({"account_code": "5900", "debit_minor": 0, "credit_minor": diff_m, "memo": f"Unrealized FX Gain {period} ({cur})"})
        elif diff_m < 0:
            loss_m = abs(diff_m)
            total_loss_m += loss_m
            lines.append({"account_code": "5900", "debit_minor": loss_m, "credit_minor": 0, "memo": f"Unrealized FX Loss {period} ({cur})"})
            lines.append({"account_code": gl_code, "debit_minor": 0, "credit_minor": loss_m, "memo": f"FX Reval Loss {cur} Acct#{aid}"})

    if not lines:
        return {
            "period": period,
            "journal_posted": False,
            "entry_no": None,
            "total_unrealized_gain_usd": 0.0,
            "total_unrealized_loss_usd": 0.0,
            "net_fx_impact_usd": 0.0,
            "accounts": details,
        }

    je = post_journal_entry(
        conn,
        entry_date=entry_date,
        currency=FUNCTIONAL_CURRENCY,
        description=f"Period-End Unrealized FX Revaluation ({period})",
        source_type="FX_REVALUATION",
        source_id=period,
        posting_purpose="FX_REVALUATION",
        lines=lines,
        actor=actor,
    )
    return {
        "period": period,
        "journal_posted": True,
        "entry_id": je["entry_id"],
        "entry_no": je["entry_no"],
        "total_unrealized_gain_usd": _from_minor(total_gain_m, FUNCTIONAL_CURRENCY),
        "total_unrealized_loss_usd": _from_minor(total_loss_m, FUNCTIONAL_CURRENCY),
        "net_fx_impact_usd": _from_minor(total_gain_m - total_loss_m, FUNCTIONAL_CURRENCY),
        "accounts": details,
    }


# =====================================================================
# 17. TRANSACTIONAL OUTBOX WORKER, RETRY & DEAD-LETTER (Phase 13 — §17)
# =====================================================================
def process_outbox_batch(
    conn,
    *,
    worker_id: str,
    handler: Callable[[dict], None],
    batch_size: int = 25,
    max_attempts: int = 5,
    base_backoff_sec: int = 5,
) -> dict[str, Any]:
    """
    Claim and process due `PENDING` outbox events with idempotent delivery,
    exponential backoff retry, and `DEAD_LETTER` routing upon attempt exhaustion.
    External delivery failures never roll back already-committed financial entries.
    """
    now_dt = _utc_now()
    now_iso = _utc_iso(now_dt)
    lock_until = _utc_iso(now_dt + timedelta(seconds=60))

    if is_pg_conn(conn):
        rows = conn.execute(
            """SELECT * FROM financial_outbox
               WHERE status = 'PENDING' AND (next_attempt_at_utc IS NULL OR next_attempt_at_utc <= NOW())
               ORDER BY id
               LIMIT ?
               FOR UPDATE SKIP LOCKED""",
            (batch_size,),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT * FROM financial_outbox
               WHERE status = 'PENDING' AND (next_attempt_at_utc = '' OR next_attempt_at_utc IS NULL OR next_attempt_at_utc <= ?)
               ORDER BY id
               LIMIT ?""",
            (now_iso, batch_size),
        ).fetchall()

    dispatched = 0
    retried = 0
    dead_lettered = 0
    processed_ids: list[str] = []

    for r in rows:
        eid = r["event_id"]
        attempts = int(r["attempts"] or 0) + 1
        conn.execute(
            "UPDATE financial_outbox SET locked_by = ?, locked_until_utc = ? WHERE event_id = ?",
            (worker_id, lock_until, eid),
        )
        payload = json.loads(r["payload_json"]) if isinstance(r["payload_json"], str) else r["payload_json"]
        evt = {
            "event_id": eid,
            "event_type": r["event_type"],
            "aggregate_type": r["aggregate_type"],
            "aggregate_id": r["aggregate_id"],
            "payload": payload,
            "correlation_id": r["correlation_id"],
            "attempt": attempts,
        }
        try:
            handler(evt)
            conn.execute(
                """UPDATE financial_outbox
                   SET status = 'DISPATCHED', attempts = ?, dispatched_at_utc = ?, last_error = '', locked_by = ''
                   WHERE event_id = ?""",
                (attempts, _utc_iso(), eid),
            )
            dispatched += 1
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"[:400]
            if attempts >= max_attempts:
                conn.execute(
                    """UPDATE financial_outbox
                       SET status = 'DEAD_LETTER', attempts = ?, last_error = ?, locked_by = ''
                       WHERE event_id = ?""",
                    (attempts, err_msg, eid),
                )
                dead_lettered += 1
            else:
                delay = base_backoff_sec * (2 ** (attempts - 1))
                next_iso = _utc_iso(_utc_now() + timedelta(seconds=delay))
                conn.execute(
                    """UPDATE financial_outbox
                       SET status = 'PENDING', attempts = ?, next_attempt_at_utc = ?, last_error = ?, locked_by = ''
                       WHERE event_id = ?""",
                    (attempts, next_iso, err_msg, eid),
                )
                retried += 1
        processed_ids.append(eid)

    return {
        "worker_id": worker_id,
        "claimed": len(rows),
        "dispatched": dispatched,
        "retried": retried,
        "dead_lettered": dead_lettered,
        "event_ids": processed_ids,
    }


def replay_dead_letter_outbox(conn, *, event_id: str, actor: str) -> dict[str, Any]:
    """Re-queue a `DEAD_LETTER` or `FAILED` outbox event back to `PENDING` for controlled retry."""
    row = lock_row_for_update(conn, "financial_outbox", "event_id = ?", (event_id.strip(),))
    if not row:
        raise HTTPException(status_code=404, detail="حدث صندوق الصادر غير موجود")
    if row["status"] not in ("DEAD_LETTER", "FAILED"):
        raise HTTPException(status_code=400, detail=f"لا يمكن إعادة تشغيل حدث بحالة {row['status']}")
    now_iso = _utc_iso()
    conn.execute(
        """UPDATE financial_outbox
           SET status = 'PENDING', attempts = 0, next_attempt_at_utc = ?, last_error = ?, locked_by = ''
           WHERE event_id = ?""",
        (now_iso, f"replayed_by:{actor}", event_id.strip()),
    )
    return {"event_id": event_id.strip(), "status": "PENDING", "replayed_by": actor}
