import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import db
from scraper import parse_tl_price, extract_size_text, to_observation


def test_parse_tl_price():
    assert parse_tl_price("1.249,90 TL") == 1249.90
    assert parse_tl_price("37,95 TL") == 37.95
    assert parse_tl_price(" 92,50₺") == 92.5
    assert parse_tl_price("1.249") == 1249.0
    assert parse_tl_price("37.95") == 37.95
    assert parse_tl_price("599,95") == 599.95
    assert parse_tl_price("") is None and parse_tl_price(None) is None and parse_tl_price("Tükendi") is None


def test_size():
    assert extract_size_text("Filiz Spagetti (Çubuk) Makarna 500 G") == "500 G"
    assert extract_size_text("Dardanel Zeytinyağlı Ton Balığı 3x75 G") == "3x75 G"
    assert extract_size_text("Coca-Cola 1 L") == "1 L"
    assert extract_size_text("Salkım Domates Kg") == "Kg"
    assert extract_size_text(None) is None


def test_to_observation():
    o = to_observation("sok", {"found": True, "name": "Cappy 1 L", "price_text": "69,90₺",
                               "regular_text": "85,00₺", "in_stock": True})
    assert o["price"] == 69.9 and o["regular_price"] == 85.0 and o["on_sale"] and o["status"] == "ok"
    assert to_observation("sok", {"found": False})["status"] == "missing"


def test_db_roundtrip_and_dedupe():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "t.db"
        db.init_db(path)
        assert not db.already_done_today("u", path)
        db.save_observation("P001", "migros", "u", "ok", price=37.95, db_path=path)
        assert db.already_done_today("u", path)
        db.save_observation("P002", "migros", "u2", "error", error_message="boom", db_path=path)
        assert not db.already_done_today("u2", path)  # errors are retried on a re-run


def test_iyi_fiyat_price_is_read_from_the_box_text():
    # Migros "İyi Fiyat" box: no price element found, but the price is in the box text
    o = to_observation("migros", {"found": True, "name": "Çaykur Filiz Çay 500 G", "price_text": None,
                                  "raw": "İyi Fiyat 230,00 TL", "in_stock": True})
    assert o["status"] == "ok" and o["price"] == 230.0 and o["raw_price_text"] == "İyi Fiyat 230,00 TL"
    # other text without a price is still missing, never guessed
    assert to_observation("migros", {"found": True, "price_text": None, "raw": "Tükendi"})["status"] == "missing"
