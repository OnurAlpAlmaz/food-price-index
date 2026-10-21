import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import clean as C


def products():
    return pd.DataFrame([
        {"product_id": "P1", "category": "c", "name": "Pasta", "brand": "B", "size": 500.0, "unit": "g",
         "chain": "sok", "url": "u1"},
        {"product_id": "P2", "category": "c", "name": "Oil", "brand": "B", "size": 5.0, "unit": "L",
         "chain": "sok", "url": "u2"}])


def row(pid, date, price, reg=None, raw=None, size_text="500 g"):
    return {"product_id": pid, "chain": "sok", "date": date, "scraped_at": date + "T20:00:00+03:00",
            "url": "u", "price": price, "regular_price": reg, "on_sale": None, "in_stock": 1,
            "size_text": size_text, "raw_price_text": raw, "status": "ok"}


def run(rows):
    return C.build_clean(pd.DataFrame(rows), products())


def test_units():
    assert C.pack_quantity(500, "g") == (0.5, "kg")
    assert C.pack_quantity(5, "L") == (5.0, "L")
    assert C.pack_quantity(250, "ml") == (0.25, "L")
    assert C.size_text_quantity("3x75 G") == 0.225
    assert C.size_text_quantity("1 L") == 1.0
    assert C.size_text_quantity("Kg") == 1.0
    assert C.size_text_quantity("5 Kg") == 5.0
    assert C.size_text_quantity("weird") is None


def test_unit_price():
    clean, _, _ = run([row("P1", "2026-10-01", 40.0)])
    assert clean.iloc[0]["unit_price_paid"] == 80.0 and clean.iloc[0]["unit_label"] == "kg"


def test_carry_forward_three_days_then_missing():
    # real price on day 1, nothing on days 2-6, a price for another product on day 6 so days exist
    rows = [row("P1", "2026-10-01", 40.0), row("P2", "2026-10-06", 500.0)]
    clean, _, dropped = run(rows)
    p1 = clean[clean["product_id"] == "P1"].set_index("date")
    assert p1.loc["2026-10-02", "source"] == "carried" and p1.loc["2026-10-04", "source"] == "carried"
    assert p1.loc["2026-10-04", "price_paid"] == 40.0 and p1.loc["2026-10-04", "days_carried"] == 3
    assert p1.loc["2026-10-05", "source"] == "missing" and pd.isna(p1.loc["2026-10-05", "price_paid"])
    assert dropped.empty    # only 5 days gone, under the 7-day rule


def test_jump_flag():
    clean, flags, _ = run([row("P1", "2026-10-01", 40.0), row("P1", "2026-10-02", 70.0),
                           row("P1", "2026-10-03", 72.0)])
    assert list(flags["flag"]) == ["price_jump"] and flags.iloc[0]["date"] == "2026-10-02"
    assert clean[clean["date"] == "2026-10-02"].iloc[0]["jump_flag"]


def test_small_change_not_flagged():
    _, flags, _ = run([row("P1", "2026-10-01", 40.0), row("P1", "2026-10-02", 55.0)])  # +37.5%
    assert flags.empty


def test_disappeared_product_is_dropped_and_noted():
    rows = [row("P1", "2026-10-01", 40.0), row("P2", "2026-10-01", 500.0)]
    rows += [row("P2", f"2026-10-{d:02d}", 500.0) for d in range(2, 10)]   # P2 keeps going to day 9
    clean, _, dropped = run(rows)
    assert list(dropped["product_id"]) == ["P1"] and dropped.iloc[0]["days_without_price"] == 8
    assert clean[clean["product_id"] == "P1"]["date"].max() == "2026-10-01"   # history kept, nothing after


def test_discount_and_loyalty():
    raw = "Money'siz Fiyatı 219,95 TL Money ile 159,00 TL"
    clean, _, _ = run([row("P1", "2026-10-01", 90.0, reg=175.0), row("P2", "2026-10-01", 219.95, raw=raw)])
    a = clean[clean["product_id"] == "P1"].iloc[0]
    assert a["discounted"] and a["price_paid"] == 90.0 and a["regular_price"] == 175.0
    b = clean[clean["product_id"] == "P2"].iloc[0]
    assert not b["discounted"] and b["price_paid"] == 219.95 and b["loyalty_price"] == 159.0


def test_size_mismatch_flag():
    _, flags, _ = run([row("P1", "2026-10-01", 40.0, size_text="400 g")])
    assert list(flags["flag"]) == ["size_mismatch"]


def test_two_scrapes_same_day_uses_latest():
    r1, r2 = row("P1", "2026-10-01", 40.0), row("P1", "2026-10-01", 42.0)
    r2["scraped_at"] = "2026-10-01T21:00:00+03:00"
    clean, _, _ = run([r1, r2])
    assert len(clean) == 1 and clean.iloc[0]["price_paid"] == 42.0


def test_page_size_is_used_when_readable():
    clean, flags, _ = run([row("P1", "2026-10-01", 40.0, size_text="400 g")])   # products.csv says 500 g
    r = clean.iloc[0]
    assert r["size_value"] == 0.4 and r["size_unit"] == "kg" and r["unit_price_paid"] == 100.0
    assert list(flags["flag"]) == ["size_mismatch"]


def test_products_csv_size_is_used_when_page_size_unreadable():
    clean, flags, _ = run([row("P1", "2026-10-01", 40.0, size_text="3'lü paket")])
    r = clean.iloc[0]
    assert r["size_value"] == 0.5 and r["size_unit"] == "kg" and r["unit_price_paid"] == 80.0
    assert flags.empty


def test_page_size_unit_family_differs_is_flagged():
    _, flags, _ = run([row("P2", "2026-10-01", 500.0, size_text="5000 g")])   # products.csv says 5 L
    assert list(flags["flag"]) == ["size_mismatch"]


def test_final_table_columns_and_flags():
    rows = [row("P1", "2026-10-01", 40.0), row("P1", "2026-10-02", 70.0), row("P2", "2026-10-06", 500.0)]
    clean, _, _ = run(rows)
    out = C.final_table(clean)
    assert list(out.columns) == ["date", "product_id", "chain", "category", "price_paid", "regular_price",
                                 "size_value", "size_unit", "price_per_unit", "carried_forward", "flagged"]
    p1 = out[out["product_id"] == "P1"].set_index("date")
    assert not p1.loc["2026-10-02", "carried_forward"] and p1.loc["2026-10-02", "flagged"]   # +75%
    assert p1.loc["2026-10-03", "carried_forward"] and not p1.loc["2026-10-03", "flagged"]
    assert p1.loc["2026-10-03", "price_paid"] == 70.0 and p1.loc["2026-10-03", "price_per_unit"] == 140.0
    assert p1.loc["2026-10-05", "carried_forward"]                    # 3rd and last carried day
    assert not p1.loc["2026-10-06", "carried_forward"] and pd.isna(p1.loc["2026-10-06", "price_paid"])   # missing
