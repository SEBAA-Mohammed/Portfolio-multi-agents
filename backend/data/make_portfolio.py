"""Generate seeded sample portfolio JSON files for portfolio-agents."""

from datetime import date, timedelta
import json
from pathlib import Path
import random

SEED = 42
START_DATE = date(2020, 1, 1)
END_DATE = date(2025, 12, 31)

# (symbol, sector, (min_price, max_price))
UNIVERSE: list[tuple[str, str, tuple[float, float]]] = [
    ("AAPL", "Technology", (80.0, 230.0)),
    ("MSFT", "Technology", (160.0, 440.0)),
    ("NVDA", "Technology", (15.0, 145.0)),
    ("JNJ", "Healthcare", (135.0, 185.0)),
    ("UNH", "Healthcare", (270.0, 600.0)),
    ("JPM", "Finance", (95.0, 240.0)),
    ("GS", "Finance", (180.0, 560.0)),
    ("XOM", "Energy", (35.0, 125.0)),
    ("COST", "Consumer", (290.0, 950.0)),
    ("NEE", "Utilities", (50.0, 95.0)),
]

SMALL_SYMBOLS = ("AAPL", "JNJ", "JPM")


def random_date(rng: random.Random, start: date, end: date) -> str:
    days_span = (end - start).days
    return (start + timedelta(days=rng.randint(0, days_span))).isoformat()


def build_portfolio(rng: random.Random) -> list[dict]:
    holdings: list[dict] = []
    for symbol, sector, (low, high) in UNIVERSE:
        quantity = rng.randint(5, 50)
        purchase_price = round(rng.uniform(low, high), 2)
        total_invested = round(quantity * purchase_price, 2)
        purchase_date = random_date(rng, START_DATE, END_DATE)
        holdings.append(
            {
                "symbol": symbol,
                "sector": sector,
                "quantity": quantity,
                "purchase_price": purchase_price,
                "total_invested": total_invested,
                "purchase_date": purchase_date,
            }
        )
    return holdings


def main() -> None:
    rng = random.Random(SEED)
    data_dir = Path(__file__).resolve().parent

    portfolio = build_portfolio(rng)
    small_portfolio = [h for h in portfolio if h["symbol"] in SMALL_SYMBOLS]

    portfolio_path = data_dir / "portfolio.json"
    small_portfolio_path = data_dir / "small_portfolio.json"

    with portfolio_path.open("w", encoding="utf-8") as f:
        json.dump(portfolio, f, indent=2)
        f.write("\n")

    with small_portfolio_path.open("w", encoding="utf-8") as f:
        json.dump(small_portfolio, f, indent=2)
        f.write("\n")

    print(f"Wrote {len(portfolio)} holdings to {portfolio_path}")
    print(f"Wrote {len(small_portfolio)} holdings to {small_portfolio_path}")


if __name__ == "__main__":
    main()
