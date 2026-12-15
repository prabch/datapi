from datetime import datetime, timezone
import importlib
import inspect
import os

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.fetcher_base import BaseFetcher
from app.database import DataHistory, FetcherMetadata, get_db


def is_route_disabled(path: str) -> bool:
    parts = path.split("/")
    for i in range(1, len(parts) + 1):
        partial_path = "/".join(parts[:i])
        env_var = f"DISABLE_ROUTE_{partial_path.upper().replace('/', '_')}"
        if os.environ.get(env_var, "false").lower() in ("true", "1", "yes"):
            return True
    return False


def get_fetcher_class(path: str):
    module_path = f"app.fetchers.{path.replace('/', '.')}"
    try:
        module = importlib.import_module(module_path)
        if hasattr(module, "Fetcher"):
            return module.Fetcher
        for name, obj in inspect.getmembers(module, inspect.isclass):
            if (
                name != "BaseFetcher"
                and issubclass(obj, BaseFetcher)
                and obj.__module__ == module.__name__
            ):
                return obj
    except ImportError:
        pass
    return None


def get_all_paths():
    """Returns a tuple of (fetcher_paths, directory_paths)."""
    fetcher_paths = []
    directory_paths = set()
    fetchers_dir = os.path.join("app", "fetchers")
    for root, _, files in os.walk(fetchers_dir):
        for file in sorted(files):
            if file.endswith(".py") and not file.startswith("_"):
                file_path = os.path.join(root, file)
                api_path = file_path.replace(os.path.join("app", "fetchers") + os.sep, "")[
                    :-3
                ].replace(os.sep, "/")
                fetcher_paths.append(api_path)

                parts = api_path.split("/")
                for i in range(1, len(parts)):
                    directory_paths.add("/".join(parts[:i]))

    return sorted(fetcher_paths), sorted(directory_paths)


def deep_set(d: dict, keys: list, value):
    for key in keys[:-1]:
        d = d.setdefault(key, {})
    d[keys[-1]] = value


def _is_expired(meta: FetcherMetadata, fetcher_class) -> bool:
    if not fetcher_class:
        return False
    max_days = getattr(fetcher_class, "max_expire_days", None)
    if max_days is None:
        return False
    ref_time = meta.last_success_time or meta.last_updated_time
    if not ref_time:
        return False
    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ref_time).days >= max_days


async def handle_health_request(db: AsyncSession):
    fetcher_paths, _ = get_all_paths()
    stmt = select(FetcherMetadata)
    result = await db.execute(stmt)
    meta_map = {m.path: m for m in result.scalars().all()}

    modules = {}
    healthy_count = 0
    for path in fetcher_paths:
        meta = meta_map.get(path)
        fetcher_cls = get_fetcher_class(path)
        mode = getattr(fetcher_cls, "verification_mode", "first_party") if fetcher_cls else "unknown"

        if not meta:
            modules[path] = {
                "status": "pending",
                "verification_mode": mode,
                "effective_date": None,
                "last_updated_time": None,
                "last_success_time": None,
                "last_error": None,
            }
            continue

        expired = _is_expired(meta, fetcher_cls)
        if meta.last_update_success and not expired:
            status = "healthy"
            healthy_count += 1
        elif meta.last_success_time and not expired:
            status = "degraded"  # Quarantined latest run, still serving last verified snapshot
        else:
            status = "unhealthy"

        modules[path] = {
            "status": status,
            "verification_mode": mode,
            "effective_date": meta.effective_date,
            "last_updated_time": meta.last_updated_time,
            "last_success_time": meta.last_success_time,
            "last_error": meta.last_error,
        }

    return {
        "status": "ok" if healthy_count == len(fetcher_paths) and fetcher_paths else "degraded",
        "summary": {
            "total_modules": len(fetcher_paths),
            "healthy": healthy_count,
        },
        "modules": modules,
    }


async def handle_aggregate_request(dir_path: str, db: AsyncSession):
    if is_route_disabled(dir_path):
        raise HTTPException(status_code=503, detail="This route is currently not available.")

    active_fetcher_paths, _ = get_all_paths()
    active_set = set(active_fetcher_paths)

    stmt = select(FetcherMetadata).where(FetcherMetadata.path.startswith(f"{dir_path}/"))
    result = await db.execute(stmt)
    metas = result.scalars().all()

    if not metas:
        raise HTTPException(status_code=404, detail="No data available for this path")

    aggregated_data = {}
    aggregated_sources = {}
    stale_modules = []
    latest_update = None

    for meta in sorted(metas, key=lambda m: m.path):
        fetcher_path = meta.path

        # Skip orphaned DB rows whose fetcher module was removed or disabled
        if fetcher_path not in active_set or is_route_disabled(fetcher_path):
            continue

        fetcher_class = get_fetcher_class(fetcher_path)
        if _is_expired(meta, fetcher_class):
            continue

        hist_stmt = (
            select(DataHistory)
            .where(DataHistory.path == fetcher_path)
            .order_by(desc(DataHistory.timestamp))
            .limit(1)
        )
        hist_result = await db.execute(hist_stmt)
        history = hist_result.scalar_one_or_none()

        if history:
            relative_path = fetcher_path[len(dir_path) + 1 :]
            keys = relative_path.split("/")

            data_dict = history.data
            if isinstance(data_dict, dict) and "sources" in data_dict:
                data_copy = dict(data_dict)
                sources = data_copy.pop("sources", [])
                deep_set(aggregated_data, keys, data_copy)
                deep_set(aggregated_sources, keys, sources)
            else:
                deep_set(aggregated_data, keys, history.data)

            if not meta.last_update_success:
                stale_modules.append(relative_path)

            ref_time = meta.last_success_time or meta.last_updated_time
            if ref_time and (latest_update is None or ref_time > latest_update):
                latest_update = ref_time

    if not aggregated_data:
        raise HTTPException(status_code=404, detail="Data is stale or not available")

    return {
        "meta": {
            "path": dir_path,
            "last_updated_time": latest_update,
            "last_update_success": len(stale_modules) == 0,
            "stale_modules": stale_modules,
            "sources": aggregated_sources,
        },
        "data": aggregated_data,
    }


async def handle_fetcher_request(fetcher_path: str, subpath: str, db: AsyncSession):
    if is_route_disabled(fetcher_path):
        raise HTTPException(status_code=503, detail="This route is currently not available.")

    meta = await db.get(FetcherMetadata, fetcher_path)
    if not meta:
        raise HTTPException(status_code=404, detail="Data not available yet")

    stmt = (
        select(DataHistory)
        .where(DataHistory.path == fetcher_path)
        .order_by(desc(DataHistory.timestamp))
        .limit(1)
    )
    result = await db.execute(stmt)
    history = result.scalar_one_or_none()

    if not history:
        raise HTTPException(status_code=404, detail="Data not available yet")

    fetcher_class = get_fetcher_class(fetcher_path)
    if _is_expired(meta, fetcher_class):
        raise HTTPException(status_code=410, detail="Data is stale and has expired")

    response_data = history.data
    sources = []

    if isinstance(response_data, dict) and "sources" in response_data:
        response_data = dict(response_data)
        sources = response_data.pop("sources", [])

    if subpath:
        keys = [k for k in subpath.split("/") if k]
        for key in keys:
            if isinstance(response_data, dict) and key in response_data:
                response_data = response_data[key]
            else:
                raise HTTPException(status_code=404, detail=f"Key '{key}' not found in data")

    fetcher_name = fetcher_path.split("/")[-1]

    return {
        "meta": {
            "path": fetcher_path if not subpath else f"{fetcher_path}/{subpath}",
            "effective_date": meta.effective_date,
            "last_updated_time": meta.last_updated_time,
            "last_success_time": meta.last_success_time,
            "last_update_success": meta.last_update_success,
            "stale": not meta.last_update_success,
            "sources": {fetcher_name: sources},
        },
        "data": response_data,
    }


def register_fetcher_routes(app: FastAPI):
    fetcher_paths, directory_paths = get_all_paths()

    @app.get("/api/v1/health", tags=["system"], name="Fetcher Health & Status")
    async def health(db: AsyncSession = Depends(get_db)):
        return await handle_health_request(db)

    for path in fetcher_paths:
        def create_handler(bound_path=path):
            async def handler(db: AsyncSession = Depends(get_db)):
                return await handle_fetcher_request(bound_path, "", db)

            return handler

        def create_deep_handler(bound_path=path):
            async def handler(subpath: str, db: AsyncSession = Depends(get_db)):
                return await handle_fetcher_request(bound_path, subpath, db)

            return handler

        app.add_api_route(
            f"/api/v1/{path}",
            create_handler(),
            methods=["GET"],
            name=f"Get {path}",
            tags=[path.split("/")[0]],
        )

        app.add_api_route(
            f"/api/v1/{path}/{{subpath:path}}",
            create_deep_handler(),
            methods=["GET"],
            name=f"Deep Query {path}",
            tags=[path.split("/")[0]],
        )

    for dir_path in directory_paths:
        def create_agg_handler(bound_path=dir_path):
            async def handler(db: AsyncSession = Depends(get_db)):
                return await handle_aggregate_request(bound_path, db)

            return handler

        app.add_api_route(
            f"/api/v1/{dir_path}",
            create_agg_handler(),
            methods=["GET"],
            name=f"Aggregate {dir_path}",
            tags=[dir_path.split("/")[0]],
        )
