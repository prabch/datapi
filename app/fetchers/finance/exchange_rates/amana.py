"""Amãna Bank PLC official exchange rates fetcher.

Source: Official Amãna Bank Exchange Rates HTML table (`amanabank.lk/business/treasury/exchange-rates.html`).
Columns: [Currency, Bank Buying, Bank Selling, Currency Selling]
"""

import re
from bs4 import BeautifulSoup

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

PAGE_URL = "https://www.amanabank.lk/business/treasury/exchange-rates.html"


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_scrape"

    async def fetch(self) -> ExchangeRatesPayload:
        async with self.get_client(verify=False) as client:
            resp = await client.get(PAGE_URL)
            resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        table = soup.find("table")
        if table is None:
            raise ValueError("Could not locate Amãna Bank exchange rates table")

        page_text = soup.get_text(" ", strip=True)
        effective_date: str | None = None
        # Page renders date as e.g. "15<sup>th</sup> December 2026"
        m = re.search(
            r"\b(\d{1,2}\s*(?:st|nd|rd|th)?\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+202\d)\b",
            page_text,
            re.IGNORECASE,
        )
        if m:
            effective_date = m.group(1).strip()

        rates: dict[str, CurrencyRate] = {}
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if len(cells) < 3:
                continue

            iso = resolve_currency_code(cells[0])
            if not iso:
                continue

            tt_buy = parse_float(cells[1])
            tt_sell = parse_float(cells[2])
            notes_sell = parse_float(cells[3]) if len(cells) >= 4 else None

            if any((tt_buy, tt_sell, notes_sell)):
                rates[iso] = CurrencyRate(
                    tt_buying=tt_buy,
                    tt_selling=tt_sell,
                    notes_selling=notes_sell,
                )

        return ExchangeRatesPayload(
            institution="Amãna Bank PLC",
            institution_code="AMANA",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_scrape",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/amana")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
