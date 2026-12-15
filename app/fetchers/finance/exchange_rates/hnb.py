"""Hatton National Bank (HNB) official exchange rates fetcher.

Source: Direct HNB JSON API (`venus.hnb.lk/api/get_exchange_rates_contents_web`).
"""

from app.core.fetcher_base import ExchangeRateFetcher
from app.core.parsers import parse_float, resolve_currency_code
from app.core.schemas import CurrencyRate, ExchangeRatesPayload

API_URL = "https://venus.hnb.lk/api/get_exchange_rates_contents_web"


class Fetcher(ExchangeRateFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_api"

    async def fetch(self) -> ExchangeRatesPayload:
        async with self.get_client(verify=False) as client:
            resp = await client.get(API_URL)
            resp.raise_for_status()
            rows = resp.json()

        if not isinstance(rows, list) or not rows:
            raise ValueError("Unexpected response format from HNB FX API")

        rates: dict[str, CurrencyRate] = {}
        latest_updated: str | None = None

        for row in rows:
            if row.get("status") not in (None, "CURRENT"):
                continue

            iso = resolve_currency_code(str(row.get("currencyCode") or row.get("currency_en") or ""))
            if not iso:
                continue

            buy = parse_float(row.get("buyingRate"))
            sell = parse_float(row.get("sellingRate"))
            if buy or sell:
                rates[iso] = CurrencyRate(tt_buying=buy, tt_selling=sell)

            updated = row.get("updated_on")
            if updated and (latest_updated is None or str(updated) > latest_updated):
                latest_updated = str(updated)

        return ExchangeRatesPayload(
            institution="Hatton National Bank PLC",
            institution_code="HNB",
            institution_type="licensed_commercial_bank",
            effective_date=latest_updated,
            verification_mode="live_api",
            rates=rates,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("finance/exchange_rates/hnb")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
