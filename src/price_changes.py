"""Show which products changed price.

Compares each product's latest 'ok' price with an earlier 'ok' price and prints
only the ones that changed. Read-only: it never changes the database.

Usage:
    python src/price_changes.py                     # latest price vs the previous day with a price
    python src/price_changes.py --since 2026-10-25  # latest price vs the first price on/after that date
    python src/price_changes.py --chain migros      # one chain only
"""
import argparse
import sqlite3
from datetime import date

import pandas as pd

import db
import scraper

# Chains to leave out. Uses scraper.DISABLED_CHAINS if that list exists, otherwise skips nothing.
DISABLED_CHAINS = set(getattr(scraper, "DISABLED_CHAINS", ()))

# The columns printed, in order. Remove or reorder names here to change the table.
COLUMNS = ["sale", "name", "brand", "size", "chain", "prev_price", "latest_price",
           "change_tl", "change_pct", "date"]
# The header shown for each column.
HEADERS = {"sale": "", "name": "product", "brand": "brand", "size": "size", "chain": "chain",
           "prev_price": "previous TL", "latest_price": "latest TL", "change_tl": "change TL",
           "change_pct": "change %", "date": "date"}


def load_ok_prices(chain=None):
    """One 'ok' row per product, chain and day (the last one scraped that day)."""
    conn = sqlite3.connect(f"file:{db.DB_PATH}?mode=ro", uri=True)
    obs = pd.read_sql("SELECT * FROM observations WHERE status = 'ok'", conn)
    conn.close()
    obs = obs[~obs["chain"].isin(DISABLED_CHAINS)]
    if chain:
        obs = obs[obs["chain"] == chain]
    obs = obs.sort_values("scraped_at")
    return obs.groupby(["product_id", "chain", "date"], as_index=False).last()


def compare(daily, since=None):
    """For each product and chain, put the earlier price next to the latest price."""
    daily = daily.sort_values("date")
    latest = daily.groupby(["product_id", "chain"]).tail(1)            # last day with a price
    rest = daily.drop(latest.index)                                     # every earlier day
    if since:
        # the first day with a price on or after --since (but before the latest day)
        earlier = rest[rest["date"] >= since].groupby(["product_id", "chain"]).head(1)
    else:
        # the most recent earlier day with a price
        earlier = rest.groupby(["product_id", "chain"]).tail(1)
    keep = ["product_id", "chain", "date", "price", "on_sale"]
    return latest[keep].merge(earlier[keep], on=["product_id", "chain"], suffixes=("", "_prev"))


def main():
    ap = argparse.ArgumentParser(description="Show products whose price changed.")
    ap.add_argument("--since", type=date.fromisoformat, help="compare with the price on/after this date (YYYY-MM-DD)")
    ap.add_argument("--chain", help="only this chain, e.g. migros")
    args = ap.parse_args()
    since = args.since.isoformat() if args.since else None

    daily = load_ok_prices(args.chain)
    days = daily["date"].nunique()
    if days < 2:
        print(f"Only {days} day(s) of prices so far"
              f"{' for ' + args.chain if args.chain else ''}: at least 2 are needed to see changes.")
        return

    pairs = compare(daily, since)
    pairs["change_tl"] = (pairs["price"] - pairs["price_prev"]).round(2)
    pairs["change_pct"] = (100 * pairs["change_tl"] / pairs["price_prev"]).round(1)
    changed = pairs[pairs["change_tl"] != 0].copy()

    # Add name, brand and size from products.csv.
    products = pd.read_csv(db.ROOT / "data" / "products.csv")
    products["size"] = products["size"].map("{:g}".format) + " " + products["unit"]
    products["brand"] = products["brand"].fillna("")          # loose produce has no brand
    changed = changed.merge(products[["product_id", "chain", "name", "brand", "size"]],
                            on=["product_id", "chain"], how="left")

    # '*' = on sale on either day, so a promotion can be told apart from a real price change.
    changed["sale"] = ((changed["on_sale"] == 1) | (changed["on_sale_prev"] == 1)).map({True: "*", False: ""})
    changed = changed.rename(columns={"price_prev": "prev_price", "price": "latest_price"})
    changed = changed.sort_values("change_pct", key=abs, ascending=False)

    compared_from = f"the first price on or after {since}" if since else "the previous day with a price"
    print(f"Latest price vs {compared_from}\n")
    if changed.empty:
        print("No price changes.")
    else:
        print(changed[COLUMNS].rename(columns=HEADERS).to_string(index=False))
        print("\n* = on sale on at least one of the two days (may be a promotion, not a real change)")

    up, down = (changed["change_tl"] > 0).sum(), (changed["change_tl"] < 0).sum()
    no_earlier = daily.groupby(["product_id", "chain"]).ngroups - len(pairs)
    print(f"\nChanged: {len(changed)} (up {up}, down {down})   Unchanged: {len(pairs) - len(changed)}"
          + (f"   No earlier price to compare: {no_earlier}" if no_earlier else ""))


if __name__ == "__main__":
    main()
