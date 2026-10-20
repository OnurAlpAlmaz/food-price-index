"""Visit every URL in data/products.csv and save today's prices to data/prices.db.

Usage:
    python src/scraper.py                 # all chains, all products
    python src/scraper.py --chain migros  # one chain only
    python src/scraper.py --limit 3       # first 3 products per chain (for testing)
"""
import argparse
import json
import logging
import random
import re
import time
from collections import Counter
from pathlib import Path

import pandas as pd

import db

ROOT = Path(__file__).resolve().parent.parent
PRODUCTS_CSV = ROOT / "data" / "products.csv"
LOG_DIR = ROOT / "logs"

PAUSE_RANGE = (3, 5)      # seconds to wait between pages
PAGE_TIMEOUT_MS = 45_000
SELECTOR_TIMEOUT_MS = 15_000


# --------------------------------------------------------------------------
# Number and text helpers
# --------------------------------------------------------------------------
def parse_tl_price(text):
    """Turn Turkish price text into a float. '1.249,90 TL' -> 1249.9, '37,95₺' -> 37.95.

    Returns None if no number can be found.
    """
    if text is None:
        return None
    # 1. keep only digits, dots and commas (drops 'TL', '₺', spaces, letters)
    s = re.sub(r"[^\d.,]", "", str(text))
    s = s.strip(".,")
    if not s:
        return None
    if "." in s and "," in s:
        # 2. both present: dots are thousands separators, the comma is the decimal point
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        # 3. only a comma: it is the decimal point ('37,95')
        s = s.replace(",", ".")
    elif "." in s:
        # 4. only dots: '1.249' is thousands, '37.95' is a decimal (some sites use it)
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


SIZE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?\s*(?:x|X)\s*)?\d+(?:[.,]\d+)?\s*(?:kg|gr|g|lt|l|ml|cl|adet|'?li|'?lı)\b"
    r"|\b(?:kg|lt|l)\s*$", re.IGNORECASE)


def extract_size_text(name):
    """Pull the package size out of a product name, e.g. 'Filiz Spagetti 500 G' -> '500 G'."""
    if not name:
        return None
    m = None
    for m in SIZE_RE.finditer(name):
        pass  # keep the last match: size is normally at the end of the name
    return m.group(0).strip() if m else None


# --------------------------------------------------------------------------
# Per-chain extraction. Each function runs inside the page and returns a dict:
#   name, price_text, price (optional number), regular_text, on_sale, in_stock, raw
# --------------------------------------------------------------------------
JS_HELPERS = "const T = e => e ? e.innerText.replace(/\\s+/g,' ').trim() : null;"

JS_MIGROS = """() => { %s
  const w = document.querySelector('.name-price-wrapper');
  if (!w) return {found: false};
  const pc = w.querySelector('.price-container');
  const main = pc && (pc.querySelector('.single-price-amount') || pc.querySelector('.price'));
  const old = pc && pc.querySelector('.price-no-discount, del, s, [class*="old-price" i], [class*="strike" i], [class*="crossed" i]');
  const money = pc && pc.querySelector('.sale-price');   // Migros "Money" loyalty price
  const hasBtn = [...document.querySelectorAll('button')].some(b => /sepete ekle/i.test(b.innerText));
  const soldOut = /tükendi|stokta yok/i.test(T(w.parentElement) || '');
  return {found: true, name: T(w.querySelector('h1')), price_text: T(main), regular_text: T(old),
          promo_text: T(money), in_stock: hasBtn && !soldOut, raw: T(pc)};
}""" % JS_HELPERS

JS_CARREFOURSA = """() => { %s
  let offer = null;
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const j = JSON.parse(s.textContent);
      const items = Array.isArray(j) ? j : [j];
      for (const it of items) if (it['@type'] === 'Product' && it.offers) {
        offer = Array.isArray(it.offers) ? it.offers[0] : it.offers; }
    } catch (e) {}
  }
  const cont = document.querySelector('.pd-price-cont');
  const disc = document.querySelector('.dis-price-cont .item-price');
  const main = cont && cont.querySelector('.item-price');
  const old = cont && cont.querySelector('del, s, .old-price, [class*="old-price" i], [class*="strike" i]');
  const h1 = document.querySelector('h1');
  return {found: !!(offer || main), name: T(h1),
          price: offer ? offer.price : null,
          price_text: T(disc) || T(main),
          regular_text: T(disc) ? T(main) : T(old),
          in_stock: offer ? /InStock/i.test(offer.availability || '') : null,
          raw: T(cont)};
}""" % JS_HELPERS

JS_SOK = """() => { %s
  const now = document.querySelector('[data-testid="discountedPrice"]');
  const was = document.querySelector('[data-testid="price"]');  // only shown when discounted
  const hasBtn = [...document.querySelectorAll('button')].some(b => /sepete ekle/i.test(b.innerText));
  return {found: !!now, name: T(document.querySelector('h1')), price_text: T(now),
          regular_text: T(was), in_stock: hasBtn,
          raw: [T(was), T(now)].filter(Boolean).join(' | ')};
}""" % JS_HELPERS

CHAINS = {
    "migros": {"js": JS_MIGROS, "wait_for": ".name-price-wrapper .price-container"},
    "carrefoursa": {"js": JS_CARREFOURSA, "wait_for": ".pd-price-cont"},
    "sok": {"js": JS_SOK, "wait_for": '[data-testid="discountedPrice"]'},
}


def extract_migros(page):
    return _extract(page, "migros")


def extract_carrefoursa(page):
    return _extract(page, "carrefoursa")


def extract_sok(page):
    return _extract(page, "sok")


EXTRACTORS = {"migros": extract_migros, "carrefoursa": extract_carrefoursa, "sok": extract_sok}


def _extract(page, chain):
    cfg = CHAINS[chain]
    try:
        page.wait_for_selector(cfg["wait_for"], timeout=SELECTOR_TIMEOUT_MS, state="attached")
    except Exception:
        pass  # the page may simply have no price (e.g. sold out); we check below
    return page.evaluate(cfg["js"])


def to_observation(chain, data):
    """Convert the raw dict from the page into the fields we store."""
    if not data or not data.get("found"):
        return {"status": "missing", "in_stock": None}
    price = data.get("price")
    price = float(price) if price not in (None, "") else parse_tl_price(data.get("price_text"))
    regular = parse_tl_price(data.get("regular_text"))
    promo = parse_tl_price(data.get("promo_text")) if data.get("promo_text") else None
    on_sale = bool((regular and price and regular > price) or promo)
    raw = data.get("raw") or data.get("price_text")
    return {
        "status": "ok" if price is not None else "missing",
        "price": price,
        "regular_price": regular if regular else None,
        "on_sale": on_sale,
        "in_stock": data.get("in_stock"),
        "size_text": extract_size_text(data.get("name")),
        "raw_price_text": raw,
    }


# --------------------------------------------------------------------------
# Browser handling
# --------------------------------------------------------------------------
def dismiss_cookie_banner(page):
    """Choose the most privacy-preserving option if a cookie banner shows."""
    for label in ("Tümünü Reddet", "Reddet", "Sadece Gerekli Olanlar"):
        try:
            btn = page.get_by_role("button", name=label)
            if btn.count() and btn.first.is_visible():
                btn.first.click(timeout=2000)
                return
        except Exception:
            pass


class BlockedError(Exception):
    """The site showed a bot check instead of the product page."""


BLOCK_TITLES = ("attention required", "just a moment")  # Cloudflare check pages


def check_not_blocked(response, page):
    """Raise BlockedError if the site refused us (we never try to get around it)."""
    title = page.title()
    if (response and response.status == 403) or any(t in title.lower() for t in BLOCK_TITLES):
        status = response.status if response else "?"
        raise BlockedError(f"blocked by bot check (HTTP {status}, title: {title!r})")


def scrape_one(page, chain, url):
    """Load a page (one retry on failure) and return the extracted data dict."""
    last_err = None
    for attempt in (1, 2):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            check_not_blocked(response, page)
            dismiss_cookie_banner(page)
            return EXTRACTORS[chain](page)
        except BlockedError:
            raise  # don't retry a block: it is saved as an error straight away
        except Exception as e:  # noqa: BLE001 - we really do want to catch everything here
            last_err = e
            logging.warning("attempt %d failed for %s: %s", attempt, url, e)
            time.sleep(2)
    raise last_err


def setup_logging():
    LOG_DIR.mkdir(exist_ok=True)
    logfile = LOG_DIR / f"scrape_{db.today_str()}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(logfile, encoding="utf-8"),
                                  logging.StreamHandler()])
    return logfile


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", choices=list(CHAINS), help="only this chain")
    ap.add_argument("--limit", type=int, help="only the first N products per chain")
    ap.add_argument("--force", action="store_true", help="scrape even if already done today")
    args = ap.parse_args()

    setup_logging()
    db.init_db()
    df = pd.read_csv(PRODUCTS_CSV, dtype=str)
    if args.chain:
        df = df[df["chain"] == args.chain]
    unknown = set(df["chain"]) - set(CHAINS)
    if unknown:
        logging.warning("No extractor for chains %s - skipping them", unknown)
        df = df[df["chain"].isin(CHAINS)]
    if args.limit:
        df = df.groupby("chain", group_keys=False).head(args.limit)

    from playwright.sync_api import sync_playwright  # imported here so tests don't need it

    counts, per_chain = Counter(), {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="tr-TR", timezone_id="Europe/Istanbul",
                                      viewport={"width": 1366, "height": 900})
        page = context.new_page()
        first = True
        for row in df.itertuples():
            if not args.force and db.already_done_today(row.url):
                counts["skipped"] += 1
                continue
            if not first:
                time.sleep(random.uniform(*PAUSE_RANGE))
            first = False
            try:
                data = scrape_one(page, row.chain, row.url)
                obs = to_observation(row.chain, data)
                db.save_observation(row.product_id, row.chain, row.url, **obs)
                status = obs["status"]
                logging.info("%s %s %s -> %s %s", row.product_id, row.chain, status,
                             obs.get("price"), obs.get("raw_price_text"))
            except Exception as e:  # one broken page must never stop the run
                status = "error"
                logging.error("%s %s ERROR %s", row.product_id, row.chain, e)
                db.save_observation(row.product_id, row.chain, row.url, status="error",
                                    error_message=str(e)[:500])
            counts[status] += 1
            per_chain.setdefault(row.chain, Counter())[status] += 1
        browser.close()

    total = counts["ok"] + counts["missing"] + counts["error"]
    logging.info("SUMMARY ok=%d missing=%d error=%d skipped(already done today)=%d",
                 counts["ok"], counts["missing"], counts["error"], counts["skipped"])
    for chain, c in per_chain.items():
        logging.info("  %-12s ok=%d missing=%d error=%d", chain, c["ok"], c["missing"], c["error"])
    if total:
        bad = (counts["missing"] + counts["error"]) / total
        logging.info("Missing+error rate: %.1f%%", 100 * bad)


if __name__ == "__main__":
    main()
