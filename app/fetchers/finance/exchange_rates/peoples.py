"""People's Bank official exchange rates fetcher.

Source: Official People's Bank Exchange Rates HTML table (`peoplesbank.lk/exchange-rates/`).
Columns: [Flag/Empty, Currency, Notes Buy, Notes Sell, TC/Drafts Buy, TC/Drafts Sell, TT Buy, TT Sell]
"""

import re
from bs4 import BeautifulSoup

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

PAGE_URL = "https://www.peoplesbank.lk/exchange-rates/"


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
            raise ValueError("Could not locate People's Bank exchange rates table")

        page_text = soup.get_text(" ", strip=True)
        effective_date: str | None = None
        m = re.search(
            r"Indicative Exchange Rates\s*[-:]\s*(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}:\d{2}\s*(?:am|pm)?)",
            page_text,
            re.IGNORECASE,
        )
        if not m:
            m = re.search(
                r"(?:updated|effective|as at|date)[^0-9]{0,25}(\d{4}[-./]\d{2}[-./]\d{2}|\d{2}[-./]\d{2}[-./]\d{4})",
                page_text,
                re.IGNORECASE,
            )
        if m:
            effective_date = m.group(1).strip()

        rates: dict[str, CurrencyRate] = {}
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if len(cells) < 7:
                continue

            # People's Bank table has an empty flag cell at index 0, currency name at index 1
            if cells[0] == "" and len(cells) >= 8:
                name_cell = cells[1]
                num_cells = cells[2:8]
            else:
                name_cell = cells[0]
                num_cells = cells[1:7]

            iso = resolve_currency_code(name_cell)
            if not iso:
                continue

            notes_buy = parse_float(num_cells[0])
            notes_sell = parse_float(num_cells[1])
            od_buy = parse_float(num_cells[2])
            od_sell = parse_float(num_cells[3])
            tt_buy = parse_float(num_cells[4])
            tt_sell = parse_float(num_cells[5])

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
            institution="People's Bank",
            institution_code="PEOPLES",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_scrape",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/peoples")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
