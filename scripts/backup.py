#!/usr/bin/env python3
"""Safe daily local backup for VTAB CA360 AI (SQLite WAL-safe or PostgreSQL pg_dump + data/files).

Usage:
    python scripts/backup.py
    python scripts/backup.py --keep 14
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUPS_DIR = ROOT / "backups"


def load_env(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def backup(keep: int = 14) -> Path:
    load_env(ROOT / ".env")
    data_dir = Path(os.environ.get("DATA_DIR") or ROOT / "data")
    db_url = os.environ.get("DATABASE_URL") or ""
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive = BACKUPS_DIR / f"ca360_backup_{stamp}.zip"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if db_url.startswith("postgresql"):
                dump_file = tmp_path / "database.sql"
                clean_url = db_url.replace("postgresql+psycopg://", "postgresql://", 1)
                res = subprocess.run(["pg_dump", clean_url, "-f", str(dump_file)], check=False)
                if res.returncode != 0:
                    raise RuntimeError("pg_dump failed. Ensure PostgreSQL client tools are installed.")
                zf.write(dump_file, arcname="database.sql")
            else:
                db_file = data_dir / "ca360.db"
                if db_file.exists():
                    snap = tmp_path / "ca360.db"
                    src = sqlite3.connect(str(db_file))
                    dst = sqlite3.connect(str(snap))
                    try:
                        src.backup(dst)
                    finally:
                        dst.close()
                        src.close()
                    zf.write(snap, arcname="ca360.db")

            files_dir = data_dir / "files"
            if files_dir.exists():
                for p in files_dir.rglob("*"):
                    if p.is_file():
                        zf.write(p, arcname=str(Path("files") / p.relative_to(files_dir)))

    existing = sorted(BACKUPS_DIR.glob("ca360_backup_*.zip"))
    for old in existing[:-keep]:
        old.unlink(missing_ok=True)

    print(f"Backup saved: {archive} ({archive.stat().st_size} bytes)")
    return archive


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Create a local backup of VTAB CA360 AI data.")
    ap.add_argument("--keep", type=int, default=14, help="Number of recent backups to retain.")
    args = ap.parse_args()
    backup(keep=max(1, args.keep))
