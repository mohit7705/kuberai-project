#!/usr/bin/env bash
# Checks the step 1 foundation. Exits non-zero on any failure.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"

"$PYTHON" -m pytest -q

"$PYTHON" - <<'PY'
from decimal import Decimal

from app.money import breakup_for_amount, format_grams, format_rupees

result = breakup_for_amount("500.00", "15000.00", Decimal("10.00"), Decimal("200000.00"))
actual = (
    format_rupees(result.taxable),
    format_rupees(result.gst),
    format_grams(result.grams),
)
if actual != ("485.44", "14.56", "0.0323"):
    raise SystemExit(f"Money check failed: {actual}")
print("Money check passed:", actual)
PY
