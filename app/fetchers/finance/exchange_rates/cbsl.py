"""Central Bank of Sri Lanka (CBSL) official daily indicative & buying/selling rates.

This module also serves as the cross-bank sanity reference for all Sri Lankan
commercial bank exchange rate fetchers.
"""

import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

CBSL_CURRENCIES = ["USD", "GBP", "EUR", "AUD", "JPY", "CNY"]


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_scrape"

    async def fetch(self) -> ExchangeRatesPayload:
        rates: dict[str, CurrencyRate] = {}

        async with self.get_client(verify=False) as client:
            for iso in CBSL_CURRENCIES:
                url = f"https://www.cbsl.gov.lk/cbsl_custom/charts/{iso.lower()}/indexsmall.php"
                resp = await client.get(url)
                resp.raise_for_status()

                soup = BeautifulSoup(resp.text, "html.parser")
                text = soup.get_text(separator=" ", strip=True)

                ind_match = re.search(r"Indicative\s+(\d+(?:\.\d+)?)", text, re.IGNORECASE)
                buy_match = re.search(r"Buy\s+(\d+(?:\.\d+)?)", text, re.IGNORECASE)
                sell_match = re.search(r"Sell\s+(\d+(?:\.\d+)?)", text, re.IGNORECASE)

                indicative = parse_float(ind_match.group(1)) if ind_match else None
                buying = parse_float(buy_match.group(1)) if buy_match else None
                selling = parse_float(sell_match.group(1)) if sell_match else None

                if buying and selling:
                    rates[iso] = CurrencyRate(
                        tt_buying=buying,
                        tt_selling=selling,
                        indicative=indicative,
                    )

        if "USD" not in rates:
            raise ValueError("Failed to extract USD rate from CBSL")

        return ExchangeRatesPayload(
            institution="Central Bank of Sri Lanka",
            institution_code="CBSL",
            institution_type="central_bank",
            effective_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            verification_mode="live_scrape",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/cbsl")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
