# AI log

## 2026-10-20 — Step 3A: where each chain shows its price

Tested with `src/inspect_page.py` on product P001 (Filiz Spaghetti 500 g), one page per chain,
headless Chromium, no login, pause between pages.

### Migros — easy (JSON-LD)
- HTTP 200. One `application/ld+json` block.
- Price: `mainEntity.offers.itemOffered[0].offers.price` → `"37.95"` (already dot decimal), `priceCurrency: "TRY"`.
- Stock: `...offers.availability` → `https://schema.org/InStock`.
- No regular/sale price in the JSON-LD; check the visible page for a crossed-out price when an item is on sale.
- Visible text has ~80 other prices (recommendations, basket), so don't use "first price on the page".

### CarrefourSA — blocked
- HTTP 403, page title "Attention Required! | Cloudflare" (bot check). No price data.
- Per CLAUDE.md we do not try to get around blocks. Open question: how to collect CarrefourSA
  (e.g. record as status "error" for now, or find an allowed source).
- Checked by hand in normal Chrome (same day): page loads fine for a person.
  - Price shown: 37,95, no crossed-out old price.
  - JSON-LD exists: `"price": 37.95` (a number), `"priceCurrency": "TRY"`,
    `"availability": "https://schema.org/InStock"`.
  - Visible HTML: `span.item-price.js-variant-price`.
  - Changing the delivery address did not change the price.
- So if we are ever allowed in, JSON-LD is the clean source, same as Migros.

### ŞOK — visible HTML, no JSON-LD
- HTTP 200. No JSON-LD.
- Price: `span.CPriceBox-module_price__…` inside a `div.CPriceBox-module_cPriceBox__…` that does **not**
  also have the `productCardPrice` class (those are recommended products). Text `36,50₺` (comma decimal, no space).
- Same price is also in the page's embedded Next.js data: `{"value":36.5,"text":"36,50","currency":"TRY"}`.
- Class names end in random-looking suffixes (`__bYk-c`); match on the start (`CPriceBox-module_price`) because
  the suffix may change when the site is updated.
- Stock: one "Sepete Ekle" (add to cart) button was present.

### Not checked yet
- Delivery location: we did not choose Kadıköy on any site, so these are each site's default prices.
