import argparse
import asyncio
import os
import sys

# Ensure we can import app modules properly
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database import init_db
from app.scheduler import discover_fetcher_instances


async def run_fetchers(target: str | None = None, run_all: bool = False):
    instances = discover_fetcher_instances()

    if run_all:
        selected = instances
    elif target:
        normalized = target.strip("/")
        selected = [
            inst
            for inst in instances
            if inst.path == normalized or inst.path.startswith(f"{normalized}/")
        ]
        if not selected:
            print(f"Error: No fetcher module(s) matched '{target}'")
            sys.exit(1)
    else:
        print("Specify a fetcher path (e.g. energy/fuel/ceypetco), a prefix (e.g. finance/exchange_rates), or --all")
        sys.exit(1)

    passed = 0
    failed = 0
    for inst in selected:
        ok = await inst.run_fetch()
        status = "OK" if ok else "QUARANTINED"
        print(f"[{status:11}] {inst.path}")
        if ok:
            passed += 1
        else:
            failed += 1

    print(f"\nSummary: {passed} succeeded, {failed} quarantined (out of {len(selected)}).")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Datapi fetchers from the command line.")
    parser.add_argument(
        "path",
        nargs="?",
        help="API path or category prefix (e.g. energy/fuel/ceypetco or finance/exchange_rates)",
    )
    parser.add_argument("--all", action="store_true", help="Run all discovered fetchers")
    args = parser.parse_args()

    async def main():
        await init_db()
        await run_fetchers(target=args.path, run_all=args.all)

    asyncio.run(main())
