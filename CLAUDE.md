# Food Price Index (Turkey)

## What this project is
A small personal project that tracks online supermarket prices in Istanbul to build
a daily food price index, and compares it with the official TÜİK food CPI.
Chains: Migros, ŞOK (CarrefourSA and A101 were dropped: their sites block automated
browsers, and we do not try to get around that). Delivery location: Kadıköy, Istanbul
(keep it the same for every chain).

## Project layout
- `data/products.csv`: the basket. One row per product per chain.
  Columns: product_id, category, name, brand, size, unit, chain, url.
- `data/prices.csv`: collected prices (to be created by the scraper).
- `scraper/`: code that reads products.csv and records prices.
- `analysis/`: index calculation and charts.

## How to work with me
- I am a beginner at coding. Explain what you are about to do in plain English
  before you do it, and keep explanations short.
- Make small changes and run them. Do not rewrite whole files unless asked.
- Ask before installing packages, deleting files, or changing data/products.csv.
- Prefer Python with simple libraries (requests, pandas). Keep code readable and commented.
- Never commit secrets, API keys or personal data.
- Be polite to websites: one request at a time, a short pause between requests,
  no logging in, and no attempts to get around blocks or CAPTCHAs.
- If a product page fails or the price is missing, record it as missing. Never guess a price.

## Data rules
- Prices are in Turkish lira (TRY), stored as numbers with a dot decimal (37.95), no currency symbol.
- Always store the date and time of collection (ISO format, Europe/Istanbul).
- Compute price per kg or per L from `size` and `unit`, so different pack sizes can be compared.
- Keep the package size exactly as printed on the product page.
- Some items are matched loosely across chains (for example loose produce and a few
  near-identical products). Do not treat those as exact same-product comparisons.

## Commands
- Run the scraper: (to be added)
- Clean the data and compute unit prices: `python src/clean.py` (from the project folder; tests: `tests/test_clean.py`)
- Run the analysis: (to be added)
