"""Phase 5: turn raw observations into a clean table, one row per product, chain and day.

Reads  data/prices.db (never changes it) and data/products.csv.
Writes data/clean_prices.csv      - the clean table with unit prices
       data/clean_flags.csv       - things to check by hand (jumps, size mismatches)
       data/dropped_products.csv  - products that have disappeared

Rules (the reasons are written in AI_LOG.md, Phase 5):
  0. Sizes are converted to kg or L (g/1000, ml/1000). The size printed on the page is used if it can be
     read, otherwise the size in products.csv; a difference between the two is written to the flags file.
  1. Price paid = shelf price (price). Regular price kept separately. Loyalty-card prices are excluded.
  2. A missing day is filled with the last real price for up to 3 days, then it is missing.
  3. A change of more than 50% in the price per kg/L in one day is flagged, not changed.
  4. No price for 7 days in a row up to the latest date: the product is dropped and noted.

Usage:  python src/clean.py
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd

from scraper import parse_tl_price  # same Turkish-number parser the scraper uses

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "prices.db"
PRODUCTS_CSV = ROOT / "data" / "products.csv"
OUT_CLEAN = ROOT / "data" / "clean_prices.csv"
OUT_FLAGS = ROOT / "data" / "clean_flags.csv"
OUT_DROPPED = ROOT / "data" / "dropped_products.csv"

MAX_CARRY_DAYS = 3        # rule 2
JUMP_THRESHOLD = 0.50     # rule 3
DISAPPEAR_DAYS = 7        # rule 4

# unit written in products.csv -> (unit we report in, how many of that unit in 1 pack-unit)
UNIT_FACTORS = {"g": ("kg", 0.001), "kg": ("kg", 1.0), "ml": ("L", 0.001), "l": ("L", 1.0)}


# --------------------------------------------------------------------------
# Small helpers (each one is tested in tests/test_clean.py)
# --------------------------------------------------------------------------
def pack_quantity(size, unit):
    """Size in kg or L, and the reporting unit. (500, 'g') -> (0.5, 'kg'); (1, 'L') -> (1.0, 'L')."""
    label, factor = UNIT_FACTORS[str(unit).strip().lower()]
    return float(size) * factor, label


def parse_page_size(text):
    """Size from text scraped off the page, as (quantity, 'kg' or 'L').
    '3x75 G' -> (0.225, 'kg'), '1 L' -> (1.0, 'L'), 'Kg' -> (1.0, 'kg') (loose produce sold per kg).
    Returns None if it cannot be read."""
    if not text:
        return None
    t = str(text).strip().lower().replace(",", ".")
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)\s*x\s*)?(\d+(?:\.\d+)?)?\s*(kg|gr|g|lt|l|ml)", t)
    if not m:
        return None
    mult = float(m.group(1)) if m.group(1) else 1.0
    num = float(m.group(2)) if m.group(2) else 1.0   # 'Kg' alone means 1 kg
    unit = {"gr": "g", "lt": "l"}.get(m.group(3), m.group(3))
    label, factor = UNIT_FACTORS[unit]
    return round(mult * num * factor, 6), label


def size_text_quantity(text):
    """Just the quantity part of parse_page_size (kg or L), or None."""
    size = parse_page_size(text)
    return size[0] if size else None


def loyalty_price(raw_text):
    """Migros 'Money ile 159,00 TL' price from raw_price_text, or None."""
    if not isinstance(raw_text, str) or not raw_text:   # an empty cell can arrive as NaN
        return None
    m = re.search(r"Money ile\s*([\d.,]+)", raw_text)
    return parse_tl_price(m.group(1)) if m else None


# --------------------------------------------------------------------------
# Main cleaning steps
# --------------------------------------------------------------------------
def load_raw(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return pd.read_sql_query("SELECT * FROM observations", conn)
    finally:
        conn.close()


def best_row_per_day(obs):
    """Keep one row per product, chain and day: the latest 'ok' row (if any)."""
    ok = obs[obs["status"] == "ok"].sort_values("scraped_at")
    return ok.groupby(["product_id", "chain", "date"], as_index=False).last()


def build_clean(obs, products):
    """Return (clean, flags, dropped) as three DataFrames."""
    products = products.copy()
    products["qty"], products["unit_label"] = zip(*[pack_quantity(s, u) for s, u in
                                                    zip(products["size"], products["unit"])])
    last_date = pd.to_datetime(obs["date"]).max()
    first_date = pd.to_datetime(obs["date"]).min()
    all_days = pd.date_range(first_date, last_date, freq="D")   # every calendar day, scraped or not

    good = best_row_per_day(obs)
    good["date"] = pd.to_datetime(good["date"])

    rows, flags, dropped = [], [], []
    for _, p in products.iterrows():
        mine = good[(good["product_id"] == p["product_id"]) & (good["chain"] == p["chain"])]
        if mine.empty:
            continue                                   # never got a price: nothing to clean
        mine = mine.set_index("date")
        start = mine.index.min()
        last_good = None            # the last real observation (a Series) and its date
        last_good_date = None
        prev_unit_price = None

        for day in all_days[all_days >= start]:
            rec = {"product_id": p["product_id"], "chain": p["chain"], "date": day.strftime("%Y-%m-%d"),
                   "category": p["category"], "name": p["name"], "brand": p["brand"],
                   "size": p["size"], "unit": p["unit"], "unit_label": p["unit_label"],
                   "size_value": None, "size_unit": None,
                   "source": "missing", "days_carried": None, "price_paid": None, "regular_price": None,
                   "loyalty_price": None, "discounted": None, "in_stock": None,
                   "unit_price_paid": None, "unit_price_regular": None, "jump_flag": False}
            src = None
            if day in mine.index:
                src, rec["source"], rec["days_carried"] = mine.loc[day], "observed", 0
                last_good, last_good_date = src, day
            elif last_good is not None and (day - last_good_date).days <= MAX_CARRY_DAYS:
                src, rec["source"] = last_good, "carried"
                rec["days_carried"] = (day - last_good_date).days

            if src is not None:
                price = float(src["price"])
                reg = src["regular_price"]
                reg = float(reg) if pd.notna(reg) and reg > price else price   # real shelf discount only
                # size: the one printed on the page if we can read it, otherwise products.csv
                page_size = parse_page_size(src["size_text"])
                qty, label = page_size if page_size else (p["qty"], p["unit_label"])
                rec.update(price_paid=price, regular_price=reg, discounted=bool(reg > price),
                           loyalty_price=loyalty_price(src["raw_price_text"]),
                           in_stock=None if pd.isna(src["in_stock"]) else bool(src["in_stock"]),
                           size_value=qty, size_unit=label, unit_label=label,
                           unit_price_paid=round(price / qty, 2),
                           unit_price_regular=round(reg / qty, 2))
                # rule 3: only real observations can trigger a jump flag
                if rec["source"] == "observed":
                    if prev_unit_price:
                        change = rec["unit_price_paid"] / prev_unit_price - 1
                        if abs(change) > JUMP_THRESHOLD:
                            rec["jump_flag"] = True
                            flags.append({"product_id": p["product_id"], "chain": p["chain"],
                                          "date": rec["date"], "flag": "price_jump",
                                          "detail": f"{change:+.0%} vs previous day "
                                                    f"({prev_unit_price} -> {rec['unit_price_paid']} TL per {p['unit_label']})",
                                          "url": src["url"]})
                    # package size on the page vs the size in products.csv
                    if page_size and (page_size[1] != p["unit_label"]
                                      or abs(page_size[0] - p["qty"]) / p["qty"] > 0.01):
                        flags.append({"product_id": p["product_id"], "chain": p["chain"],
                                      "date": rec["date"], "flag": "size_mismatch",
                                      "detail": f"page says '{src['size_text']}', products.csv says "
                                                f"{p['size']} {p['unit']} (the page size is used)",
                                      "url": src["url"]})
                prev_unit_price = rec["unit_price_paid"]
            rows.append(rec)

        # rule 4: no price for DISAPPEAR_DAYS days in a row up to the latest date
        gap = (last_date - last_good_date).days
        if gap >= DISAPPEAR_DAYS:
            dropped.append({"product_id": p["product_id"], "chain": p["chain"], "name": p["name"],
                            "brand": p["brand"], "last_price_date": last_good_date.strftime("%Y-%m-%d"),
                            "days_without_price": gap, "url": p["url"]})

    clean = pd.DataFrame(rows)
    flags = pd.DataFrame(flags, columns=["product_id", "chain", "date", "flag", "detail", "url"])
    dropped = pd.DataFrame(dropped, columns=["product_id", "chain", "name", "brand", "last_price_date",
                                             "days_without_price", "url"])
    # drop disappeared products from the table from their last good day + 1 on (history is kept)
    for _, d in dropped.iterrows():
        gone = (clean["product_id"] == d["product_id"]) & (clean["chain"] == d["chain"]) & \
               (clean["date"] > d["last_price_date"])
        clean = clean[~gone]
    return clean.reset_index(drop=True), flags, dropped


OUTPUT_COLUMNS = ["date", "product_id", "chain", "category", "price_paid", "regular_price",
                  "size_value", "size_unit", "price_per_unit", "carried_forward", "flagged"]


def final_table(clean):
    """The columns that go into data/clean_prices.csv, in order."""
    out = clean.rename(columns={"unit_price_paid": "price_per_unit", "jump_flag": "flagged"})
    out["carried_forward"] = out["source"] == "carried"
    out["flagged"] = out["flagged"].astype(bool)
    return out[OUTPUT_COLUMNS].sort_values(["date", "product_id", "chain"]).reset_index(drop=True)


def main():
    obs = load_raw()
    products = pd.read_csv(PRODUCTS_CSV, dtype={"size": float})
    products = products[products["chain"].isin(obs["chain"].unique())]
    clean, flags, dropped = build_clean(obs, products)
    final = final_table(clean)
    final.to_csv(OUT_CLEAN, index=False)
    flags.to_csv(OUT_FLAGS, index=False)
    dropped.to_csv(OUT_DROPPED, index=False)

    priced = final["price_paid"].notna()
    print(f"Days covered: {final['date'].min()} to {final['date'].max()}")
    print(f"Rows written: {len(final)}  -> {OUT_CLEAN.name}")
    print(f"  with a price: {int(priced.sum())}  (observed {int((priced & ~final['carried_forward']).sum())}, "
          f"carried forward {int(final['carried_forward'].sum())})")
    print(f"  still missing after carrying: {int((~priced).sum())}")
    print(f"Price jumps over {JUMP_THRESHOLD:.0%} flagged: {int(final['flagged'].sum())}")
    print(f"Size on page differs from products.csv: {int((flags['flag'] == 'size_mismatch').sum())}"
          f"  -> {OUT_FLAGS.name}")
    print(f"Dropped products (no price for {DISAPPEAR_DAYS}+ days): {len(dropped)}  -> {OUT_DROPPED.name}")


if __name__ == "__main__":
    main()
