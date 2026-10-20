"""The prices database: data/prices.db (SQLite).

One table, `observations`: one row each time we look at one product page.
Run this file directly to create the database:
    python src/db.py
"""

import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# data/prices.db, found relative to this file so it works from any folder.
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "prices.db"
ISTANBUL = ZoneInfo("Europe/Istanbul")

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS observations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,  -- unique row number
    scraped_at     TEXT    NOT NULL,  -- ISO date and time, Istanbul time
    date           TEXT    NOT NULL,  -- YYYY-MM-DD
    product_id     TEXT    NOT NULL,
    chain          TEXT    NOT NULL,
    url            TEXT    NOT NULL,
    price          REAL,              -- TL, e.g. 37.95; empty if missing
    regular_price  REAL,              -- non-discounted price if shown
    on_sale        INTEGER CHECK (on_sale IN (0, 1)),   -- 1 = true, 0 = false
    in_stock       INTEGER CHECK (in_stock IN (0, 1)),
    size_text      TEXT,              -- package size exactly as on the page
    raw_price_text TEXT,              -- price text exactly as on the page
    status         TEXT    NOT NULL CHECK (status IN ('ok', 'missing', 'error')),
    error_message  TEXT,
    -- An 'ok' row must have a price, so we never store a guess as 'ok'.
    CHECK (status != 'ok' OR price IS NOT NULL)
)
"""


def create_database(db_path=DB_PATH):
    """Create the database file and the observations table if they don't exist yet."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(CREATE_TABLE)
    return db_path


def save_observation(
    product_id,
    chain,
    url,
    status,
    price=None,
    regular_price=None,
    on_sale=None,
    in_stock=None,
    size_text=None,
    raw_price_text=None,
    error_message=None,
    scraped_at=None,
    db_path=DB_PATH,
):
    """Insert one row into observations and return its id.

    scraped_at defaults to now in Istanbul time; date is taken from it.
    """
    if scraped_at is None:
        scraped_at = datetime.now(ISTANBUL)
    create_database(db_path)  # makes sure the table exists

    row = {
        "scraped_at": scraped_at.isoformat(timespec="seconds"),
        "date": scraped_at.date().isoformat(),
        "product_id": product_id,
        "chain": chain,
        "url": url,
        "price": price,
        "regular_price": regular_price,
        # SQLite has no true/false type, so store True/False as 1/0.
        "on_sale": None if on_sale is None else int(on_sale),
        "in_stock": None if in_stock is None else int(in_stock),
        "size_text": size_text,
        "raw_price_text": raw_price_text,
        "status": status,
        "error_message": error_message,
    }
    columns = ", ".join(row)
    placeholders = ", ".join(f":{name}" for name in row)
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            f"INSERT INTO observations ({columns}) VALUES ({placeholders})", row
        )
        return cursor.lastrowid


if __name__ == "__main__":
    print("Database ready:", create_database())
