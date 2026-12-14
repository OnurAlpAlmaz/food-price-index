"""Choose which products are reliable enough to go into the index.

A product (one product in one chain) is kept if:
  1. it has a valid price on the base day (the first day of data), and
  2. it has a valid price on at least MIN_SHARE of all calendar days in the period.
A "valid" day = status 'ok', in stock, and a price recorded.

Writes data/selected_products.csv (one row per product and chain, with the reason if it is left out).
src/index.py uses only the selected products when this file exists.

Usage:
    python src/select_products.py
"""
import sqlite3

import pandas as pd

import db

MIN_SHARE = 0.80
OUT_CSV = db.ROOT / "data" / "selected_products.csv"


def select(obs, products, min_share=MIN_SHARE):
    """Return one row per product and chain with valid_days, share, selected and reason."""
    obs = obs.sort_values("scraped_at").groupby(["product_id", "chain", "date"], as_index=False).last()
    obs["valid"] = (obs["status"] == "ok") & (obs["in_stock"] == 1) & obs["price"].notna()
    days = pd.date_range(obs["date"].min(), obs["date"].max()).strftime("%Y-%m-%d")
    base_day = days[0]

    valid = obs[obs["valid"]]
    table = products[["product_id", "chain", "name", "category"]].copy()
    counts = valid.groupby(["product_id", "chain"]).size().rename("valid_days")
    on_base = valid[valid["date"] == base_day].set_index(["product_id", "chain"]).index
    table = table.join(counts, on=["product_id", "chain"])
    table["valid_days"] = table["valid_days"].fillna(0).astype(int)
    table["total_days"] = len(days)
    table["share"] = (table["valid_days"] / len(days)).round(3)
    table["base_day_price"] = [key in on_base for key in zip(table["product_id"], table["chain"])]

    reasons = []
    for _, row in table.iterrows():
        why = []
        if not row["base_day_price"]:
            why.append(f"no valid price on base day {base_day}")
        if row["share"] < min_share:
            why.append(f"valid on {row['share']:.1%} of days (< {min_share:.0%})")
        reasons.append("; ".join(why))
    table["selected"] = [not r for r in reasons]
    table["reason"] = reasons
    return table, base_day


def main():
    conn = sqlite3.connect(f"file:{db.DB_PATH}?mode=ro", uri=True)
    obs = pd.read_sql("SELECT * FROM observations", conn)
    conn.close()
    products = pd.read_csv(db.ROOT / "data" / "products.csv")
    table, base_day = select(obs, products)
    table.to_csv(OUT_CSV, index=False)

    kept = table["selected"].sum()
    print(f"Base day {base_day}, {table['total_days'].iloc[0]} days. Kept {kept} of {len(table)} products -> {OUT_CSV.name}")
    for _, row in table[~table["selected"]].sort_values("share").iterrows():
        print(f"  left out: {row['product_id']} {row['chain']:<7} {row['name']}: {row['reason']}")


if __name__ == "__main__":
    main()
