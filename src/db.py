"""Database helpers for the food price index.

Creates data/prices.db (SQLite) with one table called `observations`.
One row = one product page visited on one day.
"""
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "prices.db"
TZ = ZoneInfo("Europe/Istanbul")

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,  -- unique number for each row
    scraped_at    TEXT NOT NULL,   -- full timestamp, e.g. 2026-10-21T09:15:03+03:00
    date          TEXT NOT NULL,   -- YYYY-MM-DD (Istanbul time)
    product_id    TEXT NOT NULL,
    chain         TEXT NOT NULL,
    url           TEXT NOT NULL,
    price         REAL,            -- TL, NULL if not found
    regular_price REAL,            -- non-discounted price if shown, else NULL
    on_sale       INTEGER,         -- 1 / 0
    in_stock      INTEGER,         -- 1 / 0
    size_text     TEXT,            -- package size as shown on the page
    raw_price_text TEXT,           -- the price text exactly as scraped
    status        TEXT NOT NULL CHECK (status IN ('ok', 'missing', 'error')),
    error_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_obs_date ON observations (date);
CREATE INDEX IF NOT EXISTS idx_obs_product ON observations (product_id, chain, date);
"""


def connect(db_path=DB_PATH):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=DB_PATH):
    """Create the table if it does not exist yet. Safe to call every run."""
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def today_str():
    return datetime.now(TZ).strftime("%Y-%m-%d")


def save_observation(product_id, chain, url, status, price=None, regular_price=None,
                     on_sale=None, in_stock=None, size_text=None, raw_price_text=None,
                     error_message=None, db_path=DB_PATH, now=None):
    """Insert one row and return its id."""
    now = now or datetime.now(TZ)
    with connect(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO observations
               (scraped_at, date, product_id, chain, url, price, regular_price, on_sale,
                in_stock, size_text, raw_price_text, status, error_message)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (now.isoformat(timespec="seconds"), now.strftime("%Y-%m-%d"), product_id, chain,
             url, price, regular_price,
             None if on_sale is None else int(bool(on_sale)),
             None if in_stock is None else int(bool(in_stock)),
             size_text, raw_price_text, status, error_message),
        )
        return cur.lastrowid


def already_done_today(url, db_path=DB_PATH, date=None):
    """True if this URL already has an 'ok' or 'missing' row for today."""
    date = date or today_str()
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM observations WHERE url=? AND date=? AND status IN ('ok','missing') LIMIT 1",
            (url, date),
        ).fetchone()
    return row is not None


if __name__ == "__main__":
    init_db()
    print(f"Database ready: {DB_PATH}")
