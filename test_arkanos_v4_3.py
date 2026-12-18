"""تشغيل: python test_arkanos_v4_3.py  (يحتاج fastapi و httpx)"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ.update({
    "ARKANOS_DB": os.path.join(tmp, "t.db"),
    "ARKANOS_CEO_PASS": "CeoPass12345",
    "ARKANOS_BROKER_PASS": "BrokerPass12345",
    "ARKANOS_OPS_PASS": "OpsPass12345",
    "ARKANOS_WEBHOOK_SECRET": "whsecret",
    "ARKANOS_MIN_MARGIN_VESSEL": "2.0",
})
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi.testclient import TestClient  # noqa: E402

import arkanos_energy_os_v4_3 as m  # noqa: E402

H = {"X-Requested-With": "arkanos"}


def client(user=None, pw=None):
    c = TestClient(m.app)
    c.headers.update(H)
    if user:
        assert c.post("/api/auth/login", json={"username": user, "password": pw}).status_code == 200
    return c


def test_all():
    anon = TestClient(m.app)
    # CSRF: بدون الترويسة يُرفض
    assert anon.post("/api/auth/login", json={"username": "ceo", "password": "x"}).status_code == 403

    bad = client()
    assert bad.post("/api/auth/login", json={"username": "ceo", "password": "wrong"}).status_code == 401

    ceo = client("ceo", "CeoPass12345")
    broker = client("broker", "BrokerPass12345")
    ops = client("dispatcher", "OpsPass12345")

    # الشاحنات والرحلات: الساعات تُضاف عند التسليم فقط
    assert ceo.post("/api/trucks", json={"plate_number": "A1"}).status_code == 200
    trip = {"truck_plate": "A1", "driver_name": "<b>x</b>", "route": "a->b", "loaded_liters": 1000,
            "freight_revenue": 100, "hours_used": 10, "currency": "SAR"}
    assert ceo.post("/api/trips", json=trip).status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["trucks"][0]["operating_hours"] == 0
    assert ceo.post("/api/trips/1/deliver", json={"delivered_liters": 2000}).status_code == 400
    assert ceo.post("/api/trips/1/deliver", json={"delivered_liters": 990}).status_code == 200
    assert ceo.post("/api/trips/1/deliver", json={}).status_code == 400
    d = ceo.get("/api/dashboard-data").json()
    assert d["trucks"][0]["operating_hours"] == 10

    # إلغاء رحلة لا يدخل في الأرباح
    assert ceo.post("/api/trips", json={**trip, "currency": "USD"}).status_code == 200
    assert ceo.post("/api/trips/2/cancel").status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["kpis"]["total_trip_profit"] == {"SAR": 75.0}

    # عملات منفصلة للصيانة والاحتياطي
    assert ops.post("/api/maintenance", json={"truck_plate": "A1", "cost": 5, "currency": "SAR"}).status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["kpis"]["reserve_balance"] == {"SAR": 20.0}
    assert d["trucks"][0]["reserve_balance"] == {"SAR": 20.0}

    # حد الهامش حسب نوع الصفقة
    deal = {"deal_type": "B2B_VESSEL", "client_name": "Client", "product": "Diesel", "volume": 6000,
            "unit_price": 700, "commission_or_margin": 1.0, "delivery_location": "Port",
            "payment_method": "LC"}
    assert broker.post("/api/deals", json=deal).status_code == 400
    assert broker.post("/api/deals", json={**deal, "commission_or_margin": 3.0}).status_code == 200

    # دفعة وإلغاء
    assert broker.patch("/api/deals/1", json={"paid_amount": 100, "settlement_status": "PARTIAL"}).status_code == 200
    assert broker.patch("/api/deals/1", json={"docs_stage": "CANCELLED"}).status_code == 200
    d = ceo.get("/api/dashboard-data").json()
    assert d["kpis"]["expected_commission"] == {}

    # عزل الأدوار
    b = broker.get("/api/dashboard-data").json()
    assert "net_profit" not in b["trips"][0] and b["trucks"] == []
    o = ops.get("/api/dashboard-data").json()
    assert o["deals"] == [] and o["suppliers"] == []
    assert broker.get("/api/export/trips.csv").status_code == 403
    assert ops.get("/api/export/deals.csv").status_code == 403

    # XSS في البوليصة
    assert "<b>x" not in ceo.get("/api/docs/waybill/1").text

    # الويب هوك
    assert anon.post("/webhook/whatsapp", json={"from": "1", "body": "باخرة"}).status_code == 403
    ok = anon.post("/webhook/whatsapp", json={"from": "1", "body": "باخرة"}, headers={"X-Webhook-Secret": "whsecret"})
    assert ok.status_code == 200

    # تغيير كلمة المرور
    assert ceo.post("/api/auth/change-password", json={"old_password": "bad", "new_password": "NewPass12345"}).status_code == 400
    assert ceo.post("/api/auth/change-password", json={"old_password": "CeoPass12345", "new_password": "NewPass12345"}).status_code == 200
    client("ceo", "NewPass12345")

    # سجل التدقيق يحوي محاولة الدخول الفاشلة
    logs = ceo.get("/api/dashboard-data").json()["audit_logs"]
    assert any(a["action"] == "LOGIN_FAILED" for a in logs)

    # أسعار الصرف: الريال مرتبط (3.75)، والجنيه يضبطه المدير
    d = ceo.get("/api/dashboard-data?display=USD").json()
    assert d["kpis_total"]["total_trip_profit"]["total"] == 20.0  # 75 SAR / 3.75
    assert broker.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 403
    assert ceo.post("/api/fx", json={"currency": "USD", "per_usd": 2}).status_code == 400
    assert ceo.post("/api/fx", json={"currency": "SDG", "per_usd": 600}).status_code == 200
    d = ceo.get("/api/dashboard-data?display=SDG").json()
    assert d["kpis_total"]["total_trip_profit"]["total"] == 12000.0  # 20 USD * 600
    d = ceo.get("/api/dashboard-data?display=AED").json()
    assert d["kpis_total"]["total_trip_profit"]["total"] == 73.45  # 20 * 3.6725
    assert any(a["action"] == "SET_FX" for a in ceo.get("/api/dashboard-data").json()["audit_logs"])

    # ترويسات الأمان
    assert ceo.get("/").headers["X-Frame-Options"] == "DENY"
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    test_all()
