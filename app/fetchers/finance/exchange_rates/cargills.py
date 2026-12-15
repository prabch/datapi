"""Cargills Bank PLC official exchange rates fetcher.

Source: Official daily FX PDF linked from `cargillsbank.com/rates-and-charges/exchange-rates/`,
parsed deterministically with `pdfplumber`.
PDF Columns: [Currency, ISO Code, Currency Notes Buy, Demand Drafts Buy, TT Buy, Selling (CN/DD/TT)]
"""

import io
import re
from urllib.parse import urljoin

import pdfplumber

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

INDEX_URL = "https://www.cargillsbank.com/rates-and-charges/exchange-rates/"


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_pdf"

    async def fetch(self) -> ExchangeRatesPayload:
        async with self.get_client(verify=False) as client:
            page_resp = await client.get(INDEX_URL)
            page_resp.raise_for_status()

            pdf_matches = re.findall(
                r'href=["\']([^"\']*FX_RATES[^"\']*\.pdf)["\']',
                page_resp.text,
                re.IGNORECASE,
            )
            if not pdf_matches:
                raise ValueError("Could not find daily FX_RATES PDF link on Cargills Bank page")

            pdf_url = urljoin(INDEX_URL, pdf_matches[0])
            pdf_resp = await client.get(pdf_url)
            pdf_resp.raise_for_status()

        effective_date: str | None = None
        rates: dict[str, CurrencyRate] = {}

        with pdfplumber.open(io.BytesIO(pdf_resp.content)) as pdf:
            full_text = "\n".join(page.extract_text() or "" for page in pdf.pages)

        date_match = re.search(r"Last updated on:\s*([^\n]+)", full_text, re.IGNORECASE)
        if date_match:
            effective_date = date_match.group(1).strip()

        # Match rows like: "US Dollar USD 322.98 325.74 327.50 338.84"
        row_pattern = re.compile(
            r"^[A-Za-z .()-]+?\s+([A-Z]{3})\s+([\d.,-]+)\s+([\d.,-]+)\s+([\d.,-]+)\s+([\d.,-]+)\s*$"
        )
        for line in full_text.splitlines():
            m = row_pattern.match(line.strip())
            if not m:
                continue
            iso = resolve_currency_code(m.group(1))
            if not iso:
                continue

            notes_buy = parse_float(m.group(2))
            od_buy = parse_float(m.group(3))
            tt_buy = parse_float(m.group(4))
            selling = parse_float(m.group(5))

            if any((notes_buy, od_buy, tt_buy, selling)):
                rates[iso] = CurrencyRate(
                    notes_buying=notes_buy,
                    notes_selling=selling,
                    od_buying=od_buy,
                    od_selling=selling,
                    tt_buying=tt_buy,
                    tt_selling=selling,
                )

        return ExchangeRatesPayload(
            institution="Cargills Bank PLC",
            institution_code="CARGILLS",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_pdf",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/cargills")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
