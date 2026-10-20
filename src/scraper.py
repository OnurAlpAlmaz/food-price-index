"""Visit product pages and save today's prices into data/prices.db.

For now this supports only Migros. Usage:
    python src/scraper.py            # all Migros products
    python src/scraper.py --limit 3  # only the first 3 (for testing)
"""

import argparse
import json
import random
import re
import time
from pathlib import Path

import pandas as pd
from playwright.sync_api import sync_playwright

from db import save_observation

PRODUCTS_CSV = Path(__file__).resolve().parent.parent / "data" / "products.csv"

# Package size at the end of a product name, e.g. "500 G", "1 L", "6x200 ml".
SIZE_PATTERN = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:x\s*\d+(?:[.,]\d+)?\s*)?(?:kg|gr|g|ml|cl|lt|l|adet)\b",
    re.IGNORECASE,
)


def parse_tl_price(text):
    """Turn price text like "1.249,90 TL" into the number 1249.90.

    Returns None if the text contains no number.
    """
    if not text:
        return None
    match = re.search(r"\d[\d.,]*", text)
    if not match:
        return None
    number = match.group().rstrip(".,")

    if "," in number:
        # Turkish format: dots group thousands, the comma is the decimal mark.
        number = number.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", number):
        # Only thousand-dots, no decimals, e.g. "1.249".
        number = number.replace(".", "")
    # Otherwise it is already a plain number like "37.95" (as in JSON-LD).

    return round(float(number), 2)


def find_json_ld_offer(page):
    """Return the first schema.org Offer found in the page's JSON-LD, or None."""
    for text in page.locator('script[type="application/ld+json"]').all_text_contents():
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        # Migros nests it: mainEntity -> offers -> itemOffered[0] -> offers.
        try:
            return data["mainEntity"]["offers"]["itemOffered"][0]["offers"]
        except (KeyError, IndexError, TypeError):
            continue
    return None


def extract_migros(page):
    """Read price, sale, stock and size from an open Migros product page."""
    offer = find_json_ld_offer(page) or {}

    # Visible prices in the main product's price box (not recommendations).
    price_box = page.locator(".product-details fe-product-price").first
    box_text = price_box.inner_text() if price_box.count() else ""
    box_texts = re.findall(r"\d[\d.,]*\s*TL", box_text)
    box_prices = [parse_tl_price(t) for t in box_texts]

    if box_prices:
        # If two prices are shown, the lower one is what you pay.
        price = min(box_prices)
        raw_price_text = box_texts[box_prices.index(price)]
    else:
        raw_price_text = offer.get("price")  # fall back to JSON-LD
        price = parse_tl_price(str(raw_price_text)) if raw_price_text else None
        if not price:
            raw_price_text = price = None

    on_sale = len(box_prices) >= 2 and max(box_prices) > min(box_prices)
    regular_price = max(box_prices) if on_sale else None

    availability = offer.get("availability", "")
    if availability.endswith("InStock"):
        in_stock = True
    elif availability.endswith("OutOfStock"):
        in_stock = False
    else:
        in_stock = None  # not shown

    title = page.locator(".product-details h1").first
    name = title.inner_text() if title.count() else ""
    sizes = SIZE_PATTERN.findall(name)
    size_text = sizes[-1] if sizes else None

    return {
        "price": price,
        "regular_price": regular_price,
        "on_sale": on_sale if price is not None else None,
        "in_stock": in_stock,
        "size_text": size_text,
        "raw_price_text": raw_price_text,
    }


def scrape(limit=None):
    products = pd.read_csv(PRODUCTS_CSV)
    products = products[products["chain"] == "migros"]
    if limit:
        products = products.head(limit)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="tr-TR")

        for number, row in enumerate(products.itertuples(), start=1):
            if number > 1:
                time.sleep(random.uniform(3, 5))  # be polite: pause between pages

            print(f"[{number}/{len(products)}] {row.product_id} {row.url}")
            page.goto(row.url, wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass  # page kept loading; use what we have

            result = extract_migros(page)
            status = "ok" if result["price"] is not None else "missing"
            save_observation(row.product_id, row.chain, row.url, status, **result)
            print(f"    {status}: {result}")

        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Save today's prices.")
    parser.add_argument("--limit", type=int, help="only scrape the first N products")
    args = parser.parse_args()
    scrape(limit=args.limit)
