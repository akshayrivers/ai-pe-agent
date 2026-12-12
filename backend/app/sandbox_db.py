import sqlite3

from app.paths import SANDBOX_ROOT


def ensure_sandbox_db() -> None:
    path = SANDBOX_ROOT / "data" / "collections.db"
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = (SANDBOX_ROOT / "data" / "seed.sql").read_text()
    conn = sqlite3.connect(path)
    try:
        conn.executescript(seed)
        conn.commit()
    finally:
        conn.close()
