import csv
import hashlib
import hmac
import html
import io
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Literal, Optional

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

APP_TITLE = "ARKANOS ENERGY OS"
APP_SUBTITLE = "A Subsidiary of ARKANOS HOLDING"
DB_PATH = os.getenv("ARKANOS_DB", "arkanos_energy_v4.db")
BACKUP_DIR = os.getenv("ARKANOS_BACKUP_DIR", "backups")
NTFY_SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh")
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "")
MIN_MARGIN_FLOOR = float(os.getenv("ARKANOS_MIN_MARGIN", "0.05"))
LOSS_TOLERANCE_PCT = float(os.getenv("ARKANOS_LOSS_TOLERANCE_PCT", "0.50"))
# حد أدنى للهامش لكل نوع صفقة (الباخرة بالطن، والصهريج/البرميل باللتر) - اضبط كل قيمة حسب وحدتها
MARGIN_FLOORS = {
    "B2B_VESSEL": float(os.getenv("ARKANOS_MIN_MARGIN_VESSEL", str(MIN_MARGIN_FLOOR))),
    "B2C_TRUCK": float(os.getenv("ARKANOS_MIN_MARGIN_TRUCK", str(MIN_MARGIN_FLOOR))),
    "B2C_DRUM": float(os.getenv("ARKANOS_MIN_MARGIN_DRUM", str(MIN_MARGIN_FLOOR))),
}
TRUST_PROXY = os.getenv("ARKANOS_TRUST_PROXY", "0") == "1"  # فعّلها فقط خلف بروكسي موثوق
PAGE_LIMIT = 200

# --- أمان ---
PBKDF2_ITERS = 600_000
LEGACY_ITERS = 120_000
SESSION_TTL = int(os.getenv("ARKANOS_SESSION_TTL", str(8 * 3600)))
COOKIE_SECURE = os.getenv("ARKANOS_COOKIE_SECURE", "0") == "1"  # فعّلها "1" خلف HTTPS
WEBHOOK_SECRET = os.getenv("ARKANOS_WEBHOOK_SECRET", "")
RESET_SEED_PASSWORDS = os.getenv("ARKANOS_RESET_PASSWORDS", "0") == "1"
MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SEC = 300

SESSIONS: dict[str, dict] = {}
LOGIN_ATTEMPTS: dict[str, list[float]] = {}
app = FastAPI(title=APP_TITLE, version="4.3-ENTERPRISE")

DealType = Literal["B2B_VESSEL", "B2C_TRUCK", "B2C_DRUM"]
PayMethod = Literal["LC", "SBLC", "UAE_BANK", "KSA_BANK", "CASH_ON_DELIVERY", "UNVERIFIED"]
DocsStage = Literal["LOI_PENDING", "FCO_SENT", "NCNDA_IMFPA", "POP_REVIEW", "CONTRACTED", "CANCELLED"]
SettleStatus = Literal["PENDING", "PARTIAL", "PAID"]
Currency = Literal["USD", "SAR", "AED", "SDG"]
SupplyMode = Literal["VESSEL", "DEPOT_TANK", "DRUM_OIL"]
ServiceType = Literal["OIL_CHANGE", "TIRES", "BRAKES", "ENGINE", "OTHER"]
AllocTarget = Literal["GOLD_RESERVE", "WORKING_CAPITAL", "EXPANSION"]

esc = lambda v: html.escape("" if v is None else str(v))  # noqa: E731


# ==========================================
# 1. الأمان والنسخ الاحتياطي والتدقيق
# ==========================================
def _pbkdf2(password: str, salt: str, iters: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iters).hex()


def hash_pw(password: str) -> str:
    salt = secrets.token_hex(16)
    return f"{PBKDF2_ITERS}${salt}${_pbkdf2(password, salt, PBKDF2_ITERS)}"


def verify_pw(password: str, stored: str) -> bool:
    parts = stored.split("$")
    try:
        if len(parts) == 3:
            iters, salt, digest = int(parts[0]), parts[1], parts[2]
        elif len(parts) == 2:  # صيغة قديمة (متوافقة مع قواعد بيانات سابقة)
            iters, salt, digest = LEGACY_ITERS, parts[0], parts[1]
        else:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(_pbkdf2(password, salt, iters), digest)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db():
    """اتصال يُغلق دائمًا؛ commit عند النجاح وrollback عند الخطأ."""
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_s() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def now_m() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def log_audit(conn: sqlite3.Connection, actor: str, action: str, entity: str, entity_id, details: dict):
    conn.execute(
        "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (actor, action, entity, str(entity_id), json.dumps(details, ensure_ascii=False), now_s()),
    )


def create_db_backup() -> str:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    path = os.path.join(BACKUP_DIR, f"arkanos_energy_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return path


async def notify_ntfy(title_ar: str, body: str):
    if not NTFY_TOPIC:
        return
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            # ترويسات HTTP لا تدعم العربية؛ العنوان ثابت بالإنجليزية والعربي داخل النص
            await client.post(
                f"{NTFY_SERVER.rstrip('/')}/{NTFY_TOPIC}",
                content=f"{title_ar}\n{body}".encode("utf-8"),
                headers={"Title": "ARKANOS Alert", "Priority": "high"},
            )
    except Exception:
        pass


def _seed_password(env_name: str, uname: str) -> str:
    pw = os.getenv(env_name)
    if not pw:
        pw = secrets.token_urlsafe(14)
        print(f"[ARKANOS] لا يوجد {env_name}. كلمة مرور مؤقتة للمستخدم '{uname}': {pw}  (غيّرها عبر متغير البيئة)")
    return pw


def init_db():
    with db() as conn:
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, country TEXT NOT NULL,
            supply_mode TEXT NOT NULL, chain_hops INTEGER NOT NULL DEFAULT 1,
            pop_verified INTEGER NOT NULL DEFAULT 0, contact_info TEXT, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, supplier_id INTEGER, deal_type TEXT NOT NULL,
            client_name TEXT NOT NULL, client_phone TEXT, product TEXT NOT NULL, volume REAL NOT NULL,
            unit_price REAL NOT NULL, commission_or_margin REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD',
            delivery_location TEXT NOT NULL, payment_method TEXT NOT NULL,
            docs_stage TEXT NOT NULL DEFAULT 'LOI_PENDING', settlement_status TEXT NOT NULL DEFAULT 'PENDING',
            paid_amount REAL NOT NULL DEFAULT 0.0, is_qualified INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'NEW', created_at TEXT NOT NULL,
            FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE SET NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS trucks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, plate_number TEXT UNIQUE NOT NULL,
            truck_type TEXT NOT NULL DEFAULT 'TANKER', operating_hours REAL NOT NULL DEFAULT 0,
            last_service_hours REAL NOT NULL DEFAULT 0, service_interval_hours REAL NOT NULL DEFAULT 200,
            created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT, truck_plate TEXT NOT NULL, driver_name TEXT NOT NULL,
            route TEXT NOT NULL, loaded_liters REAL NOT NULL, delivered_liters REAL,
            loss_liters REAL NOT NULL DEFAULT 0, loss_pct REAL NOT NULL DEFAULT 0,
            hours_used REAL NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'USD',
            freight_revenue REAL NOT NULL, fuel_cost REAL NOT NULL DEFAULT 0,
            driver_allowance REAL NOT NULL DEFAULT 0, maintenance_reserve REAL NOT NULL DEFAULT 0,
            net_profit REAL NOT NULL, payment_collected REAL NOT NULL DEFAULT 0,
            trip_status TEXT NOT NULL DEFAULT 'IN_TRANSIT', created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS maintenance_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, truck_plate TEXT NOT NULL, service_type TEXT NOT NULL,
            cost REAL NOT NULL, hours_at_service REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS holding_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, division_name TEXT NOT NULL DEFAULT 'ARKANOS ENERGY',
            amount REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD', allocation_target TEXT NOT NULL,
            notes TEXT, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS whatsapp_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT NOT NULL, intent TEXT NOT NULL,
            message_body TEXT NOT NULL, auto_reply TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
            entity TEXT NOT NULL, entity_id TEXT NOT NULL, details_json TEXT NOT NULL, created_at TEXT NOT NULL)""")

        c.execute("CREATE TABLE IF NOT EXISTS fx_rates (currency TEXT PRIMARY KEY, per_usd REAL NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)")
        for fx_cur, fx_rate in (("USD", 1.0), ("SAR", 3.75), ("AED", 3.6725)):
            c.execute("INSERT OR IGNORE INTO fx_rates (currency, per_usd, updated_at, updated_by) VALUES (?, ?, ?, ?)", (fx_cur, fx_rate, now_m(), "system"))
        mcols = [r[1] for r in c.execute("PRAGMA table_info(maintenance_logs)").fetchall()]
        if "currency" not in mcols:
            c.execute("ALTER TABLE maintenance_logs ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD'")

        seeds = [
            (os.getenv("ARKANOS_CEO_USER", "ceo"), "ARKANOS_CEO_PASS", "holding_ceo"),
            (os.getenv("ARKANOS_BROKER_USER", "broker"), "ARKANOS_BROKER_PASS", "broker"),
            (os.getenv("ARKANOS_OPS_USER", "dispatcher"), "ARKANOS_OPS_PASS", "dispatcher"),
        ]
        for uname, env_name, role in seeds:
            exists = c.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
            if not exists:
                c.execute(
                    "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                    (uname, hash_pw(_seed_password(env_name, uname)), role, now_m()),
                )
            elif RESET_SEED_PASSWORDS and os.getenv(env_name):
                c.execute("UPDATE users SET password_hash = ? WHERE username = ?", (hash_pw(os.environ[env_name]), uname))


init_db()


def get_current_user(request: Request, authorization: Optional[str] = Header(default=None)) -> dict:
    token = request.cookies.get("arkanos_energy_session")
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    sess = SESSIONS.get(token) if token else None
    if not sess:
        raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول أولاً")
    if sess["exp"] < time.time():
        SESSIONS.pop(token, None)
        raise HTTPException(status_code=401, detail="انتهت الجلسة")
    return {"id": sess["id"], "username": sess["username"], "role": sess["role"]}


def require_role(*allowed_roles: str):
    def _dep(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles:
            raise HTTPException(status_code=403, detail="غير مصرح لك بتنفيذ هذا الإجراء")
        return user
    return _dep


def _check_rate_limit(key: str):
    now = time.time()
    attempts = [t for t in LOGIN_ATTEMPTS.get(key, []) if now - t < LOGIN_WINDOW_SEC]
    LOGIN_ATTEMPTS[key] = attempts
    if len(attempts) >= MAX_LOGIN_ATTEMPTS:
        raise HTTPException(status_code=429, detail="محاولات كثيرة، حاول بعد بضع دقائق")


# ==========================================
# 2. نماذج البيانات (Pydantic)
# ==========================================
class LoginIn(BaseModel):
    username: str = Field(..., max_length=64)
    password: str = Field(..., max_length=128)


class SupplierIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    country: str = Field(..., min_length=2, max_length=60)
    supply_mode: SupplyMode = "VESSEL"
    chain_hops: int = Field(default=1, ge=1, le=10)
    pop_verified: bool = False
    contact_info: Optional[str] = Field(default="", max_length=300)


class DealIn(BaseModel):
    supplier_id: Optional[int] = None
    deal_type: DealType
    client_name: str = Field(..., min_length=2, max_length=120)
    client_phone: Optional[str] = Field(default="", max_length=40)
    product: str = Field(..., min_length=2, max_length=80)
    volume: float = Field(..., gt=0)
    unit_price: float = Field(..., gt=0)
    commission_or_margin: float = Field(..., ge=0)
    currency: Currency = "USD"
    delivery_location: str = Field(..., min_length=2, max_length=120)
    payment_method: PayMethod
    docs_stage: DocsStage = "LOI_PENDING"
    settlement_status: SettleStatus = "PENDING"
    paid_amount: float = Field(default=0.0, ge=0)
    override_margin: bool = False


class DealPatchIn(BaseModel):
    docs_stage: Optional[DocsStage] = None
    settlement_status: Optional[SettleStatus] = None
    paid_amount: Optional[float] = Field(default=None, ge=0)


class TruckIn(BaseModel):
    plate_number: str = Field(..., min_length=2, max_length=30)
    truck_type: str = Field(default="TANKER", max_length=30)
    operating_hours: float = Field(default=0, ge=0)
    service_interval_hours: float = Field(default=200, gt=10)


class TripIn(BaseModel):
    truck_plate: str = Field(..., min_length=2, max_length=30)
    driver_name: str = Field(..., min_length=2, max_length=80)
    route: str = Field(..., min_length=3, max_length=160)
    loaded_liters: float = Field(..., gt=0)
    hours_used: float = Field(default=0, ge=0)
    currency: Currency = "USD"
    freight_revenue: float = Field(..., gt=0)
    fuel_cost: float = Field(default=0, ge=0)
    driver_allowance: float = Field(default=0, ge=0)
    maintenance_reserve: Optional[float] = Field(default=None, ge=0)
    payment_collected: float = Field(default=0, ge=0)


class DeliverTripIn(BaseModel):
    delivered_liters: Optional[float] = Field(default=None, ge=0)
    payment_collected: Optional[float] = Field(default=None, ge=0)


class MaintIn(BaseModel):
    truck_plate: str = Field(..., min_length=2, max_length=30)
    service_type: ServiceType = "OIL_CHANGE"
    cost: float = Field(..., gt=0)
    currency: Currency = "USD"
    hours_at_service: float = Field(default=0, ge=0)


class HoldingTransferIn(BaseModel):
    amount: float = Field(..., gt=0)
    currency: Currency = "USD"
    allocation_target: AllocTarget = "GOLD_RESERVE"
    notes: Optional[str] = Field(default="", max_length=300)


class WhatsAppIn(BaseModel):
    from_number: str = Field(default="Unknown", alias="from", max_length=40)
    body: str = Field(..., max_length=2000)


# ==========================================
# 3. قواعد التأهيل والواتساب
# ==========================================
def qualify_deal(deal: DealIn) -> tuple[int, str]:
    valid_pay = {"LC", "SBLC", "UAE_BANK", "KSA_BANK", "CASH_ON_DELIVERY"}
    if deal.payment_method not in valid_pay:
        return 0, "REJECTED (آلية دفع غير موثقة)"
    if deal.deal_type == "B2B_VESSEL" and deal.volume < 5000:
        return 0, "REJECTED (أقل حمولة باخرة 5,000 طن)"
    if deal.deal_type in {"B2C_TRUCK", "B2C_DRUM"} and deal.volume < 10000:
        return 0, "REJECTED (أقل كمية 10,000 لتر)"
    return 1, "QUALIFIED (مؤهل للتنفيذ)"


def wa_bot(msg: str) -> tuple[str, str]:
    t = msg.lower()
    if any(k in t for k in ["باخرة", "طن", "cif", "fob", "en590"]):
        return "VESSEL", (
            "أهلاً بك في ARKANOS ENERGY (فرع أركانوس القابضة).\n"
            "لشحنات البواخر (بورتسودان)، يرجى إرسال:\n"
            "1. الكمية المطلوبة (الحد الأدنى 5,000 طن).\n"
            "2. آلية الدفع (LC / SBLC أو حساب بنكي خليجي).\n"
            "3. خطاب طلب الشراء المبدئي (LOI)."
        )
    if any(k in t for k in ["نقل", "صهريج", "شاحنة", "برميل", "جازولين", "بورتسودان"]):
        return "TRANSPORT", (
            "أهلاً بك في أسطول ARKANOS ENERGY.\n"
            "لتسعير النقل أو التوريد المحلي، يرجى إرسال:\n"
            "1. نقطة التحميل والوجهة.\n"
            "2. الكمية باللترات أو عدد الصهاريج/البراميل.\n"
            "3. آلية السداد."
        )
    return "OTHER", "مرحباً بك في ARKANOS ENERGY. أرسل (باخرة) للكميات الكبيرة أو (نقل) للشاحنات والتوزيع."


def csv_safe(v):
    """يمنع حقن الصيغ في Excel."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


# ==========================================
# 4. نقاط الاتصال البرمجية (API)
# ==========================================
class ChangePwIn(BaseModel):
    old_password: str = Field(..., max_length=128)
    new_password: str = Field(..., min_length=10, max_length=128)


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # حماية CSRF: كل طلب يغيّر بيانات يتطلب ترويسة مخصصة لا تستطيع المواقع الأخرى إرسالها
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not request.url.path.startswith("/webhook/"):
        if request.headers.get("x-requested-with") != "arkanos":
            return JSONResponse(status_code=403, content={"detail": "طلب غير مصرح (CSRF)"})
    resp = await call_next(request)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    return resp


@app.post("/api/auth/login")
def login(req: LoginIn, request: Request, response: Response):
    uname = req.username.strip()
    ip = client_ip(request)
    key = f"{ip}|{uname.lower()}"
    _check_rate_limit(key)
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
    if not row or not verify_pw(req.password, row["password_hash"]):
        LOGIN_ATTEMPTS.setdefault(key, []).append(time.time())
        with db() as conn:
            log_audit(conn, uname[:64], "LOGIN_FAILED", "user", uname[:64], {"ip": ip})
        raise HTTPException(status_code=401, detail="بيانات الدخول غير صحيحة")
    LOGIN_ATTEMPTS.pop(key, None)
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"id": row["id"], "username": row["username"], "role": row["role"], "exp": time.time() + SESSION_TTL}
    response.set_cookie(
        "arkanos_energy_session", token, httponly=True, samesite="strict",
        secure=COOKIE_SECURE, max_age=SESSION_TTL,
    )
    return {"username": row["username"], "role": row["role"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    tok = request.cookies.get("arkanos_energy_session")
    if tok:
        SESSIONS.pop(tok, None)
    response.delete_cookie("arkanos_energy_session")
    return {"message": "تم تسجيل الخروج"}


@app.get("/api/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


@app.post("/api/auth/change-password")
def change_password(req: ChangePwIn, request: Request, user: dict = Depends(get_current_user)):
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_pw(req.old_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="كلمة المرور الحالية غير صحيحة")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_pw(req.new_password), user["id"]))
        log_audit(conn, user["username"], "CHANGE_PASSWORD", "user", user["id"], {})
    cur = request.cookies.get("arkanos_energy_session")
    for tok in [t for t, sess in SESSIONS.items() if sess["id"] == user["id"] and t != cur]:
        SESSIONS.pop(tok, None)
    return {"message": "تم تغيير كلمة المرور وإنهاء الجلسات الأخرى"}


@app.post("/api/system/backup")
def backup_db(user: dict = Depends(require_role("holding_ceo"))):
    file_path = create_db_backup()
    with db() as conn:
        log_audit(conn, user["username"], "BACKUP_DB", "system", "db", {"file": file_path})
    return {"message": "تم إنشاء نسخة احتياطية", "file": file_path}


@app.post("/api/suppliers")
def add_supplier(sup: SupplierIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    with db() as conn:
        c = conn.execute(
            "INSERT INTO suppliers (name, country, supply_mode, chain_hops, pop_verified, contact_info, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sup.name.strip(), sup.country.strip(), sup.supply_mode, sup.chain_hops, 1 if sup.pop_verified else 0, sup.contact_info or "", now_m()),
        )
        sid = c.lastrowid
        log_audit(conn, user["username"], "CREATE_SUPPLIER", "supplier", sid, {"name": sup.name, "hops": sup.chain_hops})
    return {"id": sid, "message": "تم تسجيل المورد"}


@app.post("/api/deals")
async def add_deal(deal: DealIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    if deal.commission_or_margin < MARGIN_FLOORS[deal.deal_type] and not (deal.override_margin and user["role"] == "holding_ceo"):
        raise HTTPException(
            status_code=400,
            detail=f"الهامش ({deal.commission_or_margin}) أقل من الحد الأدنى المعتمد ({MARGIN_FLOORS[deal.deal_type]})؛ يلزم اعتماد المدير التنفيذي",
        )
    is_qual, status_msg = qualify_deal(deal)
    with db() as conn:
        if deal.supplier_id is not None and not conn.execute("SELECT id FROM suppliers WHERE id = ?", (deal.supplier_id,)).fetchone():
            raise HTTPException(status_code=400, detail="المورد المحدد غير موجود")
        c = conn.execute(
            """INSERT INTO deals (
                supplier_id, deal_type, client_name, client_phone, product, volume, unit_price,
                commission_or_margin, currency, delivery_location, payment_method, docs_stage,
                settlement_status, paid_amount, is_qualified, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                deal.supplier_id, deal.deal_type, deal.client_name.strip(), deal.client_phone or "",
                deal.product.strip(), deal.volume, deal.unit_price, deal.commission_or_margin,
                deal.currency, deal.delivery_location.strip(), deal.payment_method, deal.docs_stage,
                deal.settlement_status, deal.paid_amount, is_qual, status_msg, now_m(),
            ),
        )
        did = c.lastrowid
        log_audit(conn, user["username"], "CREATE_DEAL", "deal", did,
                  {"client": deal.client_name, "qualified": bool(is_qual), "override": deal.override_margin})

    if is_qual == 1:
        await notify_ntfy(
            "صفقة مؤهلة - ARKANOS ENERGY",
            f"العميل: {deal.client_name} | {deal.product} | الكمية: {deal.volume} | الهامش المتوقع: {round(deal.volume * deal.commission_or_margin, 2)} {deal.currency}",
        )
    return {"id": did, "qualified": bool(is_qual), "status": status_msg, "message": "تم تسجيل الصفقة"}


@app.patch("/api/deals/{deal_id}")
def patch_deal(deal_id: int, upd: DealPatchIn, user: dict = Depends(require_role("holding_ceo", "broker"))):
    with db() as conn:
        row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الصفقة غير موجودة")
        new_docs = upd.docs_stage if upd.docs_stage is not None else row["docs_stage"]
        new_settle = upd.settlement_status if upd.settlement_status is not None else row["settlement_status"]
        new_paid = upd.paid_amount if upd.paid_amount is not None else row["paid_amount"]
        conn.execute(
            "UPDATE deals SET docs_stage = ?, settlement_status = ?, paid_amount = ? WHERE id = ?",
            (new_docs, new_settle, new_paid, deal_id),
        )
        log_audit(conn, user["username"], "UPDATE_DEAL", "deal", deal_id,
                  {"from_docs": row["docs_stage"], "to_docs": new_docs, "from_paid": row["paid_amount"], "to_paid": new_paid})
    return {"message": "تم تحديث الصفقة وتوثيق التعديل"}


@app.post("/api/trucks")
def add_truck(truck: TruckIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = truck.plate_number.strip()
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO trucks (plate_number, truck_type, operating_hours, last_service_hours, service_interval_hours, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (plate, truck.truck_type, truck.operating_hours, truck.operating_hours, truck.service_interval_hours, now_m()),
            )
            log_audit(conn, user["username"], "CREATE_TRUCK", "truck", plate, {"type": truck.truck_type})
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="رقم اللوحة مسجل مسبقاً")
    return {"message": "تم إضافة الشاحنة"}


@app.post("/api/trips")
def add_trip(trip: TripIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = trip.truck_plate.strip()
    reserve = round(trip.freight_revenue * 0.25, 2) if trip.maintenance_reserve is None else trip.maintenance_reserve
    net_profit = round(trip.freight_revenue - (trip.fuel_cost + trip.driver_allowance + reserve), 2)
    with db() as conn:
        if not conn.execute("SELECT id FROM trucks WHERE plate_number = ?", (plate,)).fetchone():
            raise HTTPException(status_code=400, detail="الشاحنة غير مسجلة؛ أضفها أولاً")
        c = conn.execute(
            """INSERT INTO trips (
                truck_plate, driver_name, route, loaded_liters, hours_used, currency,
                freight_revenue, fuel_cost, driver_allowance, maintenance_reserve,
                net_profit, payment_collected, trip_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'IN_TRANSIT', ?)""",
            (plate, trip.driver_name.strip(), trip.route.strip(), trip.loaded_liters, trip.hours_used,
             trip.currency, trip.freight_revenue, trip.fuel_cost, trip.driver_allowance, reserve,
             net_profit, trip.payment_collected, now_m()),
        )
        tid = c.lastrowid
        log_audit(conn, user["username"], "CREATE_TRIP", "trip", tid, {"plate": plate, "route": trip.route, "net_profit": net_profit})
    return {"id": tid, "net_profit": net_profit, "maintenance_reserve": reserve, "message": "تم تسجيل الرحلة"}


@app.post("/api/trips/{trip_id}/deliver")
def deliver_trip(trip_id: int, req: DeliverTripIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    with db() as conn:
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
        if row["trip_status"] != "IN_TRANSIT":
            raise HTTPException(status_code=400, detail="الرحلة ليست قيد التنفيذ (مُسلّمة أو ملغاة)")
        delivered = row["loaded_liters"] if req.delivered_liters is None else req.delivered_liters
        if delivered > row["loaded_liters"]:
            raise HTTPException(status_code=400, detail="اللترات المُسلّمة أكبر من المحمّلة")
        loss_liters = round(row["loaded_liters"] - delivered, 2)
        loss_pct = round((loss_liters / row["loaded_liters"]) * 100.0, 2)
        collected = row["payment_collected"] if req.payment_collected is None else req.payment_collected
        conn.execute(
            "UPDATE trips SET trip_status = 'DELIVERED', delivered_liters = ?, loss_liters = ?, loss_pct = ?, payment_collected = ? WHERE id = ?",
            (delivered, loss_liters, loss_pct, collected, trip_id),
        )
        if row["hours_used"] > 0:
            conn.execute("UPDATE trucks SET operating_hours = operating_hours + ? WHERE plate_number = ?", (row["hours_used"], row["truck_plate"]))
        exceeds = loss_pct > LOSS_TOLERANCE_PCT
        log_audit(conn, user["username"], "DELIVER_TRIP", "trip", trip_id,
                  {"loaded": row["loaded_liters"], "delivered": delivered, "loss_pct": loss_pct, "exceeds_tolerance": exceeds})
    return {"message": "تم تأكيد التسليم واحتساب الفاقد", "loss_liters": loss_liters, "loss_pct": loss_pct, "exceeds_tolerance": exceeds}


@app.post("/api/trips/{trip_id}/cancel")
def cancel_trip(trip_id: int, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    with db() as conn:
        row = conn.execute("SELECT trip_status FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
        if row["trip_status"] != "IN_TRANSIT":
            raise HTTPException(status_code=400, detail="يمكن إلغاء الرحلات قيد التنفيذ فقط")
        conn.execute("UPDATE trips SET trip_status = 'CANCELLED' WHERE id = ?", (trip_id,))
        log_audit(conn, user["username"], "CANCEL_TRIP", "trip", trip_id, {})
    return {"message": "تم إلغاء الرحلة"}


@app.post("/api/maintenance")
def add_maintenance(m: MaintIn, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    plate = m.truck_plate.strip()
    with db() as conn:
        if not conn.execute("SELECT id FROM trucks WHERE plate_number = ?", (plate,)).fetchone():
            raise HTTPException(status_code=400, detail="الشاحنة غير مسجلة")
        c = conn.execute(
            "INSERT INTO maintenance_logs (truck_plate, service_type, cost, currency, hours_at_service, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (plate, m.service_type, m.cost, m.currency, m.hours_at_service, now_m()),
        )
        mid = c.lastrowid
        if m.service_type == "OIL_CHANGE" and m.hours_at_service > 0:
            conn.execute(
                "UPDATE trucks SET last_service_hours = ?, operating_hours = MAX(operating_hours, ?) WHERE plate_number = ?",
                (m.hours_at_service, m.hours_at_service, plate),
            )
        log_audit(conn, user["username"], "CREATE_MAINTENANCE", "maintenance", mid, {"plate": plate, "cost": m.cost})
    return {"message": "تم تسجيل الصيانة"}


@app.post("/api/holding/transfer")
def transfer_holding(tr: HoldingTransferIn, user: dict = Depends(require_role("holding_ceo"))):
    with db() as conn:
        c = conn.execute(
            "INSERT INTO holding_transfers (division_name, amount, currency, allocation_target, notes, created_at) VALUES ('ARKANOS ENERGY', ?, ?, ?, ?, ?)",
            (tr.amount, tr.currency, tr.allocation_target, tr.notes or "", now_m()),
        )
        log_audit(conn, user["username"], "HOLDING_TRANSFER", "holding_transfer", c.lastrowid,
                  {"amount": tr.amount, "target": tr.allocation_target})
    return {"message": "تم تسجيل التحويل إلى خزينة ARKANOS HOLDING"}


@app.post("/webhook/whatsapp")
async def whatsapp_webhook(payload: WhatsAppIn, x_webhook_secret: Optional[str] = Header(default=None)):
    if not WEBHOOK_SECRET or not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403, detail="غير مصرح")
    intent, reply = wa_bot(payload.body)
    with db() as conn:
        conn.execute(
            "INSERT INTO whatsapp_leads (sender, intent, message_body, auto_reply, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.from_number, intent, payload.body, reply, now_m()),
        )
    if intent in {"VESSEL", "TRANSPORT"}:
        await notify_ntfy(f"واتساب ({intent}) - ARKANOS ENERGY", f"من: {payload.from_number}\n{payload.body[:200]}")
    return {"to": payload.from_number, "intent": intent, "reply": reply}


class FxIn(BaseModel):
    currency: Currency
    per_usd: float = Field(..., gt=0)


def load_rates(conn) -> dict:
    return {r[0]: r[1] for r in conn.execute("SELECT currency, per_usd FROM fx_rates").fetchall()}


def convert(amount: float, src: str, dst: str, rates: dict):
    if src not in rates or dst not in rates:
        return None
    return amount / rates[src] * rates[dst]


def total_in(m: dict, dst: str, rates: dict) -> dict:
    total, missing = 0.0, []
    for cur, v in m.items():
        x = convert(v, cur, dst, rates)
        if x is None:
            missing.append(cur)
        else:
            total += x
    return {"total": round(total, 2), "currency": dst, "missing": missing}


@app.get("/api/fx")
def get_fx(user: dict = Depends(get_current_user)):
    with db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM fx_rates ORDER BY currency").fetchall()]
    return {"rates": rows}


@app.post("/api/fx")
def set_fx(fx: FxIn, user: dict = Depends(require_role("holding_ceo"))):
    if fx.currency == "USD":
        raise HTTPException(status_code=400, detail="الدولار هو العملة المرجعية (السعر ثابت = 1)")
    with db() as conn:
        old = conn.execute("SELECT per_usd FROM fx_rates WHERE currency = ?", (fx.currency,)).fetchone()
        conn.execute(
            "INSERT INTO fx_rates (currency, per_usd, updated_at, updated_by) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(currency) DO UPDATE SET per_usd = excluded.per_usd, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (fx.currency, fx.per_usd, now_m(), user["username"]),
        )
        log_audit(conn, user["username"], "SET_FX", "fx", fx.currency, {"from": old[0] if old else None, "to": fx.per_usd})
    return {"message": "تم تحديث سعر الصرف"}


TRIP_FINANCIAL_FIELDS = ("freight_revenue", "fuel_cost", "driver_allowance", "maintenance_reserve", "net_profit", "payment_collected")


@app.get("/api/dashboard-data")
def dashboard_data(display: Currency = "USD", user: dict = Depends(get_current_user)):
    role = user["role"]
    is_ceo, is_broker, is_ops = role == "holding_ceo", role == "broker", role == "dispatcher"

    with db() as conn:
        def q(sql, *args):
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

        def cur_map(sql):
            return {r[0]: round(r[1] or 0, 2) for r in conn.execute(sql).fetchall()}

        deals = q("SELECT * FROM deals ORDER BY id DESC LIMIT ?", PAGE_LIMIT) if not is_ops else []
        trips = q("SELECT * FROM trips ORDER BY id DESC LIMIT ?", PAGE_LIMIT)
        suppliers = q("SELECT * FROM suppliers ORDER BY id DESC LIMIT ?", PAGE_LIMIT) if not is_ops else []
        trucks = q("SELECT * FROM trucks ORDER BY id DESC") if not is_broker else []
        transfers = q("SELECT * FROM holding_transfers ORDER BY id DESC LIMIT 50") if is_ceo else []
        audits = q("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 40") if is_ceo else []
        leads = q("SELECT * FROM whatsapp_leads ORDER BY id DESC LIMIT 25") if not is_ops else []

        live_trips = "trip_status != 'CANCELLED'"
        live_deals = "docs_stage != 'CANCELLED'"
        profit = cur_map(f"SELECT currency, SUM(net_profit) FROM trips WHERE {live_trips} GROUP BY currency")
        reserve = cur_map(f"SELECT currency, SUM(maintenance_reserve) FROM trips WHERE {live_trips} GROUP BY currency")
        maint = cur_map("SELECT currency, SUM(cost) FROM maintenance_logs GROUP BY currency")
        trip_col = cur_map(f"SELECT currency, SUM(payment_collected) FROM trips WHERE {live_trips} GROUP BY currency")
        deal_paid = cur_map(f"SELECT currency, SUM(paid_amount) FROM deals WHERE {live_deals} GROUP BY currency")
        comm = cur_map(f"SELECT currency, SUM(volume * commission_or_margin) FROM deals WHERE is_qualified = 1 AND {live_deals} GROUP BY currency")
        moved = cur_map("SELECT currency, SUM(amount) FROM holding_transfers GROUP BY currency")
        qual_count = conn.execute(f"SELECT COUNT(*) FROM deals WHERE is_qualified = 1 AND {live_deals}").fetchone()[0]
        active_count = conn.execute("SELECT COUNT(*) FROM trips WHERE trip_status = 'IN_TRANSIT'").fetchone()[0]
        rates = load_rates(conn)
        rate_rows = q("SELECT * FROM fx_rates ORDER BY currency")

        res_pc: dict = {}
        for r in conn.execute(f"SELECT truck_plate, currency, SUM(maintenance_reserve) FROM trips WHERE {live_trips} GROUP BY truck_plate, currency").fetchall():
            res_pc[(r[0], r[1])] = r[2] or 0
        for r in conn.execute("SELECT truck_plate, currency, SUM(cost) FROM maintenance_logs GROUP BY truck_plate, currency").fetchall():
            res_pc[(r[0], r[1])] = res_pc.get((r[0], r[1]), 0) - (r[2] or 0)

    for t in trucks:
        since = max(0.0, t["operating_hours"] - t["last_service_hours"])
        t["hours_since_service"] = round(since, 1)
        t["service_due"] = since >= t["service_interval_hours"]
        t["reserve_balance"] = {c: round(v, 2) for (p, c), v in res_pc.items() if p == t["plate_number"]}

    def merge(*maps, sign=1):
        out: dict = {}
        for i, m in enumerate(maps):
            for c, v in m.items():
                out[c] = round(out.get(c, 0) + (v if i == 0 else sign * v), 2)
        return out

    collected = merge(trip_col, deal_paid)
    reserve_balance = merge(reserve, maint, sign=-1)

    if is_broker:
        trips = [{k: v for k, v in t.items() if k not in TRIP_FINANCIAL_FIELDS} for t in trips]

    result = {
        "user": user,
        "loss_tolerance_pct": LOSS_TOLERANCE_PCT,
        "kpis": {
            "total_trip_profit": profit if (is_ceo or is_ops) else None,
            "expected_commission": comm if (is_ceo or is_broker) else None,
            "qualified_deals": qual_count if not is_ops else None,
            "active_trucks": active_count,
            "reserve_balance": reserve_balance if (is_ceo or is_ops) else None,
            "transferred_to_holding": moved if is_ceo else None,
            "collected_total": collected if is_ceo else None,
        },
        "deals": deals,
        "trips": trips,
        "suppliers": suppliers,
        "trucks": trucks,
        "holding_transfers": transfers,
        "audit_logs": audits,
        "whatsapp_leads": leads,
    }
    result["display"] = display
    result["rates"] = rates
    result["rate_rows"] = rate_rows if is_ceo else []
    result["kpis_total"] = {k: total_in(v, display, rates) for k, v in result["kpis"].items() if isinstance(v, dict)}
    return result


@app.get("/api/export/{report}.csv")
def export_csv(report: str, user: dict = Depends(get_current_user)):
    role = user["role"]
    if report == "trips" and role in {"holding_ceo", "dispatcher"}:
        sql = "SELECT * FROM trips ORDER BY id DESC"
    elif report == "deals" and role in {"holding_ceo", "broker"}:
        sql = "SELECT * FROM deals ORDER BY id DESC"
    elif report == "audit" and role == "holding_ceo":
        sql = "SELECT * FROM audit_logs ORDER BY id DESC"
    else:
        raise HTTPException(status_code=403, detail="غير مصرح أو نوع التقرير غير صحيح")
    with db() as conn:
        rows = [dict(r) for r in conn.execute(sql).fetchall()]

    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows([{k: csv_safe(v) for k, v in r.items()} for r in rows])
    else:
        buf.write("no_data\n")
    return StreamingResponse(
        iter(["\ufeff" + buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=arkanos_{report}.csv"},
    )


DOC_CSS = ("body{font-family:Tahoma,sans-serif;padding:30px;color:#111}"
           ".hdr{border-bottom:3px solid #d97706;padding-bottom:10px;margin-bottom:20px}"
           "table{width:100%;border-collapse:collapse}td,th{border:1px solid #ccc;padding:10px;text-align:right}")


@app.get("/api/docs/waybill/{trip_id}", response_class=HTMLResponse)
def waybill_doc(trip_id: int, user: dict = Depends(require_role("holding_ceo", "dispatcher"))):
    with db() as conn:
        t = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if not t:
        raise HTTPException(status_code=404, detail="الرحلة غير موجودة")
    delivered = esc(t["delivered_liters"]) if t["delivered_liters"] is not None else "قيد التنفيذ"
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>بوليصة نقل #{esc(t['id'])}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — بوليصة شحن وتسليم (#WB-{esc(t['id'])})</h2><div>{esc(APP_SUBTITLE)}</div></div>
<table><tr><th>الشاحنة</th><td>{esc(t['truck_plate'])}</td><th>السائق</th><td>{esc(t['driver_name'])}</td></tr>
<tr><th>المسار</th><td>{esc(t['route'])}</td><th>الحالة</th><td>{esc(t['trip_status'])}</td></tr>
<tr><th>اللترات المحمّلة</th><td>{esc(t['loaded_liters'])}</td><th>اللترات المُسلّمة</th><td>{delivered}</td></tr>
<tr><th>الفاقد (لتر / %)</th><td>{esc(t['loss_liters'])} لتر ({esc(t['loss_pct'])}%)</td><th>النولون</th><td>{esc(t['freight_revenue'])} {esc(t['currency'])}</td></tr></table>
<p style="margin-top:30px;">توقيع التشغيل: _______________________ &nbsp;&nbsp;&nbsp; توقيع المستلم: _______________________</p>
<script>window.print();</script></body></html>"""


@app.get("/api/docs/fco/{deal_id}", response_class=HTMLResponse)
def fco_doc(deal_id: int, user: dict = Depends(require_role("holding_ceo", "broker"))):
    with db() as conn:
        d = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
    if not d:
        raise HTTPException(status_code=404, detail="الصفقة غير موجودة")
    total_val = round(d["volume"] * d["unit_price"], 2)
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8"><title>عرض سعر رسمي FCO #{esc(d['id'])}</title>
<style>{DOC_CSS}</style></head>
<body><div class="hdr"><h2>{esc(APP_TITLE)} — عرض سعر رسمي FCO (#FCO-{esc(d['id'])})</h2><div>{esc(APP_SUBTITLE)}</div></div>
<table><tr><th>العميل</th><td>{esc(d['client_name'])}</td><th>المنتج</th><td>{esc(d['product'])}</td></tr>
<tr><th>الكمية</th><td>{esc(d['volume'])}</td><th>سعر الوحدة</th><td>{esc(d['unit_price'])} {esc(d['currency'])}</td></tr>
<tr><th>الإجمالي التقديري</th><td>{esc(total_val)} {esc(d['currency'])}</td><th>التسليم</th><td>{esc(d['delivery_location'])}</td></tr>
<tr><th>آلية الدفع</th><td>{esc(d['payment_method'])}</td><th>حالة التأهيل</th><td>{esc(d['status'])}</td></tr></table>
<p style="margin-top:25px;font-size:13px;color:#444;">يخضع التنفيذ الفعلي لتأكيد الوثائق المعتمدة (LOI / POP / اتفاقية الدفع) وفق إجراءات {esc(APP_TITLE)}.</p>
<script>window.print();</script></body></html>"""


# ==========================================
# 5. واجهة التحكم (Web UI)
# ==========================================
UI_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ARKANOS ENERGY OS v4.3</title>
  <style>
    :root { --bg:#090f1c; --card:#111b2e; --card2:#18253f; --accent:#f59e0b; --text:#f8fafc; --muted:#94a3b8; --green:#10b981; --red:#ef4444; --border:#253554; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:'Segoe UI',Tahoma,sans-serif; background:var(--bg); color:var(--text); padding:18px; }
    .top { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; border-bottom:2px solid var(--accent); padding-bottom:12px; margin-bottom:18px; }
    .top h1 { margin:0; color:var(--accent); font-size:20px; }
    .bar { display:flex; flex-wrap:wrap; gap:8px; }
    .btn { background:var(--accent); color:#090d16; font-weight:700; border:none; padding:8px 13px; border-radius:7px; cursor:pointer; font-size:12.5px; }
    .btn-sec { background:var(--card2); color:var(--text); border:1px solid var(--border); }
    .kpis { display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:10px; margin-bottom:18px; }
    .kpi { background:var(--card); border:1px solid var(--border); border-right:4px solid var(--accent); border-radius:8px; padding:12px; }
    .kpi .l { font-size:11.5px; color:var(--muted); margin-bottom:5px; }
    .kpi .v { font-size:20px; font-weight:700; }
    .g2 { display:grid; grid-template-columns:repeat(auto-fit, minmax(350px, 1fr)); gap:14px; margin-bottom:16px; }
    .pnl { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:15px; margin-bottom:16px; overflow-x:auto; }
    .pnl h2 { margin:0 0 10px 0; font-size:15px; color:var(--accent); border-bottom:1px solid var(--border); padding-bottom:7px; }
    .r2 { display:grid; grid-template-columns:1fr 1fr; gap:9px; }
    .fg { margin-bottom:9px; }
    label { display:block; font-size:12px; color:#cbd5e1; margin-bottom:3px; }
    input, select { width:100%; padding:7px 9px; border-radius:6px; border:1px solid #334155; background:var(--bg); color:var(--text); font-size:12.5px; }
    table { width:100%; border-collapse:collapse; font-size:12px; margin-top:6px; }
    th, td { padding:8px 7px; text-align:right; border-bottom:1px solid var(--border); }
    th { color:var(--accent); }
    .ok { background:rgba(16,185,129,0.18); color:var(--green); padding:2px 6px; border-radius:4px; }
    .no { background:rgba(239,68,68,0.18); color:var(--red); padding:2px 6px; border-radius:4px; }
    #login_box { max-width:370px; margin:70px auto; background:var(--card); border:1px solid var(--border); border-radius:12px; padding:22px; }
    #toast { position:fixed; bottom:16px; left:16px; background:#1e293b; border:1px solid var(--accent); padding:10px 14px; border-radius:8px; display:none; z-index:99; font-size:12.5px; }
    .hidden { display:none !important; }
  </style>
</head>
<body>
  <div id="toast"></div>

  <div id="login_box">
    <h2 style="color:var(--accent);margin-top:0;">ARKANOS ENERGY — دخول</h2>
    <div style="font-size:12px;color:var(--muted);margin-bottom:12px;">A Subsidiary of ARKANOS HOLDING</div>
    <div class="fg"><label>اسم المستخدم</label><input id="u_in" autocomplete="username" /></div>
    <div class="fg"><label>كلمة المرور</label><input id="p_in" type="password" autocomplete="current-password" placeholder="كلمة المرور" /></div>
    <button class="btn" style="width:100%;" onclick="login()">دخول</button>
  </div>

  <div id="app" class="hidden">
    <div class="top">
      <div>
        <h1>ARKANOS ENERGY OS</h1>
        <small id="role_badge" style="color:var(--muted);"></small>
      </div>
      <div class="bar">
        <button class="btn btn-sec" id="btn_trips_csv" onclick="dl('trips')">CSV الرحلات</button>
        <button class="btn btn-sec" id="btn_deals_csv" onclick="dl('deals')">CSV الصفقات</button>
        <button class="btn btn-sec" id="btn_audit_csv" onclick="dl('audit')">CSV التدقيق</button>
        <button class="btn btn-sec" id="btn_backup" onclick="backup()">نسخة احتياطية</button>
        <select id="display_cur" onchange="refresh()" style="width:auto;padding:7px 9px;" title="عملة العرض"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select>
        <button class="btn btn-sec" onclick="changePassword()">تغيير كلمة المرور</button>
        <button class="btn btn-sec" onclick="logout()">خروج</button>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="l">صافي أرباح النقل</div><div class="v" id="k_profit">-</div></div>
      <div class="kpi"><div class="l">هوامش الصفقات المؤهلة</div><div class="v" id="k_comm">-</div></div>
      <div class="kpi"><div class="l">الصفقات المؤهلة</div><div class="v" id="k_qual">-</div></div>
      <div class="kpi"><div class="l">شاحنات في الطريق</div><div class="v" id="k_active">-</div></div>
      <div class="kpi"><div class="l">رصيد احتياطي الصيانة</div><div class="v" id="k_res">-</div></div>
      <div class="kpi"><div class="l">المحول للقابضة</div><div class="v" id="k_hold">-</div></div>
    </div>

    <div class="g2">
      <div class="pnl" id="pnl_trip">
        <h2>تسجيل رحلة نقل</h2>
        <div class="r2">
          <div class="fg"><label>لوحة الشاحنة</label><input id="t_plate" placeholder="خ 4521" /></div>
          <div class="fg"><label>السائق</label><input id="t_driver" placeholder="اسم السائق" /></div>
        </div>
        <div class="fg"><label>المسار</label><input id="t_route" placeholder="بورتسودان -> عطبرة" /></div>
        <div class="r2">
          <div class="fg"><label>اللترات المحمّلة</label><input id="t_lit" type="number" value="36000" /></div>
          <div class="fg"><label>ساعات الرحلة</label><input id="t_hrs" type="number" step="0.5" value="18" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>العملة</label><select id="t_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
          <div class="fg"><label>النولون</label><input id="t_rev" type="number" step="0.01" value="2500" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>تكلفة الوقود</label><input id="t_fuel" type="number" step="0.01" value="450" /></div>
          <div class="fg"><label>نثريات السائق</label><input id="t_alw" type="number" step="0.01" value="200" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>مخصص صيانة (فارغ = 25%)</label><input id="t_m" type="number" step="0.01" placeholder="تلقائي 25%" /></div>
          <div class="fg"><label>المحصّل</label><input id="t_col" type="number" step="0.01" value="0" /></div>
        </div>
        <button class="btn" style="width:100%;" onclick="addTrip()">حفظ الرحلة</button>
      </div>

      <div class="pnl" id="pnl_deal">
        <h2>تسجيل وتأهيل صفقة</h2>
        <div class="r2">
          <div class="fg"><label>النوع</label><select id="d_type"><option value="B2C_TRUCK">صهاريج B2C</option><option value="B2C_DRUM">براميل/زيوت B2C</option><option value="B2B_VESSEL">باخرة B2B</option></select></div>
          <div class="fg"><label>العميل</label><input id="d_cli" placeholder="شركة تعدين / مستورد" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>المنتج</label><input id="d_prd" value="Diesel EN590" /></div>
          <div class="fg"><label>الكمية</label><input id="d_vol" type="number" step="0.01" value="36000" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>سعر الوحدة</label><input id="d_prc" type="number" step="0.01" value="0.95" /></div>
          <div class="fg"><label>العمولة/الهامش للوحدة</label><input id="d_mrg" type="number" step="0.01" value="0.08" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>العملة</label><select id="d_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
          <div class="fg"><label>التسليم</label><input id="d_loc" value="بورتسودان" /></div>
        </div>
        <div class="r2">
          <div class="fg"><label>الدفع</label><select id="d_pay"><option value="CASH_ON_DELIVERY">نقدي/تحويل عند التسليم</option><option value="UAE_BANK">بنك الإمارات</option><option value="KSA_BANK">بنك السعودية</option><option value="LC">LC</option><option value="SBLC">SBLC</option><option value="UNVERIFIED">غير مؤكد</option></select></div>
          <div class="fg"><label><input type="checkbox" id="d_ovr" style="width:auto;" /> تجاوز الحد الأدنى للهامش (CEO)</label></div>
        </div>
        <div class="fg"><label>المورد (اختياري)</label><select id="d_sup"><option value="">بدون مورد</option></select></div>
        <button class="btn" style="width:100%;" onclick="addDeal()">تسجيل الصفقة</button>
      </div>
    </div>

    <div class="g2">
      <div class="pnl" id="pnl_hold">
        <h2>تحويل الأرباح إلى ARKANOS HOLDING</h2>
        <div class="r2">
          <div class="fg"><label>المبلغ</label><input id="h_amt" type="number" step="0.01" value="1000" /></div>
          <div class="fg"><label>العملة</label><select id="h_cur"><option>USD</option><option>SAR</option><option>AED</option></select></div>
        </div>
        <div class="r2">
          <div class="fg"><label>الوجهة</label><select id="h_tgt"><option value="GOLD_RESERVE">احتياطي ذهب</option><option value="WORKING_CAPITAL">رأس مال عامل</option><option value="EXPANSION">توسع</option></select></div>
          <div class="fg"><label>ملاحظة</label><input id="h_not" placeholder="تسوية شهرية" /></div>
        </div>
        <button class="btn" style="width:100%;" onclick="addHoldingTransfer()">اعتماد التحويل للقابضة</button>
      </div>

      <div class="pnl" id="pnl_fleet_sup">
        <h2>إضافة شاحنة أو مورد</h2>
        <div class="r2">
          <div class="fg"><label>لوحة الشاحنة</label><input id="tk_p" placeholder="خ 9900" /></div>
          <div class="fg"><label>دورة الزيت (ساعات)</label><input id="tk_i" type="number" value="200" /></div>
        </div>
        <button class="btn btn-sec" id="btn_add_truck" style="width:100%;margin-bottom:10px;" onclick="addTruck()">إضافة شاحنة</button>
        <div class="r2">
          <div class="fg"><label>اسم المورد</label><input id="sp_n" placeholder="مورد معتمد" /></div>
          <div class="fg"><label>الدولة</label><input id="sp_c" placeholder="الإمارات / السعودية" /></div>
        </div>
        <button class="btn btn-sec" id="btn_add_sup" style="width:100%;" onclick="addSupplier()">إضافة مورد</button>
      </div>
    </div>

    <div class="g2">
      <div class="pnl" id="pnl_maint">
        <h2>تسجيل صيانة</h2>
        <div class="r2">
          <div class="fg"><label>لوحة الشاحنة</label><input id="m_plate" placeholder="خ 4521" /></div>
          <div class="fg"><label>النوع</label><select id="m_type"><option value="OIL_CHANGE">تغيير زيت</option><option value="TIRES">إطارات</option><option value="BRAKES">فرامل</option><option value="ENGINE">محرك</option><option value="OTHER">أخرى</option></select></div>
        </div>
        <div class="r2">
          <div class="fg"><label>التكلفة</label><input id="m_cost" type="number" step="0.01" /></div>
          <div class="fg"><label>العملة</label><select id="m_cur"><option>USD</option><option>SAR</option><option>AED</option><option>SDG</option></select></div>
        </div>
        <div class="fg"><label>ساعات التشغيل عند الصيانة (لتغيير الزيت)</label><input id="m_hrs" type="number" step="0.5" value="0" /></div>
        <button class="btn" style="width:100%;" onclick="addMaint()">حفظ الصيانة</button>
      </div>
      <div class="pnl" id="pnl_trucks">
        <h2>الأسطول وموعد الصيانة</h2>
        <table><thead><tr><th>اللوحة</th><th>ساعات منذ الصيانة</th><th>الدورة</th><th>الحالة</th><th>الاحتياطي</th></tr></thead><tbody id="tb_trucks"></tbody></table>
      </div>
    </div>

    <div class="g2">
      <div class="pnl" id="pnl_sup">
        <h2>الموردون</h2>
        <table><thead><tr><th>#</th><th>الاسم</th><th>الدولة</th><th>الوسطاء</th><th>POP</th></tr></thead><tbody id="tb_sup"></tbody></table>
      </div>
      <div class="pnl" id="pnl_leads">
        <h2>عملاء الواتساب</h2>
        <table><thead><tr><th>الوقت</th><th>المرسل</th><th>النوع</th><th>الرسالة</th></tr></thead><tbody id="tb_leads"></tbody></table>
      </div>
    </div>

    <div class="pnl" id="pnl_fx">
      <h2>أسعار الصرف (عدد الوحدات لكل 1 دولار)</h2>
      <div class="r2">
        <div class="fg"><label>العملة</label><select id="fx_cur"><option>SDG</option><option>SAR</option><option>AED</option></select></div>
        <div class="fg"><label>السعر مقابل 1 USD</label><input id="fx_val" type="number" step="0.0001" placeholder="مثال: ريال 3.75" /></div>
      </div>
      <button class="btn" style="width:100%;margin-bottom:8px;" onclick="setFx()">حفظ السعر</button>
      <table><thead><tr><th>العملة</th><th>لكل 1 USD</th><th>آخر تحديث</th><th>بواسطة</th></tr></thead><tbody id="tb_fx"></tbody></table>
    </div>

    <div class="pnl" id="pnl_transfers">
      <h2>التحويلات إلى القابضة</h2>
      <table><thead><tr><th>الوقت</th><th>المبلغ</th><th>الوجهة</th><th>ملاحظة</th></tr></thead><tbody id="tb_transfers"></tbody></table>
    </div>

    <div class="pnl">
      <h2>سجل الرحلات والفاقد</h2>
      <table><thead><tr><th>#</th><th>الشاحنة</th><th>السائق</th><th>المسار</th><th>محمّل</th><th>مُسلّم</th><th>الفاقد</th><th>صافي الربح</th><th>الحالة</th><th>إجراءات</th></tr></thead><tbody id="tb_trips"></tbody></table>
    </div>

    <div class="pnl" id="pnl_deals_tbl">
      <h2>سجل الصفقات</h2>
      <table><thead><tr><th>#</th><th>النوع</th><th>العميل</th><th>المنتج</th><th>الكمية</th><th>الهامش</th><th>الوثائق</th><th>الجدية</th><th>إجراءات</th></tr></thead><tbody id="tb_deals"></tbody></table>
    </div>

    <div class="pnl" id="pnl_audit">
      <h2>سجل التدقيق الرقابي (Audit Trail)</h2>
      <table><thead><tr><th>الوقت</th><th>المستخدم</th><th>الإجراء</th><th>الكيان</th><th>التفاصيل</th></tr></thead><tbody id="tb_audit"></tbody></table>
    </div>
  </div>

  <script>
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const $ = (id) => document.getElementById(id);
    let RATES = {};
    const conv = (amt, cur, to) => (RATES[cur] && RATES[to]) ? amt / RATES[cur] * RATES[to] : null;
    const eq = (amt, cur, to) => { if (cur === to) return ''; const v = conv(Number(amt), cur, to); return v === null ? ' <small>(لا يوجد سعر صرف)</small>' : ` <small style="color:var(--muted);">≈ ${v.toLocaleString(undefined, {maximumFractionDigits: 2})} ${to}</small>`; };
    const toast = (m) => { const e = $('toast'); e.innerText = m; e.style.display = 'block'; setTimeout(() => e.style.display = 'none', 3200); };

    async function req(url, opts={}) {
      const r = await fetch(url, { headers: {'Content-Type':'application/json', 'X-Requested-With':'arkanos', ...(opts.headers||{})}, ...opts });
      if (r.status === 401 && !url.includes('/auth/login')) {
        $('app').classList.add('hidden'); $('login_box').classList.remove('hidden'); throw new Error('انتهت الجلسة');
      }
      const d = await r.json();
      if (!r.ok) {
        const msg = Array.isArray(d.detail) ? 'بيانات غير صالحة: ' + d.detail.map(x => (x.loc||[]).slice(-1)[0]).join('، ') : d.detail;
        throw new Error(msg || 'خطأ');
      }
      return d;
    }
    async function login() {
      try {
        await req('/api/auth/login', { method:'POST', body: JSON.stringify({ username: $('u_in').value, password: $('p_in').value }) });
        $('p_in').value = '';
        $('login_box').classList.add('hidden'); $('app').classList.remove('hidden');
        refresh();
      } catch (e) { toast(e.message); }
    }
    async function logout() { await fetch('/api/auth/logout', { method:'POST', headers:{'X-Requested-With':'arkanos'} }); location.reload(); }
    async function backup() { try { const d = await req('/api/system/backup', { method:'POST' }); toast(d.message); } catch (e) { toast(e.message); } }
    function dl(type) { window.location.href = `/api/export/${type}.csv`; }
    const show = (id, on) => $(id).classList.toggle('hidden', !on);

    async function refresh() {
      const disp = $('display_cur').value;
      const d = await req('/api/dashboard-data?display=' + disp);
      RATES = d.rates;
      const role = d.user.role;
      const ceo = role === 'holding_ceo', broker = role === 'broker', ops = role === 'dispatcher';
      $('role_badge').innerText = `المستخدم: ${d.user.username} | الدور: ${role}`;
      show('pnl_hold', ceo); show('pnl_audit', ceo); show('btn_backup', ceo); show('btn_audit_csv', ceo);
      show('pnl_deal', !ops); show('pnl_deals_tbl', !ops); show('btn_deals_csv', !ops);
      show('pnl_trip', !broker); show('btn_trips_csv', !broker);
      show('btn_add_truck', !broker); show('btn_add_sup', !ops);

      const fmt = (v) => v === null || v === undefined ? 'مقيد' : (typeof v === 'object' ? (Object.entries(v).map(([c, n]) => Number(n).toLocaleString() + ' ' + c).join(' | ') || '0') : Number(v).toLocaleString());
      const fmtK = (key) => { const v = d.kpis[key]; if (v === null || v === undefined) return 'مقيد'; const t = d.kpis_total[key]; const parts = Object.entries(v).map(([c, n]) => esc(Number(n).toLocaleString() + ' ' + c)).join(' | '); const miss = t.missing.length ? ' ⚠ بلا سعر صرف: ' + esc(t.missing.join(',')) : ''; return `${esc(t.total.toLocaleString())} ${esc(t.currency)}<br><small style="color:var(--muted);font-size:11px;font-weight:400;">${parts || '0'}${miss}</small>`; };
      $('k_profit').innerHTML = fmtK('total_trip_profit');
      $('k_comm').innerHTML = fmtK('expected_commission');
      $('k_qual').innerText = fmt(d.kpis.qualified_deals);
      $('k_active').innerText = fmt(d.kpis.active_trucks);
      $('k_res').innerHTML = fmtK('reserve_balance');
      $('k_hold').innerHTML = fmtK('transferred_to_holding');

      $('tb_trips').innerHTML = d.trips.map(t => {
        const lossCls = t.loss_pct > d.loss_tolerance_pct ? 'no' : 'ok';
        const delBtn = t.trip_status === 'IN_TRANSIT' && !broker
          ? `<button class="btn" style="padding:3px 7px;font-size:11px;" onclick="deliver(${Number(t.id)}, ${Number(t.loaded_liters)})">تسليم</button> <button class="btn btn-sec" style="padding:3px 7px;font-size:11px;" onclick="cancelTrip(${Number(t.id)})">إلغاء</button>` : '';
        const wb = broker ? '' : `<a href="/api/docs/waybill/${Number(t.id)}" target="_blank" rel="noopener" style="color:var(--accent);">بوليصة</a>`;
        return `<tr>
          <td>${esc(t.id)}</td><td>${esc(t.truck_plate)}</td><td>${esc(t.driver_name)}</td><td>${esc(t.route)}</td>
          <td>${esc(t.loaded_liters)}</td><td>${esc(t.delivered_liters ?? '-')}</td>
          <td><span class="${lossCls}">${esc(t.loss_liters)} (${esc(t.loss_pct)}%)</span></td>
          <td>${broker ? 'مقيد' : esc(t.net_profit) + ' ' + esc(t.currency) + eq(t.net_profit, t.currency, disp)}</td>
          <td>${esc(t.trip_status)}</td>
          <td>${delBtn} ${wb}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="10">لا توجد رحلات</td></tr>';

      $('tb_deals').innerHTML = d.deals.map(x => {
        const b = x.is_qualified ? `<span class="ok">${esc(x.status)}</span>` : `<span class="no">${esc(x.status)}</span>`;
        const cancelled = x.docs_stage === 'CANCELLED';
        const act = cancelled ? '-' : `<button class="btn btn-sec" style="padding:3px 7px;font-size:11px;" onclick="nextDoc(${Number(x.id)}, '${esc(x.docs_stage)}')">ترقية</button> <button class="btn btn-sec" style="padding:3px 7px;font-size:11px;" onclick="payDeal(${Number(x.id)}, ${Number(x.paid_amount)}, ${(x.volume * x.unit_price).toFixed(2)})">دفعة</button> <button class="btn btn-sec" style="padding:3px 7px;font-size:11px;" onclick="cancelDeal(${Number(x.id)})">إلغاء</button> <a href="/api/docs/fco/${Number(x.id)}" target="_blank" rel="noopener" style="color:var(--accent);">FCO</a>`;
        return `<tr>
          <td>${esc(x.id)}</td><td>${esc(x.deal_type)}</td><td>${esc(x.client_name)}</td><td>${esc(x.product)}</td>
          <td>${esc(x.volume)}</td><td>${(x.volume * x.commission_or_margin).toFixed(2)} ${esc(x.currency)}${eq(x.volume * x.commission_or_margin, x.currency, disp)}</td>
          <td>${esc(x.docs_stage)}<br><small>${esc(x.paid_amount)} ${esc(x.currency)} · ${esc(x.settlement_status)}</small></td><td>${b}</td><td>${act}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="9">لا توجد صفقات</td></tr>';

      $('tb_audit').innerHTML = d.audit_logs.map(a =>
        `<tr><td>${esc(a.created_at)}</td><td>${esc(a.actor)}</td><td>${esc(a.action)}</td><td>${esc(a.entity)}#${esc(a.entity_id)}</td><td>${esc(a.details_json)}</td></tr>`
      ).join('') || '<tr><td colspan="5">لا يوجد سجل</td></tr>';

      show('pnl_maint', !broker); show('pnl_trucks', !broker); show('pnl_sup', !ops); show('pnl_leads', !ops); show('pnl_transfers', ceo); show('pnl_fx', ceo);
      $('tb_fx').innerHTML = d.rate_rows.map(r => `<tr><td>${esc(r.currency)}</td><td>${esc(r.per_usd)}</td><td>${esc(r.updated_at)}</td><td>${esc(r.updated_by)}</td></tr>`).join('')
        + (d.rates.SDG ? '' : '<tr><td colspan="4"><span class="no">سعر الجنيه السوداني غير مضبوط؛ لن يدخل في الإجماليات</span></td></tr>');

      const prevSup = $('d_sup').value;
      $('d_sup').innerHTML = '<option value="">بدون مورد</option>' + d.suppliers.map(sp => `<option value="${Number(sp.id)}">${esc(sp.name)}</option>`).join('');
      $('d_sup').value = prevSup;

      $('tb_trucks').innerHTML = d.trucks.map(t =>
        `<tr><td>${esc(t.plate_number)}</td><td>${esc(t.hours_since_service)}</td><td>${esc(t.service_interval_hours)}</td>
         <td>${t.service_due ? '<span class="no">مستحقة</span>' : '<span class="ok">سليمة</span>'}</td><td>${esc(fmt(t.reserve_balance))}</td></tr>`
      ).join('') || '<tr><td colspan="5">لا توجد شاحنات</td></tr>';

      $('tb_sup').innerHTML = d.suppliers.map(sp =>
        `<tr><td>${esc(sp.id)}</td><td>${esc(sp.name)}</td><td>${esc(sp.country)}</td><td>${esc(sp.chain_hops)}</td><td>${sp.pop_verified ? '<span class="ok">موثق</span>' : '<span class="no">غير موثق</span>'}</td></tr>`
      ).join('') || '<tr><td colspan="5">لا يوجد موردون</td></tr>';

      $('tb_leads').innerHTML = d.whatsapp_leads.map(l =>
        `<tr><td>${esc(l.created_at)}</td><td>${esc(l.sender)}</td><td>${esc(l.intent)}</td><td>${esc(String(l.message_body).slice(0, 80))}</td></tr>`
      ).join('') || '<tr><td colspan="4">لا توجد رسائل</td></tr>';

      $('tb_transfers').innerHTML = d.holding_transfers.map(h =>
        `<tr><td>${esc(h.created_at)}</td><td>${esc(h.amount)} ${esc(h.currency)}</td><td>${esc(h.allocation_target)}</td><td>${esc(h.notes)}</td></tr>`
      ).join('') || '<tr><td colspan="4">لا توجد تحويلات</td></tr>';
    }

    async function addTrip() {
      try {
        const r = await req('/api/trips', { method:'POST', body: JSON.stringify({
          truck_plate: $('t_plate').value, driver_name: $('t_driver').value, route: $('t_route').value,
          loaded_liters: parseFloat($('t_lit').value), hours_used: parseFloat($('t_hrs').value || '0'),
          currency: $('t_cur').value, freight_revenue: parseFloat($('t_rev').value),
          fuel_cost: parseFloat($('t_fuel').value || '0'), driver_allowance: parseFloat($('t_alw').value || '0'),
          maintenance_reserve: $('t_m').value === '' ? null : parseFloat($('t_m').value),
          payment_collected: parseFloat($('t_col').value || '0')
        })});
        toast(`تم الحفظ | صافي الربح: ${r.net_profit}`); refresh();
      } catch (e) { toast(e.message); }
    }

    async function deliver(id, loaded) {
      const inp = prompt('أدخل اللترات المُسلّمة فعلياً:', loaded);
      if (inp === null) return;
      try {
        const r = await req(`/api/trips/${id}/deliver`, { method:'POST', body: JSON.stringify({ delivered_liters: parseFloat(inp) }) });
        toast(r.exceeds_tolerance ? `تنبيه: الفاقد تجاوز الحد (${r.loss_pct}%)` : `تم التسليم | الفاقد: ${r.loss_pct}%`);
        refresh();
      } catch (e) { toast(e.message); }
    }

    async function addDeal() {
      try {
        const r = await req('/api/deals', { method:'POST', body: JSON.stringify({
          deal_type: $('d_type').value, client_name: $('d_cli').value, product: $('d_prd').value,
          volume: parseFloat($('d_vol').value), unit_price: parseFloat($('d_prc').value),
          commission_or_margin: parseFloat($('d_mrg').value), currency: $('d_cur').value,
          delivery_location: $('d_loc').value, payment_method: $('d_pay').value,
          supplier_id: $('d_sup').value ? parseInt($('d_sup').value) : null,
          override_margin: $('d_ovr').checked
        })});
        toast(r.status); refresh();
      } catch (e) { toast(e.message); }
    }

    async function nextDoc(id, cur) {
      const st = ['LOI_PENDING', 'FCO_SENT', 'NCNDA_IMFPA', 'POP_REVIEW', 'CONTRACTED'];
      const nxt = st[(st.indexOf(cur) + 1) % st.length];
      try { await req(`/api/deals/${id}`, { method:'PATCH', body: JSON.stringify({ docs_stage: nxt }) }); refresh(); } catch (e) { toast(e.message); }
    }

    async function addHoldingTransfer() {
      try {
        const r = await req('/api/holding/transfer', { method:'POST', body: JSON.stringify({
          amount: parseFloat($('h_amt').value), currency: $('h_cur').value, allocation_target: $('h_tgt').value, notes: $('h_not').value
        })});
        toast(r.message); refresh();
      } catch (e) { toast(e.message); }
    }

    async function setFx() {
      const v = parseFloat($('fx_val').value);
      if (isNaN(v) || v <= 0) { toast('أدخل سعرًا صالحًا'); return; }
      try { const r = await req('/api/fx', { method:'POST', body: JSON.stringify({ currency: $('fx_cur').value, per_usd: v }) }); toast(r.message); $('fx_val').value = ''; refresh(); } catch (e) { toast(e.message); }
    }

    async function cancelTrip(id) {
      if (!confirm('إلغاء هذه الرحلة؟')) return;
      try { const r = await req(`/api/trips/${id}/cancel`, { method:'POST' }); toast(r.message); refresh(); } catch (e) { toast(e.message); }
    }

    async function cancelDeal(id) {
      if (!confirm('إلغاء هذه الصفقة؟')) return;
      try { await req(`/api/deals/${id}`, { method:'PATCH', body: JSON.stringify({ docs_stage: 'CANCELLED' }) }); toast('تم الإلغاء'); refresh(); } catch (e) { toast(e.message); }
    }

    async function payDeal(id, paid, total) {
      const inp = prompt(`إجمالي المدفوع حتى الآن (القيمة التقديرية ${total}):`, paid);
      if (inp === null) return;
      const amt = parseFloat(inp);
      if (isNaN(amt) || amt < 0) { toast('مبلغ غير صالح'); return; }
      const st = amt >= total ? 'PAID' : (amt > 0 ? 'PARTIAL' : 'PENDING');
      try { await req(`/api/deals/${id}`, { method:'PATCH', body: JSON.stringify({ paid_amount: amt, settlement_status: st }) }); toast('تم تحديث الدفع'); refresh(); } catch (e) { toast(e.message); }
    }

    async function addMaint() {
      try {
        await req('/api/maintenance', { method:'POST', body: JSON.stringify({
          truck_plate: $('m_plate').value, service_type: $('m_type').value, cost: parseFloat($('m_cost').value),
          currency: $('m_cur').value, hours_at_service: parseFloat($('m_hrs').value || '0')
        })});
        toast('تم تسجيل الصيانة'); refresh();
      } catch (e) { toast(e.message); }
    }

    async function changePassword() {
      const o = prompt('كلمة المرور الحالية:'); if (o === null) return;
      const n = prompt('كلمة المرور الجديدة (10 أحرف على الأقل):'); if (n === null) return;
      try { const r = await req('/api/auth/change-password', { method:'POST', body: JSON.stringify({ old_password: o, new_password: n }) }); toast(r.message); } catch (e) { toast(e.message); }
    }

    async function addTruck() {
      try { await req('/api/trucks', { method:'POST', body: JSON.stringify({ plate_number: $('tk_p').value, service_interval_hours: parseFloat($('tk_i').value) }) }); toast('تمت الإضافة'); refresh(); } catch (e) { toast(e.message); }
    }

    async function addSupplier() {
      try { await req('/api/suppliers', { method:'POST', body: JSON.stringify({ name: $('sp_n').value, country: $('sp_c').value, supply_mode: 'VESSEL', chain_hops: 1, pop_verified: false }) }); toast('تمت الإضافة'); refresh(); } catch (e) { toast(e.message); }
    }

    (async () => { try { await req('/api/auth/me'); $('login_box').classList.add('hidden'); $('app').classList.remove('hidden'); refresh(); } catch (_) {} })();
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return UI_HTML


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
