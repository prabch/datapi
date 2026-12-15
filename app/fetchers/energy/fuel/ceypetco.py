"""CEYPETCO (Ceylon Petroleum Corporation) official fuel prices fetcher.

Source: Official CEYPETCO backend JSON API (`api.ceypetco.gov.lk`).
"""

from app.core.fetcher_base import FuelFetcher
from app.core.schemas import FuelPricesPayload

PRODUCT_KEY_MAP: dict[str, str] = {
    "lanka petrol 92 octane": "petrol_92_octane",
    "lanka petrol 95 octane euro 4": "petrol_95_octane",
    "lanka auto diesel": "auto_diesel",
    "lanka super diesel 4 star euro 4": "super_diesel",
    "lanka kerosene": "kerosene",
    "lanka industrial kerosene": "industrial_kerosene",
    "lanka fuel oil super": "fuel_oil_super",
    "lanka fuel oil 1500 sec. · high sulphur": "fuel_oil_1500_high_sulphur",
    "lanka fuel oil 1500 sec. (high sulphur)": "fuel_oil_1500_high_sulphur",
    "lanka fuel oil 1500 sec. · low sulphur": "fuel_oil_1500_low_sulphur",
    "lanka fuel oil 1500 sec. (low sulphur)": "fuel_oil_1500_low_sulphur",
}

API_URL = "https://api.ceypetco.gov.lk/api/admin/fuel-prices/active?limit=100"


class Fetcher(FuelFetcher):
    fetch_interval_minutes = 60
    verification_mode = "live_api"

    async def fetch(self) -> FuelPricesPayload:
        async with self.get_client(verify=False) as client:
            resp = await client.get(API_URL)
            resp.raise_for_status()
            body = resp.json()

        if not body.get("success") or not isinstance(body.get("data"), list):
            raise ValueError("Unexpected response format from CEYPETCO API")

        prices: dict[str, float] = {}
        latest_effective_date: str | None = None

        for item in body["data"]:
            if item.get("status") != "active":
                continue

            raw_name = str(item.get("product", "")).strip()
            normalized = " ".join(raw_name.lower().split())
            key = PRODUCT_KEY_MAP.get(normalized)
            if not key:
                continue

            price = item.get("price")
            if price is not None:
                prices[key] = float(price)

            eff = str(item.get("effectiveDate", ""))[:10]
            if eff and (latest_effective_date is None or eff > latest_effective_date):
                latest_effective_date = eff

        required = {"petrol_92_octane", "petrol_95_octane", "auto_diesel", "super_diesel", "kerosene"}
        missing = required - set(prices.keys())
        if missing:
            raise ValueError(f"CEYPETCO API missing required fuel products: {sorted(missing)}")

        return FuelPricesPayload(
            distributor="CEYPETCO (Ceylon Petroleum Corporation)",
            distributor_code="CEYPETCO",
            effective_date=latest_effective_date,
            verification_mode="live_api",
            prices=prices,
        )


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("energy/fuel/ceypetco")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
