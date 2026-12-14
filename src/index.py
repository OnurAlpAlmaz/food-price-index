"""Build the daily price indices (first day = 100) from data/clean_prices.csv.

For every day it computes:
  1. Carli, Dutot and Jevons for all products together
  2. a Jevons index for each category
  3. a weighted overall index (category Jevons indices combined with data/weights.csv)
  4. the same weighted index for each chain separately
Prices used: price_per_unit (TL per kg or per L). Read-only for the inputs.
Only products with a price on the base day (the first day) are used.

Usage:
    python src/index.py
"""
import numpy as np
import pandas as pd

import db

CLEAN_CSV = db.ROOT / "data" / "clean_prices.csv"
WEIGHTS_CSV = db.ROOT / "data" / "weights.csv"      # columns: category, weight (you fill this in)
OUT_CSV = db.ROOT / "data" / "index_results.csv"
SELECTED_CSV = db.ROOT / "data" / "selected_products.csv"   # made by src/select_products.py
KEYS = ["product_id", "chain"]                      # one "product" = one product in one chain


# --------------------------------------------------------------------------
# The three formulas. p0 = base-day prices, pt = prices on day t (aligned, same products)
# --------------------------------------------------------------------------
def carli(p0, pt):
    """Average of the price changes (each product counts equally)."""
    return 100 * (pt / p0).mean()


def dutot(p0, pt):
    """Change in the average price (expensive products count more)."""
    return 100 * pt.sum() / p0.sum()


def jevons(p0, pt):
    """Geometric average of the price changes: (r1 * r2 * ... * rn) ** (1/n).
    Computed with logarithms: a product becomes a sum (log r1 + log r2 + ...), the mean of the
    logs is the log of the geometric mean, and exp() turns it back into a number. Same answer
    as multiplying everything, but safe with many products (a long product can overflow)."""
    return 100 * np.exp(np.log(pt / p0).mean())


# --------------------------------------------------------------------------
# Building blocks
# --------------------------------------------------------------------------
def prepare(clean):
    """Keep rows with a price, and attach each product's base-day price as p0.

    Only products that have a price on the base day (the first date in the file) are kept."""
    clean = clean[clean["price_per_unit"].notna()]
    base_date = clean["date"].min()
    base = clean[clean["date"] == base_date].set_index(KEYS)["price_per_unit"].rename("p0")
    return clean.join(base, on=KEYS, how="inner"), base_date


def daily(frame, formulas):
    """Apply formulas day by day. Returns one row per date: a column per formula, and n_products."""
    rows = {}
    for date, day in frame.groupby("date"):
        row = {name: f(day["p0"], day["price_per_unit"]) for name, f in formulas.items()}
        row["n_products"] = len(day)
        rows[date] = row
    return pd.DataFrame.from_dict(rows, orient="index")


def weighted(category_jevons, weights):
    """Combine category indices: sum(w * index) / sum(w), using only categories that have an index
    that day (so the weights are re-scaled to add up to 1 when a category has no data)."""
    w = weights.reindex(category_jevons.columns)          # a weight for each category column
    usable = category_jevons.notna() & w.notna()
    top = (category_jevons.where(usable) * w).sum(axis=1)
    bottom = (usable * w.fillna(0)).sum(axis=1)
    return (top / bottom).where(bottom > 0)


def load_weights(categories):
    """Read data/weights.csv. Returns a Series (category -> weight) or None if it isn't filled in."""
    if not WEIGHTS_CSV.exists():
        print(f"No weights file ({WEIGHTS_CSV.name}): skipping the weighted indices.")
        return None
    w = pd.read_csv(WEIGHTS_CSV).dropna(subset=["weight"]).set_index("category")["weight"]
    if w.empty:
        print(f"{WEIGHTS_CSV.name} has no weights yet: skipping the weighted indices.")
        return None
    missing = sorted(set(categories) - set(w.index))
    if missing:
        print(f"Warning: no weight for {missing}; those categories are left out of the weighted index.")
    if abs(w.sum() - 1) > 0.01:
        print(f"Note: weights add up to {w.sum():.3f}, not 1; they are re-scaled automatically.")
    return w


def build(clean, weights=None):
    """Return the long results table: date, index, group, value, n_products."""
    frame, base_date = prepare(clean)
    parts = []

    def add(table, group, **names):                      # table: date x (index name -> value)
        for col in table.columns.drop("n_products", errors="ignore"):
            parts.append(pd.DataFrame({"date": table.index, "index": names.get(col, col), "group": group,
                                       "value": table[col].values,
                                       "n_products": table["n_products"].values if "n_products" in table else np.nan}))

    # 1. all products together
    add(daily(frame, {"carli": carli, "dutot": dutot, "jevons": jevons}), "all")

    # 2. Jevons for each category
    cat = {c: daily(f, {"jevons": jevons}) for c, f in frame.groupby("category")}
    for c, t in cat.items():
        add(t, c, jevons="jevons_category")
    cat_jevons = pd.DataFrame({c: t["jevons"] for c, t in cat.items()})

    # 3 and 4. weighted overall index, for all chains and for each chain
    if weights is not None:
        add(pd.DataFrame({"weighted": weighted(cat_jevons, weights)}), "all")
        for chain, f in frame.groupby("chain"):
            by_cat = pd.DataFrame({c: daily(g, {"jevons": jevons})["jevons"] for c, g in f.groupby("category")})
            add(pd.DataFrame({"weighted": weighted(by_cat, weights)}), chain)

    out = pd.concat(parts, ignore_index=True)
    out["value"] = out["value"].round(4)
    return out.sort_values(["index", "group", "date"]).reset_index(drop=True), base_date


def keep_selected(clean):
    """Keep only the products chosen by src/select_products.py, if it has been run."""
    if not SELECTED_CSV.exists():
        print(f"No {SELECTED_CSV.name}: using all products (run python src/select_products.py first).")
        return clean
    chosen = pd.read_csv(SELECTED_CSV)
    chosen = chosen[chosen["selected"]].set_index(KEYS).index
    kept = clean[[key in chosen for key in zip(clean["product_id"], clean["chain"])]]
    print(f"Using {len(chosen)} selected products from {SELECTED_CSV.name}.")
    return kept


def main():
    clean = keep_selected(pd.read_csv(CLEAN_CSV))
    weights = load_weights(clean["category"].unique())
    results, base_date = build(clean, weights)
    results.to_csv(OUT_CSV, index=False)

    last = results["date"].max()
    base_n = int(results[(results["date"] == base_date) & (results["group"] == "all")
                         & (results["index"] == "jevons")]["n_products"].iloc[0])
    print(f"Base day {base_date} = 100 ({base_n} products). Results up to {last} -> {OUT_CSV.name}")
    now = results[(results["date"] == last) & (results["group"] == "all") & results["index"].isin(["carli", "dutot", "jevons", "weighted"])]
    print(f"All products on {last}: " + "  ".join(f"{r['index']} {r['value']:.2f}" for _, r in now.iterrows()))
    for chain in sorted(clean["chain"].unique()):
        w = results[(results["date"] == last) & (results["group"] == chain) & (results["index"] == "weighted")]
        if not w.empty:
            print(f"  weighted, {chain}: {w['value'].iloc[0]:.2f}")


if __name__ == "__main__":
    main()
