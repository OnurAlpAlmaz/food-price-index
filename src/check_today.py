"""One-screen summary of today's scraper run.

Shows how many products are ok / missing / error per chain, and lists products
that have been 'missing' for 3 or more days in a row. Read-only: it never
changes the database.

Usage:
    python src/check_today.py
"""
import csv
import sqlite3
from collections import Counter
from datetime import date, timedelta

import db

MIN_STREAK_DAYS = 3
STATUSES = ("ok", "missing", "error")


def connect_read_only(db_path=db.DB_PATH):
    """Open the database without any ability to change it."""
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def load_basket(products_csv=db.ROOT / "data" / "products.csv"):
    """Return {(product_id, chain): name} for every product we plan to scrape."""
    with open(products_csv, newline="", encoding="utf-8") as f:
        return {(r["product_id"], r["chain"]): r["name"] for r in csv.DictReader(f)}


def daily_results(conn):
    """Return {(product_id, chain, date): status}, using the LAST row of each day.

    A product can have several rows in one day (for example an error that was
    retried later); the last one is what counts.
    """
    rows = conn.execute(
        """SELECT o.product_id, o.chain, o.date, o.status
           FROM observations o
           JOIN (SELECT MAX(id) AS last_id FROM observations
                 GROUP BY product_id, chain, date) m ON o.id = m.last_id"""
    )
    return {(p, c, d): s for p, c, d, s in rows}


def missing_streaks(results, basket, today, min_days=MIN_STREAK_DAYS):
    """Return [(chain, product_id, name, days)] for products 'missing' >= min_days in a row.

    The streak counts back from today (or from yesterday if today has not run yet)
    and stops at the first day that is not 'missing' (ok, error, or no data).
    """
    found = []
    for (product_id, chain), name in basket.items():
        day = today if (product_id, chain, today.isoformat()) in results else today - timedelta(days=1)
        days = 0
        while results.get((product_id, chain, day.isoformat())) == "missing":
            days += 1
            day -= timedelta(days=1)
        if days >= min_days:
            found.append((chain, product_id, name, days))
    return sorted(found, key=lambda f: (-f[3], f[0], f[1]))


def render(conn, basket, today):
    results = daily_results(conn)
    today_s = today.isoformat()
    last_run = conn.execute(
        "SELECT MAX(scraped_at) FROM observations WHERE date = ?", (today_s,)).fetchone()[0]

    # chain -> counts of ok / missing / error / "not run yet today"
    per_chain = {}
    for (product_id, chain) in basket:
        status = results.get((product_id, chain, today_s), "not run")
        per_chain.setdefault(chain, Counter())[status] += 1

    lines = [f"Food price index - check for {today_s}", "=" * 50]
    if last_run:
        lines.append(f"Last scrape today: {last_run[11:19]}")
    else:
        lines.append("No scrape has run today yet.")
    lines += ["", f"{'chain':<12}{'ok':>6}{'missing':>9}{'error':>7}{'not run':>9}{'total':>7}",
              "-" * 50]
    total = Counter()
    for chain in sorted(per_chain):
        c = per_chain[chain]
        total.update(c)
        lines.append(f"{chain:<12}{c['ok']:>6}{c['missing']:>9}{c['error']:>7}"
                     f"{c['not run']:>9}{sum(c.values()):>7}")
    lines += ["-" * 50,
              f"{'ALL':<12}{total['ok']:>6}{total['missing']:>9}{total['error']:>7}"
              f"{total['not run']:>9}{sum(total.values()):>7}"]
    if sum(total.values()):
        bad = total["missing"] + total["error"]
        lines.append(f"Missing + error: {bad} of {sum(total.values())} "
                     f"({100 * bad / sum(total.values()):.1f}%)")

    # Today's problems, so you can see which products to look at.
    problems = [(chain, pid, basket[(pid, chain)], results[(pid, chain, today_s)])
                for (pid, chain) in basket
                if results.get((pid, chain, today_s)) in ("missing", "error")]
    if problems:
        lines += ["", "Problems today:"]
        lines += [f"  {s:<8}{chain:<8}{pid}  {name}" for chain, pid, name, s in sorted(problems)]

    streaks = missing_streaks(results, basket, today)
    lines += ["", f"Missing {MIN_STREAK_DAYS}+ days in a row:"]
    if streaks:
        lines += [f"  {days:>3} days  {chain:<8}{pid}  {name}" for chain, pid, name, days in streaks]
    else:
        lines.append("  none")
    return "\n".join(lines)


def main():
    today = date.fromisoformat(db.today_str())
    with connect_read_only() as conn:
        print(render(conn, load_basket(), today))


if __name__ == "__main__":
    main()
