import sqlite3
import shutil
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "captioner.db"

if not DB_PATH.exists():
    raise FileNotFoundError(f"Database not found: {DB_PATH}")

# Create a backup before deleting anything.
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
BACKUP_PATH = DB_PATH.with_name(
    f"captioner_backup_{timestamp}.db"
)

shutil.copy2(DB_PATH, BACKUP_PATH)

connection = sqlite3.connect(DB_PATH)

try:
    connection.execute("PRAGMA foreign_keys = OFF")

    cursor = connection.cursor()

    tables = cursor.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name NOT LIKE 'sqlite_%'
    """).fetchall()

    connection.execute("BEGIN")

    for (table_name,) in tables:
        safe_name = '"' + table_name.replace('"', '""') + '"'
        cursor.execute(f"DELETE FROM {safe_name}")

    # Reset automatically generated IDs.
    cursor.execute("DELETE FROM sqlite_sequence")

    connection.commit()

    connection.execute("VACUUM")

    print("\nDATABASE CLEANED SUCCESSFULLY")

    print(f"Tables cleared: {len(tables)}")
    print(f"Backup saved: {BACKUP_PATH}")

except Exception:
    connection.rollback()
    raise

finally:
    connection.close()