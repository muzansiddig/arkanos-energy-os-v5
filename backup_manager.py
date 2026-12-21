"""
ARKANOS ENERGY OS — Encrypted Backup, Integrity Verification & Restore Manager

Supports:
- Online SQLite backups via sqlite3.Connection.backup() (WAL-safe)
- Authenticated encryption at rest using Fernet (AES-128-CBC + HMAC-SHA256) via cryptography
  when ARKANOS_BACKUP_KEY is provided
- SHA-256 checksum sidecar manifests (.sha256)
- Integrity verification and controlled restore testing
"""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from typing import Optional

def _get_fernet():
    from cryptography.fernet import Fernet, InvalidToken
    return Fernet, InvalidToken


def generate_backup_key() -> str:
    Fernet, _ = _get_fernet()
    return Fernet.generate_key().decode("ascii")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_verified_backup(
    db_path: str,
    backup_dir: str,
    encryption_key: Optional[str] = None,
) -> dict:
    """Create an online SQLite backup, optionally encrypt with Fernet, and emit SHA-256 manifest."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database file not found: {db_path}")
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    raw_path = os.path.join(backup_dir, f"arkanos_energy_{ts}.db")

    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(raw_path)
    try:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()

    if integrity != "ok":
        os.remove(raw_path)
        raise RuntimeError(f"Backup SQLite integrity check failed: {integrity}")

    plain_sha = sha256_file(raw_path)
    encrypted = False
    final_path = raw_path

    key = encryption_key if encryption_key is not None else os.getenv("ARKANOS_BACKUP_KEY", "").strip()
    if key:
        Fernet, _ = _get_fernet()
        fernet = Fernet(key.encode("ascii"))
        with open(raw_path, "rb") as f:
            token = fernet.encrypt(f.read())
        enc_path = raw_path + ".enc"
        with open(enc_path, "wb") as f:
            f.write(token)
        os.remove(raw_path)
        final_path = enc_path
        encrypted = True

    final_sha = sha256_file(final_path)
    manifest = {
        "file": final_path,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "encrypted": encrypted,
        "algorithm": "Fernet-AES128-CBC-HMAC-SHA256" if encrypted else "none",
        "sha256": final_sha,
        "plaintext_sha256": plain_sha,
        "size_bytes": os.path.getsize(final_path),
        "sqlite_integrity": integrity,
    }
    manifest_path = final_path + ".manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, indent=2)
    return manifest


def restore_verified_backup(
    backup_path: str,
    target_db_path: str,
    encryption_key: Optional[str] = None,
) -> dict:
    """Verify checksum, decrypt if encrypted, validate SQLite integrity, then atomically restore."""
    if not os.path.exists(backup_path):
        raise FileNotFoundError(f"Backup not found: {backup_path}")
    manifest_path = backup_path + ".manifest.json"
    expected_sha = None
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as mf:
            manifest = json.load(mf)
            expected_sha = manifest.get("sha256")
            if expected_sha and sha256_file(backup_path) != expected_sha:
                raise RuntimeError("Backup checksum mismatch — file may be corrupted or tampered")

    is_enc = backup_path.endswith(".enc")
    fd, temp_db = tempfile.mkstemp(prefix="arkanos_restore_", suffix=".db")
    os.close(fd)
    try:
        with open(backup_path, "rb") as f:
            blob = f.read()
        if is_enc:
            key = encryption_key if encryption_key is not None else os.getenv("ARKANOS_BACKUP_KEY", "").strip()
            if not key:
                raise RuntimeError("ARKANOS_BACKUP_KEY is required to decrypt encrypted backup")
            Fernet, InvalidToken = _get_fernet()
            try:
                blob = Fernet(key.encode("ascii")).decrypt(blob)
            except InvalidToken as exc:
                raise RuntimeError("Invalid backup decryption key or tampered ciphertext") from exc
        with open(temp_db, "wb") as out:
            out.write(blob)

        # Validate SQLite integrity before overwriting target
        cn = sqlite3.connect(temp_db)
        try:
            integrity = cn.execute("PRAGMA integrity_check").fetchone()[0]
            fk_errs = cn.execute("PRAGMA foreign_key_check").fetchall()
        finally:
            cn.close()
        if integrity != "ok" or fk_errs:
            raise RuntimeError(f"Restored DB failed verification: integrity={integrity}, fk_errors={len(fk_errs)}")

        # Clean stale WAL/SHM files next to target before atomic replace
        for ext in ("-wal", "-shm"):
            sidecar = target_db_path + ext
            if os.path.exists(sidecar):
                os.remove(sidecar)
        os.replace(temp_db, target_db_path)
    except Exception:
        if os.path.exists(temp_db):
            os.remove(temp_db)
        raise

    return {
        "restored_to": target_db_path,
        "from_backup": backup_path,
        "encrypted": is_enc,
        "integrity_check": "ok",
        "sha256_verified": expected_sha is not None,
    }


def create_postgres_backup(
    database_url: str,
    backup_dir: str,
    encryption_key: Optional[str] = None,
) -> dict:
    """Native PostgreSQL backup using pg_dump (-Fc custom format) + optional Fernet encryption + SHA-256 manifest."""
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump binary not found on PATH. Install postgresql-client to run native PostgreSQL backups.")
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    raw_path = os.path.join(backup_dir, f"arkanos_pg_{ts}.dump")

    proc = subprocess.run(
        [pg_dump, "--format=custom", "--no-owner", "--no-privileges", "--file", raw_path, database_url],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        if os.path.exists(raw_path):
            os.remove(raw_path)
        err_txt = proc.stderr.strip().replace(database_url, "<redacted-db-url>")
        raise RuntimeError(f"pg_dump failed (exit {proc.returncode}): {err_txt}")

    plain_sha = sha256_file(raw_path)
    encrypted = False
    final_path = raw_path
    key = encryption_key if encryption_key is not None else os.getenv("ARKANOS_BACKUP_KEY", "").strip()
    if key:
        Fernet, _ = _get_fernet()
        fernet = Fernet(key.encode("ascii"))
        with open(raw_path, "rb") as f:
            token = fernet.encrypt(f.read())
        enc_path = raw_path + ".enc"
        with open(enc_path, "wb") as f:
            f.write(token)
        os.remove(raw_path)
        final_path = enc_path
        encrypted = True

    final_sha = sha256_file(final_path)
    manifest = {
        "engine": "postgresql",
        "file": final_path,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "encrypted": encrypted,
        "algorithm": "Fernet-AES128-CBC-HMAC-SHA256" if encrypted else "none",
        "sha256": final_sha,
        "plaintext_sha256": plain_sha,
        "size_bytes": os.path.getsize(final_path),
    }
    with open(final_path + ".manifest.json", "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, indent=2)
    return manifest


def restore_postgres_backup(
    backup_path: str,
    target_database_url: str,
    encryption_key: Optional[str] = None,
) -> dict:
    """Verify checksum, decrypt if encrypted, and restore into PostgreSQL via pg_restore."""
    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("pg_restore binary not found on PATH. Install postgresql-client to restore PostgreSQL backups.")
    manifest_path = backup_path + ".manifest.json"
    expected_sha = None
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as mf:
            expected_sha = json.load(mf).get("sha256")
        if expected_sha and sha256_file(backup_path) != expected_sha:
            raise RuntimeError("PostgreSQL backup checksum mismatch — file may be corrupted or tampered")

    is_enc = backup_path.endswith(".enc")
    fd, temp_dump = tempfile.mkstemp(prefix="arkanos_pg_restore_", suffix=".dump")
    os.close(fd)
    try:
        with open(backup_path, "rb") as f:
            blob = f.read()
        if is_enc:
            key = encryption_key if encryption_key is not None else os.getenv("ARKANOS_BACKUP_KEY", "").strip()
            if not key:
                raise RuntimeError("ARKANOS_BACKUP_KEY is required to decrypt encrypted backup")
            Fernet, _ = _get_fernet()
            blob = Fernet(key.encode("ascii")).decrypt(blob)
        with open(temp_dump, "wb") as out:
            out.write(blob)

        proc = subprocess.run(
            [pg_restore, "--clean", "--if-exists", "--no-owner", "--dbname", target_database_url, temp_dump],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            err_txt = proc.stderr.strip().replace(target_database_url, "<redacted-db-url>")
            raise RuntimeError(f"pg_restore failed (exit {proc.returncode}): {err_txt}")
    finally:
        if os.path.exists(temp_dump):
            os.remove(temp_dump)

    return {
        "engine": "postgresql",
        "from_backup": backup_path,
        "encrypted": is_enc,
        "sha256_verified": expected_sha is not None,
        "restored": True,
    }


def main():
    p = argparse.ArgumentParser(description="ARKANOS ENERGY OS Encrypted Backup & Restore Manager")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen", help="Generate a new Fernet backup encryption key")
    b = sub.add_parser("backup", help="Create a verified (and optionally encrypted) backup")
    b.add_argument("--db", default=os.getenv("ARKANOS_DB", "arkanos_energy_v4.db"))
    b.add_argument("--backup-dir", default=os.getenv("ARKANOS_BACKUP_DIR", "backups"))
    r = sub.add_parser("restore", help="Verify and restore a backup")
    r.add_argument("--backup", required=True)
    r.add_argument("--target", required=True)
    args = p.parse_args()

    if args.cmd == "keygen":
        print(generate_backup_key())
    elif args.cmd == "backup":
        print(json.dumps(create_verified_backup(args.db, args.backup_dir), indent=2))
    elif args.cmd == "restore":
        print(json.dumps(restore_verified_backup(args.backup, args.target), indent=2))


if __name__ == "__main__":
    main()
