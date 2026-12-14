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

### 2026-10-20/21 — checked again on this Mac with headless Playwright (P001, Filiz Spaghetti 500 g)
- **Migros:** HTTP 200. The `WebPage` JSON-LD *does* contain the price, nested:
  `mainEntity.offers.itemOffered[0].offers.price` = `"37.95"`, `availability` = `InStock`.
  The visible `.price` text (`37,95 TL`) matched.
- **CarrefourSA:** **blocked**. HTTP 403, title "Attention Required! | Cloudflare". In my own Chrome
  the page loads fine: JSON-LD `"price": 37.95`, `InStock`, visible `span.item-price.js-variant-price`,
  no old price. Changing the delivery address did not change the price.
  Per CLAUDE.md we do not try to get around the block; the scraper saves these pages as `error`.
- **ŞOK:** HTTP 200, no JSON-LD. Main price `36,50₺` sits in a `CPriceBox-module_price…` span; boxes that
  also have the `productCardPrice` class are recommended products (`17,00₺`). The Next.js data in the page
  also has `{"value":36.5,"currency":"TRY"}`.

## 2026-10-21 — CarrefourSA and A101 dropped
- CarrefourSA and A101 both answer our headless browser with a Cloudflare bot check (HTTP 403,
  `cf-mitigated: challenge`); retried on two different times of day, same result. We do not try to get around it.
- Decision: the index uses **Migros and ŞOK only**.
- Removed their 41 rows from `data/products.csv` (30 CarrefourSA, 11 A101) and their 96 error rows
  from `data/prices.db`; removed the CarrefourSA extractor from `src/scraper.py`.
- If a row for a chain without an extractor is ever added to products.csv again, the scraper logs a warning
  and skips it instead of visiting the page.
- The earlier notes above about CarrefourSA are kept as history.

## Decisions
- `price` = the price any shopper sees (no loyalty card). Loyalty prices are kept only in `raw_price_text`.
- Missing page/price is stored as `missing`; failed loads as `error`.
- A bot-check page (HTTP 403 or a Cloudflare title) is saved as `error` straight away, with no retry.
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

## Phase 5 - cleaning decisions (written BEFORE the cleaning code)
Four judgement calls. I made them myself; the reasons are below so I can defend them later.
Data on the day I wrote this: one scrape day (2026-10-21), Migros 36 + ŞOK 23 products.

### 1. Sale prices - compute both, index on the price paid
- **Main index = `price`**, the shelf price any shopper pays at the till. TÜİK also records the price
  actually charged, and a household that buys while an item is discounted really does pay less.
  Ignoring discounts would make the index smoother than real life.
- **Also keep a "regular price" series** (the price without the discount), so I can later see how much
  of any move is promotions and how much is real price changes.
- **Two kinds of "on sale" exist in my data, and I treat them differently:**
  - ŞOK: a real shelf discount (old price crossed out, e.g. 175,00 -> 90,00). This is a genuine
    price paid, so it goes into the main index, and `regular_price` is the old price.
  - Migros: `price` is the normal shelf price; "Money ile 159,00 TL" is a price only for loyalty-card
    members. Not every shopper can get it, so it stays **out** of the index. I keep it in a separate
    `loyalty_price` column and the `on_sale` flag Migros sets is NOT a shelf discount. For Migros
    `regular_price` = `price`.
- Discounts are a real part of price level but make single days jumpy, which is why decision 3 exists.

### 2. Missing days - carry forward up to 3 days, then missing
- A page can fail for a harmless reason (site down, my Mac asleep or off at 20:00, a bot check). One
  empty day should not punch a hole in a chart, and a price rarely changes within a day or two.
- But carrying a price forward for weeks would pretend I know something I don't. 3 days covers a long
  weekend or a short outage; after that the day is `missing`.
- Carried values are marked `carried` with a counter, never mixed up with real observations, and they
  are never "guessed": they are the last real price. This keeps the rule in CLAUDE.md
  ("never guess a price") honest.
- Days when the scraper did not run at all count too (a calendar day with no data is a missing day).

### 3. Extreme jumps - flag above 50% in one day, check by hand
- A jump of more than 50% from one day to the next is much more likely a scraping mistake
  (wrong element, pack size changed, loose-produce unit changed) than a real price move.
- I do **not** delete or fix these automatically: I write them to a flag file and look at the page
  myself. Some will be real (a 50% discount ending), and automatic removal would hide those.
- The check is on the price per kg/L (the number the index uses), and it also flags when the package
  size on the page differs from the size in products.csv.

### 4. Product disappears - drop it and note it
- If a product-chain has had no price for 7 days in a row up to the latest data (3 days carried +
  4 more), it is treated as gone (discontinued or URL changed). It is dropped from the index from then
  on, its history is kept, and it is listed in `data/dropped_products.csv` so I know it happened.
- I do **not** try to substitute a similar product now: that is a hard problem (quality change,
  different pack) and doing it badly adds bias. Because the index will compare each product with
  itself day by day, a dropped product just stops contributing instead of distorting the rest.
- If it comes back later it simply re-enters.

### Unit prices
- `price per kg` for products sold in g or kg and `price per L` for ml or L (g/1000, ml/1000).
- **Size source (decision changed on 2026-10-21):** use the size printed on the page when it can be read;
  otherwise fall back to `data/products.csv`. Whenever the two differ, the day is written to
  `data/clean_flags.csv` as `size_mismatch` (the page size is the one used).
- `data/clean_prices.csv` columns: date, product_id, chain, category, price_paid, regular_price,
  size_value, size_unit, price_per_unit, carried_forward, flagged. A one-day change above 50% in
  `price_per_unit` sets `flagged`; `carried_forward` marks a price copied from an earlier day (max 3 days).
- Found while adapting: with pandas 3 an empty text cell is `NaN`, which crashed `loyalty_price`; fixed.

## Phase 6 — category weights (data/weights.csv), filled on 2026-12-01
- **Source:** TÜİK, "Tüketici Fiyat Endeksi Metodoloji Dokümanı 2026", Ek-1 "TÜFE Mal ve Hizmet Sepeti ve
  Ağırlıklar, 2026" [2025=100], COICOP 2018 (PDF pages 48–51), downloaded from TÜİK's data portal
  (veriportali.tuik.gov.tr). Weights are % of the whole CPI, for the year 2026.
- Checks: the group weights add up to the published totals (Gıda 011 = 22.1040, Gıda ve alkolsüz içecekler
  01 = 24.4444), and each group's subclasses add up to the group.
- **Mapping (our category -> TÜİK code, weight %):** cereals -> 0111 Tahıllar ve tahıl ürünleri (4.4505);
  dairy -> 0114 Süt, süt ürünleri ve yumurtalar (3.2758); oils -> 0115 Sıvı ve katı yağlar (1.4020);
  fruit_veg -> 0116 Meyveler (2.2924) + 0117 Sebzeler ve bakliyat (3.4432); sugar_sweets -> 0118 Şeker,
  şekerlemeler ve tatlılar (1.5254); drinks -> 012 Alkolsüz içecekler (2.3404); meat_fish -> 0113 Balıklar
  ve diğer su ürünleri only (0.3777).
- **Judgement calls:**
  - meat_fish holds only canned tuna, so it gets the fish weight, not meat. Giving it the meat weight (0112,
    4.6082) would let one tuna price drive about a fifth of the index.
  - Meat (0112) and ready-made/other food (0119, 0.7287) have no products in our basket and are left out.
    The basket covers 19.1074 of 24.4444 CPI points (78.2% of food and non-alcoholic beverages).
  - The weights were rescaled to sum to 1 over the covered categories (column `weight`); the original TÜİK
    percentages are kept in `tuik_weight_pct`.
  - The chocolate wafer is in sugar_sweets in products.csv; in COICOP 2018 biscuits and wafers sit under
    bread and bakery (01113). Left as it is.

## 2026-12-14 — data fixes before the November comparison
- **"İyi Fiyat" parser fix:** Migros shows some prices in an "İyi Fiyat" (good price) box, e.g. "İyi Fiyat 230,00 TL".
  The scraper did not read the price from that box, so 75 days (7 products, incl. tea, loose produce, water and the
  Ülker milk chocolate) were saved as `missing`. `scraper.py` now reads the price from the box text (with a test), and
  `src/fix_iyi_fiyat.py --apply` recovered the 75 prices from the stored `raw_price_text` (backup of the database
  kept locally as `data/prices.db.bak-2026-12-14`, not in git). These are real printed prices, not guesses.
- **Product selection (`src/select_products.py`):** a product (one product in one chain) goes into the index only if
  it has a valid price on the base day and on at least 80% of days; valid = status ok, in stock, price recorded.
  51 of 59 kept; the 8 left out were mostly often out of stock (e.g. Ülker milk chocolate, block margarines).
  `index.py` uses `data/selected_products.csv` when it exists.
- **Effect:** November vs October (monthly averages) moved from +0.08% to **-0.93%**; TÜİK +2.24%.
- **Gap analysis** (`notebooks/05_november_gap.ipynb`): promotions are the clearest reason (regular prices instead
  of discounted ones: +0.64%, about 1.6 points of the 3.2-point gap); leaving out fruit and vegetables changes little
  (-0.68%); selection about 1 point; my October is only 21–31 Oct. A first version removed only loose produce, which
  left tomato paste and purée carrying the whole fruit-and-vegetable weight; that was wrong and was replaced.
- Open: ŞOK tomato purée showed an "old price" of 67.50 (selling at 29.95) on 28 and 30 Nov, probably a misread; left
  as recorded. ŞOK occasionally shows a bot check ("Just a moment...", 12 times); these are saved as errors.
