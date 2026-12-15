"""Commercial Bank of Ceylon PLC official exchange rates fetcher.

Source: Official Commercial Bank Rates & Tariffs HTML table (`combank.lk/rates-tariff`).
Columns: [Currency, Notes Buy, Notes Sell, Cheques Buy, Cheques Sell, TT Buy, TT Sell]
"""

import re
from bs4 import BeautifulSoup

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

PAGE_URL = "https://www.combank.lk/rates-tariff"


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_scrape"

    async def fetch(self) -> ExchangeRatesPayload:
        async with self.get_client(verify=False) as client:
            resp = await client.get(PAGE_URL)
            resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        target_table = None
        effective_date: str | None = None

        for table in soup.find_all("table"):
            txt = table.get_text(" ", strip=True)
            if "Exchange Rates" in txt and "Telegraphic Transfers" in txt and "US DOLLARS" in txt.upper():
                target_table = table
                m = re.search(r"as at\s+(\d{4}-\d{2}-\d{2})", txt, re.IGNORECASE)
                if m:
                    effective_date = m.group(1).strip()
                break

        if target_table is None:
            raise ValueError("Could not locate Commercial Bank exchange rates table")

        rates: dict[str, CurrencyRate] = {}
        for tr in target_table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if len(cells) < 7:
                continue

            iso = resolve_currency_code(cells[0])
            if not iso:
                continue

            notes_buy = parse_float(cells[1])
            notes_sell = parse_float(cells[2])
            od_buy = parse_float(cells[3])
            od_sell = parse_float(cells[4])
            tt_buy = parse_float(cells[5])
            tt_sell = parse_float(cells[6])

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
            institution="Commercial Bank of Ceylon PLC",
            institution_code="COMBANK",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_scrape",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/combank")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
