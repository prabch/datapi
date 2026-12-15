"""Sinopec Energy Lanka fuel prices fetcher.

Sinopec Lanka does not publish a live machine-readable price portal; price revisions
are announced via official press releases and maintained in `data/verified/energy/fuel/sinopec.json`.
"""

from app.core.fetcher_base import FuelFetcher, VerifiedRegistryFetcher


class Fetcher(VerifiedRegistryFetcher, FuelFetcher):
    verification_mode = "verified_registry"


if __name__ == "__main__":
    import asyncio
    import json

    async def _test():
        f = Fetcher("energy/fuel/sinopec")
        print(json.dumps(await f.execute_fetch_pipeline(), indent=2))

    asyncio.run(_test())
