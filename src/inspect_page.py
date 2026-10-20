"""Open ONE product page and print where the price might be.

This is a learning/test script, not the scraper. Usage:
    python src/inspect_page.py <product URL>
"""

import json
import re
import sys

from playwright.sync_api import sync_playwright

# Matches prices like "49,95 TL", "1.249,90 TL", "₺49,95" or "49,95 ₺".
PRICE_PATTERN = re.compile(
    r"(?:₺\s*\d{1,3}(?:\.\d{3})*(?:,\d{2})?)"      # ₺ before the number
    r"|(?:\d{1,3}(?:\.\d{3})*(?:,\d{2})?\s*(?:TL|₺))"  # TL or ₺ after the number
)


def inspect(url):
    with sync_playwright() as p:
        # headless=True means the browser runs without opening a window.
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="tr-TR")

        response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        print("HTTP status:", response.status if response else "no response")

        # Wait until the page stops loading data (prices are often loaded late).
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            print("(page kept loading after 20 s, continuing anyway)")

        # 1. JSON-LD blocks: hidden structured data that shops add for Google.
        blocks = page.locator('script[type="application/ld+json"]').all_text_contents()
        print(f"\n=== 1. JSON-LD blocks: {len(blocks)} found ===")
        for i, text in enumerate(blocks, start=1):
            print(f"--- block {i} ---")
            try:
                print(json.dumps(json.loads(text), indent=2, ensure_ascii=False))
            except json.JSONDecodeError:
                print(text[:2000])  # not valid JSON, print it raw

        # 2. Page title.
        print("\n=== 2. Page title ===")
        print(page.title())

        # 3. Any visible text that looks like a Turkish lira price.
        body_text = page.inner_text("body")
        prices = PRICE_PATTERN.findall(body_text)
        print(f"\n=== 3. Price-like text: {len(prices)} found ===")
        # Show each distinct price once, in the order it appears on the page.
        for price in dict.fromkeys(p.strip() for p in prices):
            print(price)

        browser.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python src/inspect_page.py <product URL>")
        sys.exit(1)
    inspect(sys.argv[1])
