"""One read-only call to the live gold price provider. Nothing is bought."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.live_price import PriceError  # noqa: E402
from app.price import build_price_service  # noqa: E402


def main() -> int:
    service = build_price_service(load_settings())
    if not service.live:
        print("FAILED: PRICE_SOURCE is not live")
        return 1
    try:
        reading = service.source.fetch()
    except PriceError as error:
        print(f"FAILED: {error.category}")
        return 1
    print(f"24K INR per gram (indicative): {reading.rate_per_gram}")
    print(f"22K INR per gram (indicative): {reading.rate_22k_per_gram}")
    print(f"Provider timestamp: {reading.source_timestamp.isoformat()}")
    print(f"Provider delay: {reading.delay_seconds // 60} minutes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
