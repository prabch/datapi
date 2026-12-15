# Contributing

New data domains, additional providers, and parser fixes when upstream sites change are all welcome.

## Ground rules

- Pull from first-party sources only (official websites, APIs, PDFs, or regulator releases). Avoid third-party aggregators or AI-generated guesses.
- Keep one provider per file under `app/fetchers/<domain>/<category>/<provider>.py`.
- Use `self.get_client()` for HTTP requests so the fetched URLs are automatically recorded in `meta.sources`.
- If the upstream source prints a published/effective date, parse it through `normalize_effective_date()` from `app/core/parsers.py` so dates stay in ISO 8601.

## Adding a module in a new domain

You don't need to modify the router or scheduler. Create a file at `app/fetchers/<domain>/<category>/<provider>.py` that exposes a `Fetcher` class inheriting from `BaseFetcher`:

```python
from pydantic import BaseModel
from app.core.fetcher_base import BaseFetcher


class CommodityPrices(BaseModel):
    market: str
    effective_date: str | None = None
    verification_mode: str = "live_scrape"
    items: dict[str, float]


class Fetcher(BaseFetcher):
    schema_model = CommodityPrices
    fetch_interval_minutes = 180

    async def fetch(self) -> CommodityPrices:
        async with self.get_client() as client:
            resp = await client.get("https://example.gov.lk/prices")
            resp.raise_for_status()
            # parse resp.text or resp.json() ...

        return CommodityPrices(
            market="Pettah Wholesale",
            effective_date="2026-12-15",
            items={"red_onion_kg": 420.0},
        )
```

If you're adding a reusable category that multiple providers will share (e.g. `FixedDepositFetcher` or `CommodityFetcher`), put the Pydantic schema in `app/core/schemas.py` and the shared base class in `app/core/fetcher_base.py`.

## Adding a module to an existing domain

Subclass the existing domain base class (`FuelFetcher`, `ExchangeRateFetcher`, etc.) and implement `fetch()`. Look at an existing file in the same folder for a working reference:

- JSON API example: `app/fetchers/finance/exchange_rates/hnb.py`
- HTML table example: `app/fetchers/finance/exchange_rates/boc.py`
- PDF parser example: `app/fetchers/finance/exchange_rates/cargills.py`

## Sources without a live endpoint

If an official provider only announces updates via notices or press releases, subclass `VerifiedRegistryFetcher` and put the structured data in `data/verified/<domain>/<category>/<provider>.json` with the source link in `sources`. Updates to those files are just small JSON PRs.

## Testing your changes

Run your module locally before opening a PR:

```bash
python run_fetcher.py <domain>/<category>/<provider>
```

Then run the full suite to make sure nothing regressed and cross-validation passes:

```bash
python run_fetcher.py --all
```

Everything should finish with `0 quarantined`.
