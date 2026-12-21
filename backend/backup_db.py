import sqlite3
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent
DB_PATH = ROOT_DIR / "gastokita.db"
BACKUP_DIR = ROOT_DIR / "backup data"

def create_backup():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    BACKUP_DIR.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"gastokita_backup_{timestamp}.db"

    try:
        with sqlite3.connect(str(DB_PATH), timeout=30) as source:
            with sqlite3.connect(str(backup_path)) as destination:
                source.backup(destination)

                result = destination.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0]

                if result != "ok":
                    raise RuntimeError(
                        f"Backup integrity check failed: {result}"
                    )

        print("\nBackup completed successfully!")
        print(f"Backup location: {backup_path}")
        print("Integrity check: OK")

    except Exception:
        if backup_path.exists():
            backup_path.unlink()
        raise


if __name__ == "__main__":
    try:
        create_backup()
    except Exception as error:
        print(f"\nBACKUP FAILED: {error}")
        raise SystemExit(1)
