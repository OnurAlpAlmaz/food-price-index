"""Repair rows saved as 'missing' when Migros showed its "İyi Fiyat" (good price) box.

Before the scraper fix, the price in boxes like "İyi Fiyat 230,00 TL" was not read, so those days were
saved with status 'missing' and no price, although the price is in raw_price_text. This reads it from there.
Nothing is guessed: rows whose text does not match the pattern are left alone.

Usage:
    python src/fix_iyi_fiyat.py          # show what would change (changes nothing)
    python src/fix_iyi_fiyat.py --apply  # back up data/prices.db, then repair the rows
"""
import sqlite3
import sys
from datetime import date

import db
from scraper import IYI_FIYAT_RE, parse_tl_price

NOTE = "price read from raw_price_text (İyi Fiyat box), repaired by fix_iyi_fiyat.py"


def main(apply):
    conn = sqlite3.connect(db.DB_PATH)
    rows = conn.execute("SELECT id, date, product_id, raw_price_text FROM observations "
                        "WHERE status = 'missing' AND raw_price_text LIKE '%Fiyat%'").fetchall()
    fixes = []
    for row_id, day, product_id, raw in rows:
        m = IYI_FIYAT_RE.search(raw or "")
        price = parse_tl_price(m.group(1)) if m else None
        if price is not None:
            fixes.append((price, row_id, day, product_id, raw))

    print(f"{len(fixes)} rows can be repaired, for {len({f[3] for f in fixes})} products")
    for price, _, day, product_id, raw in fixes[:5]:
        print(f"  {day} {product_id}: '{raw}' -> {price}")
    if not apply:
        print("Nothing changed. Run with --apply to repair them.")
        return

    backup = db.DB_PATH.with_name(f"prices.db.bak-{date.today().isoformat()}")
    with sqlite3.connect(backup) as copy:
        conn.backup(copy)                                   # full copy of the database first
    print("backup:", backup)
    with conn:
        conn.executemany("UPDATE observations SET price = ?, status = 'ok', error_message = ? WHERE id = ?",
                         [(price, NOTE, row_id) for price, row_id, *_ in fixes])
    print(f"repaired {len(fixes)} rows")
    conn.close()


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
