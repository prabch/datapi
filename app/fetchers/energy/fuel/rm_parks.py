"""RM Parks (Shell Sri Lanka) fuel prices fetcher.

RM Parks / Shell Sri Lanka announces pump price revisions via official notices;
maintained in `data/verified/energy/fuel/rm_parks.json`.
"""

from app.core.fetcher_base import FuelFetcher, VerifiedRegistryFetcher


class Fetcher(VerifiedRegistryFetcher, FuelFetcher):
    verification_mode = "verified_registry"


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("energy/fuel/rm_parks")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
