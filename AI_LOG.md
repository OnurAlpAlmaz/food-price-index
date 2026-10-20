# AI log

Notes on how the AI-assisted parts of this project were done, and what I learned.

## Phase 3A - where each chain shows its price
Inspected in the built-in browser (the cloud workspace cannot reach these shops).

| Chain | JSON-LD? | Where the price lives | Notes |
|---|---|---|---|
| migros | Only a `WebPage` block, no price | `.name-price-wrapper .price-container .price` (text like `37,95 TL`) | Page is rendered by JavaScript (Angular), so a real browser is needed. Discounted items show `Money'siz Fiyatı` (the public price) plus a separate `.sale-price` ("Money ile ...") for loyalty members. I store the public price as `price`; the Money price only sets `on_sale`. Unit price like `(75,90 TL/Kg)` sits under it. |
| carrefoursa | Yes: `Product` with `offers.price` and `availability` | JSON-LD, also `.pd-price-cont .item-price` | Easiest chain. Price is a number (`37.95`), stock is `schema.org/InStock`. Some items say "CarrefourSA Kart ile" (card price) - not yet separated. Markup for a struck-through regular price not yet seen; the code guesses. |
| sok | No | `[data-testid="discountedPrice"]` (text like `36,50₺`) | `[data-testid="price"]` appears only when discounted and holds the old price. A cookie banner appears ("Tümünü Reddet" = decline all). Search is a Next.js server action, but product pages contain the price in the HTML. |

All three show prices without logging in. None asked for a delivery district.

## Decisions
- `price` = the price any shopper sees (no loyalty card). Loyalty prices are kept only in `raw_price_text`.
- Missing page/price is stored as `missing`; failed loads as `error`.
- `already_done_today`: a URL with an `ok` or `missing` row for today is skipped; `error` rows are retried.

## Testing done
- `tests/test_basics.py` (price parsing, size parsing, database, de-duplication) passes.
- The three JavaScript extractors were run on live pages in a browser: Migros (normal, Money-discounted, per-kg), CarrefourSA (JSON-LD), ŞOK (normal and discounted). They returned the right prices.
- The full Playwright run was NOT done by the AI (no network access to the shops from its sandbox). Run it yourself: see README steps below.

## How to run
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python src/scraper.py --limit 3      # quick test
python src/scraper.py                # full run
```
