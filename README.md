# Datapi

An open, modular REST API for Sri Lankan public data.

Most public data in Sri Lanka is scattered across government portals, PDFs, and institution websites with no consistent API. Datapi collects this data directly from official first-party sources, validates it, stores historical snapshots, and exposes it over a uniform JSON API.

Each data source is a standalone Python file under `app/fetchers/`. The directory layout maps directly to the API routes:

```text
app/fetchers/energy/fuel/ceypetco.py          -> GET /api/v1/energy/fuel/ceypetco
app/fetchers/energy/fuel/                     -> GET /api/v1/energy/fuel (aggregate)
app/fetchers/finance/exchange_rates/hnb.py    -> GET /api/v1/finance/exchange_rates/hnb
app/fetchers/finance/exchange_rates/          -> GET /api/v1/finance/exchange_rates (aggregate)
```

Drop a new file into any folder under `app/fetchers/` (whether an existing category or a brand-new domain like `agriculture/`, `transport/`, or `utilities/`), restart the server, and Datapi handles scheduling, validation, deduplication, history storage, and route registration automatically.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Run the fetchers once to populate the local SQLite database, then start the server:

```bash
python run_fetcher.py --all
uvicorn app.main:app --reload
```

You can also run a single module or category from the CLI:

```bash
python run_fetcher.py energy/fuel/ceypetco
python run_fetcher.py finance/exchange_rates
```

## Endpoints

Once running on `http://127.0.0.1:8000`:

- `GET /redoc` — OpenAPI docs
- `GET /api/v1/health` — status, effective dates, and errors for all registered modules
- `GET /api/v1/<domain>/<category>` — aggregated latest data for every module in that folder
- `GET /api/v1/<domain>/<category>/<provider>` — latest data for one module
- `GET /api/v1/<domain>/<category>/<provider>/<key/path>` — deep query into a module's JSON payload (e.g. `/api/v1/finance/exchange_rates/hnb/rates/USD`)

Local HTML utilities for inspecting live data and routes are in `tools/dashboard.html` and `tools/dev_explorer.html`.

## How fetchers stay reliable

Scrapers break when upstream sites change markup. Datapi handles this in `app/core/fetcher_base.py`:

- Sources are always first-party (official JSON APIs, HTML tables, official PDFs, or versioned JSON files in `data/verified/` for institutions without a live endpoint).
- Output is checked against a Pydantic schema before saving, and domain base classes can add cross-source sanity checks (for example, commercial bank FX rates are checked against CBSL before being accepted).
- Failed or invalid runs are quarantined. The error is recorded on `/api/v1/health`, while the API keeps serving the last good snapshot with `stale: true`.
- Snapshots are only appended to `data_history` when the payload actually changes.

## Current modules

- `energy/fuel` — CEYPETCO (live JSON API), Lanka IOC, Sinopec, RM Parks / Shell (verified registries)
- `finance/exchange_rates` — CBSL, HNB, Sampath, BOC, Commercial Bank, People's Bank, Seylan, NDB, NTB, Amãna, Cargills Bank

## Configuration

See `.env.example`. By default Datapi uses a local SQLite file (`datapi.db`), or you can point `DATABASE_URL` to PostgreSQL (`postgresql+asyncpg://...`). Individual fetchers or routes can be toggled off via environment variables:

```bash
DISABLE_FETCHER_ENERGY_FUEL_CEYPETCO=true
DISABLE_ROUTE_FINANCE=true
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [LICENSE](LICENSE).
