"""
TEST SCENARIO 07 — AUDIT LOG TAMPER DETECTION (ACC-07)
Proves cryptographic hash-chain + external HMAC checkpoint integrity against:
1. Normal unmodified audit chain -> VERIFIED (ok=True)
2. Direct SQL edit of an existing audit record -> DETECTED (TAMPERED_OR_BROKEN_LINK)
3. Direct SQL deletion of a historical audit record -> DETECTED (TAMPERED_OR_BROKEN_LINK)
4. Direct SQL reordering / prev_hash mutation -> DETECTED (TAMPERED_OR_BROKEN_LINK)
5. Direct SQL tampering with stored checkpoint HMAC signature -> DETECTED (EXTERNAL_CHECKPOINT_MISMATCH)
6. Full malicious DBA chain rewrite (recomputing all row_hash values from row 1) -> CAUGHT by external HMAC checkpoint!
"""

from __future__ import annotations

import shutil
import sqlite3

from tests.acceptance.conftest import fresh_app, login_client


def _seed_audit_trail_and_checkpoint(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    # Generate several real auditable business events
    d_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "AuditClient", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.1,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]
    for i in range(1, 5):
        assert ceo.post("/api/payments", json={
            "direction": "IN", "category": "DEAL_RECEIPT", "amount": 100.00 * i,
            "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id,
            "counterparty": f"AuditClient-{i}",
        }).status_code == 200
    cp = ceo.post("/api/audit/checkpoint")
    assert cp.status_code == 200
    # 1. Baseline verification MUST pass
    v0 = ceo.get("/api/audit/verify").json()
    assert v0["ok"] is True and v0["checked"] >= 5
    return m, ceo, db_path


def test_acc_07_audit_tamper_detection_all_attack_vectors(tmp_path):
    m, ceo, db_path = _seed_audit_trail_and_checkpoint(tmp_path)

    # Save pristine snapshot so each tamper attack is tested cleanly against the exact same baseline!
    pristine = str(tmp_path / "pristine_audit.db")
    shutil.copy2(db_path, pristine)

    # ATTACK A: Modify details_json of a middle audit row directly via SQL
    cn = sqlite3.connect(db_path)
    mid_id = cn.execute("SELECT id FROM audit_logs ORDER BY id LIMIT 1 OFFSET 2").fetchone()[0]
    cn.execute("UPDATE audit_logs SET details_json='{\"amount\": 999999}' WHERE id=?", (mid_id,))
    cn.commit()
    cn.close()
    res_a = ceo.get("/api/audit/verify").json()
    assert res_a["ok"] is False
    assert res_a["broken_at"] == mid_id
    assert res_a["reason"] == "TAMPERED_OR_BROKEN_LINK"

    # ATTACK B: Delete a historical audit row directly via SQL
    shutil.copy2(pristine, db_path)
    cn = sqlite3.connect(db_path)
    del_id = cn.execute("SELECT id FROM audit_logs ORDER BY id LIMIT 1 OFFSET 1").fetchone()[0]
    cn.execute("DELETE FROM audit_logs WHERE id=?", (del_id,))
    cn.commit()
    cn.close()
    res_b = ceo.get("/api/audit/verify").json()
    assert res_b["ok"] is False
    assert res_b["reason"] == "TAMPERED_OR_BROKEN_LINK"

    # ATTACK C: Reorder / swap actor between two rows (breaks prev_hash & row_hash)
    shutil.copy2(pristine, db_path)
    cn = sqlite3.connect(db_path)
    ids = [r[0] for r in cn.execute("SELECT id FROM audit_logs ORDER BY id LIMIT 2 OFFSET 1").fetchall()]
    cn.execute("UPDATE audit_logs SET prev_hash='0000000000000000000000000000000000000000000000000000000000000000' WHERE id=?", (ids[1],))
    cn.commit()
    cn.close()
    res_c = ceo.get("/api/audit/verify").json()
    assert res_c["ok"] is False
    assert res_c["broken_at"] == ids[1]

    # ATTACK D: Tamper with audit_checkpoints HMAC signature
    shutil.copy2(pristine, db_path)
    cn = sqlite3.connect(db_path)
    cn.execute("UPDATE audit_checkpoints SET hmac_signature='deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef'")
    cn.commit()
    cn.close()
    res_d = ceo.get("/api/audit/verify").json()
    assert res_d["ok"] is False
    assert res_d["external_checkpoint"]["external_anchor_ok"] is False

    # ATTACK E: Malicious DBA rewrites a record AND recomputes the ENTIRE SHA-256 hash chain!
    # The internal hash chain alone would look valid, EXCEPT the HMAC-signed checkpoint catches it!
    shutil.copy2(pristine, db_path)
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    rows = [dict(r) for r in cn.execute("SELECT * FROM audit_logs ORDER BY id").fetchall()]
    # Maliciously edit row 2's details_json and recompute every row_hash from row 1 onward
    rows[2]["details_json"] = '{"amount": 0.01, "forged": true}'
    prev = ""
    for r in rows:
        rh = m._audit_hash(prev, r["actor"], r["action"], r["entity"], r["entity_id"], r["details_json"], r["created_at"])
        cn.execute("UPDATE audit_logs SET details_json=?, prev_hash=?, row_hash=? WHERE id=?", (r["details_json"], prev, rh, r["id"]))
        prev = rh
    cn.commit()
    cn.close()
    res_e = ceo.get("/api/audit/verify").json()
    assert res_e["ok"] is False
    assert res_e["external_checkpoint"]["external_anchor_ok"] is False
