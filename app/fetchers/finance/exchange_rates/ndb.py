"""National Development Bank PLC (NDB) official exchange rates fetcher.

Source: Official NDB Bank Exchange Rates HTML table (`ndbbank.com/rates/exchange-rates`).
Columns: [Currency, Code, Notes Buy, Notes Sell, DD Buy, DD Sell, TT Buy, TT Sell]
"""

import re
from bs4 import BeautifulSoup

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

PAGE_URL = "https://www.ndbbank.com/rates/exchange-rates"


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
            raise ValueError("Could not locate NDB Bank exchange rates table")

        effective_date: str | None = None
        table_text = table.get_text(" ", strip=True)
        m = re.search(r"Last Updated On:\s*(\d{4}-\d{2}-\d{2})", table_text, re.IGNORECASE)
        if m:
            effective_date = m.group(1).strip()

        rates: dict[str, CurrencyRate] = {}
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if len(cells) < 8:
                continue

            iso = resolve_currency_code(cells[1]) or resolve_currency_code(cells[0])
            if not iso:
                continue

            notes_buy = parse_float(cells[2])
            notes_sell = parse_float(cells[3])
            od_buy = parse_float(cells[4])
            od_sell = parse_float(cells[5])
            tt_buy = parse_float(cells[6])
            tt_sell = parse_float(cells[7])

            if any((notes_buy, notes_sell, od_buy, od_sell, tt_buy, tt_sell)):
                rates[iso] = CurrencyRate(
                    notes_buying=notes_buy,
                    notes_selling=notes_sell,
                    od_buying=od_buy,
                    od_selling=od_sell,
                    tt_buying=tt_buy,
                    tt_selling=tt_sell,
                )

        return ExchangeRatesPayload(
            institution="National Development Bank PLC",
            institution_code="NDB",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_scrape",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/ndb")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
