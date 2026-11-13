import math
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import index as I

DAYS = ["2026-10-21", "2026-10-22", "2026-11-13"]

# price per kg or L on each day. The first and last days are my hand-calculated example
# (the oil is 599.95 TL for 5 L = 119.99 per L); the middle day is made up.
EXAMPLE = {
    ("P023", "migros", "fruit_veg"): [52.50, 55.00, 62.95],    # lemons, per kg
    ("P021", "migros", "fruit_veg"): [31.50, 35.00, 41.95],    # onions, per kg
    ("P016", "migros", "oils"):      [119.99, 119.99, 119.99], # sunflower oil, per L
}


def make(data, days=DAYS):
    rows = [{"date": d, "product_id": pid, "chain": chain, "category": cat, "price_per_unit": prices[i]}
            for (pid, chain, cat), prices in data.items() for i, d in enumerate(days)]
    return pd.DataFrame(rows)


def get(results, index, group, date):
    r = results[(results["index"] == index) & (results["group"] == group) & (results["date"] == date)]
    return r["value"].iloc[0]


def test_my_hand_example_last_day():
    res, base = I.build(make(EXAMPLE))
    assert base == "2026-10-21"
    assert round(get(res, "carli", "all", "2026-11-13"), 2) == 117.69
    assert round(get(res, "dutot", "all", "2026-11-13"), 2) == 110.25    # per kg/L, not shelf price
    assert round(get(res, "jevons", "all", "2026-11-13"), 2) == 116.88


def test_base_day_is_100_and_middle_day():
    res, _ = I.build(make(EXAMPLE))
    for name in ("carli", "dutot", "jevons"):
        assert get(res, name, "all", "2026-10-21") == 100
    r = [55.00 / 52.50, 35.00 / 31.50, 1.0]
    assert round(get(res, "carli", "all", "2026-10-22"), 2) == round(100 * sum(r) / 3, 2)
    assert round(get(res, "jevons", "all", "2026-10-22"), 2) == round(100 * math.prod(r) ** (1 / 3), 2)
    assert round(get(res, "dutot", "all", "2026-10-22"), 2) == round(100 * (55 + 35 + 119.99) / (52.5 + 31.5 + 119.99), 2)


def test_carli_is_never_below_jevons():
    res, _ = I.build(make(EXAMPLE))
    carli = res[res["index"] == "carli"].set_index("date")["value"]
    jev = res[(res["index"] == "jevons") & (res["group"] == "all")].set_index("date")["value"]
    assert (carli >= jev - 1e-9).all()


def test_jevons_with_logs_equals_the_product_formula():
    p0, pt = pd.Series([10.0, 20.0, 40.0]), pd.Series([12.0, 18.0, 50.0])
    assert abs(I.jevons(p0, pt) - 100 * math.prod(pt / p0) ** (1 / 3)) < 1e-9


def test_only_products_priced_on_the_base_day_are_used():
    data = dict(EXAMPLE)
    data[("PNEW", "migros", "oils")] = [None, 10.0, 999.0]      # first priced after the base day
    res, _ = I.build(make(data))
    assert round(get(res, "jevons", "all", "2026-11-13"), 2) == 116.88
    assert res[(res["index"] == "jevons") & (res["group"] == "all")]["n_products"].max() == 3


def test_a_missing_price_drops_out_of_that_day_only():
    data = dict(EXAMPLE)
    data[("P021", "migros", "fruit_veg")] = [31.50, None, 41.95]
    res, _ = I.build(make(data))
    n = res[(res["index"] == "jevons") & (res["group"] == "all")].set_index("date")["n_products"]
    assert list(n) == [3, 2, 3]
    assert round(get(res, "jevons", "all", "2026-11-13"), 2) == 116.88


def test_category_index():
    res, _ = I.build(make(EXAMPLE))
    fv = 100 * math.sqrt((62.95 / 52.5) * (41.95 / 31.5))
    assert round(get(res, "jevons_category", "fruit_veg", "2026-11-13"), 2) == round(fv, 2)
    assert get(res, "jevons_category", "oils", "2026-11-13") == 100


def test_weighted_index_and_rescaling():
    fv = 100 * math.sqrt((62.95 / 52.5) * (41.95 / 31.5))
    expected = round(0.7 * fv + 0.3 * 100, 2)
    for weights in (pd.Series({"fruit_veg": 0.7, "oils": 0.3}), pd.Series({"fruit_veg": 7.0, "oils": 3.0})):
        res, _ = I.build(make(EXAMPLE), weights)
        assert round(get(res, "weighted", "all", "2026-11-13"), 2) == expected


def test_weighted_index_per_chain():
    data = dict(EXAMPLE)
    data[("P023", "sok", "fruit_veg")] = [50.0, 50.0, 100.0]    # a doubling, only in the other chain
    data[("P016", "sok", "oils")] = [100.0, 100.0, 100.0]
    weights = pd.Series({"fruit_veg": 0.5, "oils": 0.5})
    res, _ = I.build(make(data), weights)
    assert round(get(res, "weighted", "sok", "2026-11-13"), 2) == round(0.5 * 200 + 0.5 * 100, 2)
    migros = 0.5 * 100 * math.sqrt((62.95 / 52.5) * (41.95 / 31.5)) + 0.5 * 100
    assert round(get(res, "weighted", "migros", "2026-11-13"), 2) == round(migros, 2)


def test_no_weights_means_no_weighted_rows():
    res, _ = I.build(make(EXAMPLE), None)
    assert "weighted" not in set(res["index"])
