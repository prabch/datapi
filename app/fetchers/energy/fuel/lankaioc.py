"""Lanka IOC PLC fuel prices fetcher.

Lanka IOC removed its public HTML price table in its 2026 website redesign.
Until an official live endpoint returns, prices are served from the
community-verified first-party registry at `data/verified/energy/fuel/lankaioc.json`.
"""

from app.core.fetcher_base import FuelFetcher, VerifiedRegistryFetcher


class Fetcher(VerifiedRegistryFetcher, FuelFetcher):
    verification_mode = "verified_registry"


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("energy/fuel/lankaioc")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
