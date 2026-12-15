"""Sampath Bank PLC official exchange rates fetcher.

Source: Direct Sampath Bank JSON API (`sampath.lk/api/exchange-rates`).
"""

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

API_URL = "https://www.sampath.lk/api/exchange-rates"


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_api"

    async def fetch(self) -> ExchangeRatesPayload:
        async with self.get_client(verify=False) as client:
            resp = await client.get(API_URL)
            resp.raise_for_status()
            body = resp.json()

        if not body.get("success") or not isinstance(body.get("data"), list):
            raise ValueError("Unexpected response format from Sampath FX API")

        rates: dict[str, CurrencyRate] = {}
        effective_date: str | None = None

        for row in body["data"]:
            iso = resolve_currency_code(str(row.get("CurrCode") or row.get("CurrName") or ""))
            if not iso:
                continue

            tt_buy = parse_float(row.get("TTBUY"))
            tt_sell = parse_float(row.get("TTSEL"))
            od_buy = parse_float(row.get("ODBUY"))

            if tt_buy or tt_sell or od_buy:
                rates[iso] = CurrencyRate(
                    tt_buying=tt_buy,
                    tt_selling=tt_sell,
                    od_buying=od_buy,
                )

            if not effective_date and row.get("RateWEF"):
                effective_date = str(row["RateWEF"]).strip()

        return ExchangeRatesPayload(
            institution="Sampath Bank PLC",
            institution_code="SAMPATH",
            institution_type="licensed_commercial_bank",
            effective_date=effective_date,
            verification_mode="live_api",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/sampath")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
