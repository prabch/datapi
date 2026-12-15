import asyncio
import importlib
import inspect
import os

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.fetcher_base import BaseFetcher

scheduler = AsyncIOScheduler()

# Reference fetchers that should run first on startup so cross-validators have fresh benchmarks
PRIORITY_BOOTSTRAP_PATHS = [
    "finance/exchange_rates/cbsl",
]


def is_fetcher_disabled(path: str) -> bool:
    parts = path.split("/")
    for i in range(1, len(parts) + 1):
        partial_path = "/".join(parts[:i])
        env_var = f"DISABLE_FETCHER_{partial_path.upper().replace('/', '_')}"
        if os.environ.get(env_var, "false").lower() in ("true", "1", "yes"):
            return True
    return False


def discover_fetcher_instances() -> list[BaseFetcher]:
    """Walk `app/fetchers` and return instantiated fetcher objects ordered for bootstrap."""
    fetchers_dir = os.path.join("app", "fetchers")
    instances: list[BaseFetcher] = []

    for root, _, files in os.walk(fetchers_dir):
        for file in sorted(files):
            if not file.endswith(".py") or file.startswith("_"):
                continue

            file_path = os.path.join(root, file)
            module_path = file_path.replace(os.sep, ".")[:-3]
            api_path = file_path.replace(os.path.join("app", "fetchers") + os.sep, "")[:-3].replace(
                os.sep, "/"
            )

            try:
                module = importlib.import_module(module_path)

                fetcher_class = None
                if hasattr(module, "Fetcher"):
                    fetcher_class = module.Fetcher
                else:
                    for name, obj in inspect.getmembers(module, inspect.isclass):
                        if (
                            name != "BaseFetcher"
                            and issubclass(obj, BaseFetcher)
                            and obj.__module__ == module.__name__
                        ):
                            fetcher_class = obj
                            break

                if fetcher_class:
                    instances.append(fetcher_class(path=api_path))
            except Exception as e:
                print(f"Error loading fetcher {module_path}: {e}")

    def sort_key(inst: BaseFetcher):
        try:
            return (0, PRIORITY_BOOTSTRAP_PATHS.index(inst.path), inst.path)
        except ValueError:
            return (1, 0, inst.path)

    return sorted(instances, key=sort_key)


async def _bootstrap_fetchers(instances: list[BaseFetcher]) -> None:
    """Run reference fetchers first, then kick off remaining fetchers concurrently."""
    bootstrap = [inst for inst in instances if inst.path in PRIORITY_BOOTSTRAP_PATHS]
    others = [inst for inst in instances if inst.path not in PRIORITY_BOOTSTRAP_PATHS]

    for inst in bootstrap:
        await inst.run_fetch()

    if others:
        await asyncio.gather(*(inst.run_fetch() for inst in others), return_exceptions=True)


def discover_fetchers():
    instances = discover_fetcher_instances()
    active_instances: list[BaseFetcher] = []

    for instance in instances:
        print(f"Found Fetcher for {instance.path}")
        if is_fetcher_disabled(instance.path):
            continue

        scheduler.add_job(
            instance.run_fetch,
            "interval",
            minutes=instance.fetch_interval_minutes,
            id=instance.path,
            replace_existing=True,
        )
        active_instances.append(instance)

    if active_instances:
        asyncio.create_task(_bootstrap_fetchers(active_instances))


def start_scheduler():
    discover_fetchers()
    scheduler.start()


def stop_scheduler():
    scheduler.shutdown()
