"""Open ONE product page with Playwright and show where the price lives.

Usage:  python src/inspect_page.py <product-url>
"""
import json
import re
import sys

from playwright.sync_api import sync_playwright

PRICE_RE = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}\s*(?:TL|₺)|(?:TL|₺)\s*\d{1,3}(?:\.\d{3})*,\d{2}")


def main(url):
    with sync_playwright() as p:
        # headless = the browser runs invisibly, with no window.
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul").new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass  # some sites never go fully quiet; that's fine
        print("TITLE:", page.title())
        print("\nJSON-LD BLOCKS:")
        blocks = page.eval_on_selector_all(
            'script[type="application/ld+json"]', "els => els.map(e => e.textContent)")
        for b in blocks:
            try:
                print(json.dumps(json.loads(b), ensure_ascii=False)[:600])
            except Exception:
                print(b[:600])
        if not blocks:
            print("(none)")
        print("\nPRICE-LIKE TEXT:")
        text = page.inner_text("body")
        for m in sorted(set(PRICE_RE.findall(text)))[:15]:
            print("  ", m)
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/inspect_page.py <url>")
    main(sys.argv[1])
