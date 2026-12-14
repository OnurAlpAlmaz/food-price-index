# Food Price Index for Istanbul (online supermarkets)

A small research project that builds a **daily food price index** from prices on two online supermarkets in
Istanbul (Migros and ŞOK) and compares it with the official food inflation figure from TÜİK, Turkey's
statistics office. It also compares three standard index formulas (Carli, Dutot and Jevons) on the same data.

**Data period:** 21 October 2026 (base day = 100) to 13 December 2026, one scrape per day.
**Basket:** 59 products (36 at Migros, 23 at ŞOK) in 7 food categories; the index uses the 51 with a valid price on at
least 80% of days, weighted with TÜİK's 2026 CPI weights.

## Main results (so far)

- **November** (monthly average vs October's, as TÜİK measures it): my index **−0.9%**, TÜİK's food and
  non-alcoholic beverages **+2.2%**. My October covers only 21–31 October.
- **Why the gap:** promotions are the clearest cause. With regular (undiscounted) prices my index rises **+0.6%**,
  about half the gap. Fresh produce matters less (about 0.25 points); the partial October and a small online basket
  with no fresh meat are the likely rest. Details: `notebooks/05_november_gap.ipynb`.
- On 13 Dec the weighted index was **99.6**; Carli 100.3, Jevons 99.3. Carli was never below Jevons, as the AM–GM
  inequality requires. No package size changed during the period (no shrinkflation observed).

![Carli, Dutot and Jevons indices, 21 Oct = 100](figures/index_formulas.png)

## How to run it

Needs Python 3.15 on macOS or Linux. From the project folder:

```bash
python3.15 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # PyYAML (for Jupyter) may need to build from source on 3.15
playwright install chromium
```

| Step | Command | Output |
|---|---|---|
| 1. Collect today's prices | `python src/scraper.py` (`--chain migros`, `--limit 3` for a test) | `data/prices.db` |
| 2. Check today's run | `python src/check_today.py` | summary on screen |
| 3. Clean, price per kg/L | `python src/clean.py` | `data/clean_prices.csv` |
| 4. Choose reliable products | `python src/select_products.py` | `data/selected_products.csv` |
| 5. Build the index | `python src/index.py` | `data/index_results.csv` |
| 6. Charts and comparison | open the notebooks in `notebooks/` and run all cells | `figures/*.png` |

The daily scrape runs automatically with macOS launchd (`launchd/`, `run_scraper.sh`). Tests: `python -m pytest`
(needs `pip install pytest`).

## Folder structure

```
src/         scraper.py, clean.py, select_products.py, index.py, check_today.py, price_changes.py,
             fix_iyi_fiyat.py (one-off data repair), db.py, inspect_page.py
tests/       tests for the scraper, cleaning, the index (including a hand-calculated example) and the database
notebooks/   01 explore, 02 index charts, 03 comparison with TÜİK, 04 shrinkflation, 05 November gap analysis
data/        products.csv (the basket), weights.csv (TÜİK weights), tuik_food.csv, selected_products.csv,
             index_results.csv
figures/     charts used in the report
AI_LOG.md    decisions, sources and how AI tools were used
```

## Methods and limits, in brief

Prices are converted to price per kg or litre. A missing day is filled with the last real price for up to 3 days.
Category indices use Jevons (geometric mean of price changes) and are combined with TÜİK's 2026 weights.
Limits: under eight weeks of data, two online chains in one city, no fresh meat, no quantities bought.

**Scraping ethics:** one visit per product per day with pauses, no logging in, robots.txt respected. CarrefourSA
and A101 were dropped because their sites block automated browsers. The raw price database is not published.

Sources: [TÜİK CPI methodology 2026, Annex 1 (weights)](https://veriportali.tuik.gov.tr/api/tr/data/downloads?t=r&p=BfoX9pFTLHGZrAqXytEEdQqL9Mj9Su2QECqEXOyEKM5v7Vow4oxbmEHVdYjwbavd0nVSD0SRu2FSpEIDfn42CDthfWyqnsXYhJZayD1Y0zxUwY32gvv9WuP5HeEkEg1R) ·
TÜİK CPI press releases [October](https://veriportali.tuik.gov.tr/en/press/58291) and
[November 2026](https://veriportali.tuik.gov.tr/en/press/58299).
