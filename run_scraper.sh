#!/bin/bash
# Run the daily price scraper. launchd calls this file; you can also run it by hand:
#   ./run_scraper.sh

# Stop on the first error, and treat unset variables as mistakes.
set -eu

# The project folder (absolute path, because launchd does not start in your folder).
PROJECT_DIR="/Users/onuralpalmaz/food-price-index"
cd "$PROJECT_DIR"

# Use the Python inside .venv directly. There is no need to "activate" it:
# calling its python is enough, and packages are found automatically.
exec "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/src/scraper.py"
