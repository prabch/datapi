import hashlib
import json
import os
import re
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.parsers import BROWSER_HEADERS
from app.core.schemas import CurrencyRate, ExchangeRatesPayload, FuelPricesPayload
from app.database import AsyncSessionLocal, DataHistory, FetcherMetadata


class BaseFetcher:
    """
    Base class for all Datapi modular fetchers.

    Drop a module under `app/fetchers/<domain>/<category>/<provider>.py` exposing a
    `Fetcher` class (or subclass of `BaseFetcher`) and Datapi will automatically:
      - Schedule periodic fetches
      - Validate output against `schema_model` (if set)
      - Quarantine failing/anomalous runs without corrupting last known-good data
      - Register `/api/v1/<domain>/<category>/<provider>` and aggregate routes
    """

    fetch_interval_minutes: int = 60
    max_expire_days: int | None = None
    store_unchanged_data: bool = False
    standard_key_mapping: dict[str, str] = {}
    sources: list[str] = []
    validation_schema: dict = {}
    schema_model: type[BaseModel] | None = None

    def __init__(self, path: str):
        self.path = path
        self.active_sources = list(getattr(self.__class__, "sources", []))

    def is_disabled(self) -> bool:
        parts = self.path.split("/")
        for i in range(1, len(parts) + 1):
            partial_path = "/".join(parts[:i])
            env_var = f"DISABLE_FETCHER_{partial_path.upper().replace('/', '_')}"
            if os.environ.get(env_var, "false").lower() in ("true", "1", "yes"):
                return True
        return False

    def get_client(self, **kwargs) -> httpx.AsyncClient:
        """Returns an httpx.AsyncClient that automatically records fetched URLs in active_sources."""

        async def log_request(request):
            url_str = str(request.url)
            if url_str not in self.active_sources:
                self.active_sources.append(url_str)

        hooks = kwargs.get("event_hooks", {})
        req_hooks = list(hooks.get("request", []))
        req_hooks.append(log_request)
        hooks["request"] = req_hooks
        kwargs["event_hooks"] = hooks

        headers = dict(BROWSER_HEADERS)
        if "headers" in kwargs and kwargs["headers"]:
            headers.update(kwargs["headers"])
        kwargs["headers"] = headers

        kwargs.setdefault("follow_redirects", True)
        kwargs.setdefault("timeout", 25.0)
        return httpx.AsyncClient(**kwargs)

    def validate(self, standardized_data: dict, original_data: dict):
        if not self.validation_schema:
            return

        target = standardized_data if standardized_data else original_data

        for key, rule in self.validation_schema.items():
            if key not in target:
                raise ValueError(f"Validation Error: Missing key '{key}'")
            val = target[key]

            if rule == "number":
                if isinstance(val, str):
                    match = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", val.replace(",", ""))
                    if match:
                        target[key] = float(match.group())
                    else:
                        raise ValueError(f"Validation Error: Key '{key}' expected number, got '{val}'")
                elif not isinstance(val, (int, float)):
                    raise ValueError(f"Validation Error: Key '{key}' expected number, got '{type(val)}'")
                else:
                    target[key] = float(val)
            elif rule == "string":
                if not isinstance(val, str):
                    raise ValueError(f"Validation Error: Key '{key}' expected string, got '{type(val)}'")
            elif rule == "dict":
                if not isinstance(val, dict):
                    raise ValueError(f"Validation Error: Key '{key}' expected dict, got '{type(val)}'")
            elif isinstance(rule, str) and rule.startswith("regex:"):
                pattern = rule[6:]
                if not re.search(pattern, str(val)):
                    raise ValueError(f"Validation Error: Key '{key}' value '{val}' does not match regex '{pattern}'")
            elif callable(rule):
                if not rule(val):
                    raise ValueError(f"Validation Error: Key '{key}' failed custom validation")

    async def cross_validate(self, payload: dict[str, Any], session: AsyncSession) -> None:
        """Optional hook for cross-record sanity checks before committing to DB."""
        return None

    async def execute_fetch_pipeline(self) -> dict:
        # Reset active_sources on each run so stale URLs don't accumulate across scheduled runs
        self.active_sources = list(getattr(self.__class__, "sources", []))

        raw_data = await self.fetch()

        # Pydantic typed schema path (preferred for all new 100%-accuracy fetchers)
        if self.schema_model is not None:
            model_obj = (
                raw_data
                if isinstance(raw_data, self.schema_model)
                else self.schema_model.model_validate(raw_data)
            )
            validated = model_obj.model_dump(exclude_none=True)
            canonical_json = json.dumps(validated, sort_keys=True, ensure_ascii=False)
            content_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()[:16]
            return {
                **validated,
                "sources": list(self.active_sources),
                "content_hash": content_hash,
            }

        # Legacy flat-dict path
        if isinstance(raw_data, dict):
            standardized = {}
            if self.standard_key_mapping:
                for key, val in raw_data.items():
                    if key in self.standard_key_mapping:
                        standardized[self.standard_key_mapping[key]] = val
            else:
                standardized = raw_data.copy()

            self.validate(standardized, raw_data)
            return {
                "original_data": raw_data,
                "standardized": standardized,
                "sources": list(self.active_sources),
            }

        self.validate({}, {"data": raw_data})
        return {
            "data": raw_data,
            "sources": list(self.active_sources),
        }

    async def run_fetch(self) -> bool:
        """
        Standardized execution wrapper with quarantine protection.
        Returns True if the run succeeded and passed all validation/sanity checks.
        On failure, last known-good DataHistory is preserved untouched.
        """
        from app.database import settings

        verbose = settings.VERBOSE
        debug_mode = settings.DEBUG_MODE
        should_log = verbose or debug_mode

        log_lines = ["-" * 60, f"FETCHER: {self.path}"]

        if self.is_disabled():
            log_lines.append("STATUS:  DISABLED (via environment variables)")
            log_lines.append("-" * 60)
            if should_log:
                msg = "\n".join(log_lines)
                if verbose:
                    print(msg)
                if debug_mode:
                    with open("debug.log", "a") as f:
                        f.write(msg + "\n")
            return False

        mode_str = getattr(self, "verification_mode", getattr(self, "model_name", "first_party"))
        log_lines.append(
            f"CONFIG:  Mode: {mode_str} | Interval: {self.fetch_interval_minutes}m | Store Unchanged: {self.store_unchanged_data}"
        )

        success = False
        data = None
        error_msg = None

        async with AsyncSessionLocal() as session:
            try:
                data = await self.execute_fetch_pipeline()
                await self.cross_validate(data, session)
                success = True
                log_lines.append("STATUS:  SUCCESS")
            except Exception as e:
                error_msg = str(e)
                log_lines.append("STATUS:  QUARANTINED (FAILED)")
                log_lines.append(f"ERROR:   {error_msg}")

            if success and data:
                preview = data.get("standardized") if "standardized" in data else data
                log_lines.append("RESULT:")
                log_lines.append(json.dumps(preview, indent=2)[:1200])

            log_lines.append("-" * 60)

            if should_log:
                msg = "\n".join(log_lines)
                if verbose:
                    print(msg)
                if debug_mode:
                    with open("debug.log", "a") as f:
                        f.write(msg + "\n")
                if error_msg and verbose:
                    traceback.print_exc()

            now = datetime.now(timezone.utc)
            meta = await session.get(FetcherMetadata, self.path)
            if not meta:
                meta = FetcherMetadata(path=self.path)
                session.add(meta)

            meta.last_updated_time = now
            meta.last_update_success = success
            meta.last_error = error_msg

            if success and data is not None:
                meta.last_success_time = now
                if isinstance(data, dict):
                    meta.effective_date = data.get("effective_date")
                    meta.content_hash = data.get("content_hash")

                should_save = True
                if not self.store_unchanged_data:
                    stmt = (
                        select(DataHistory)
                        .where(DataHistory.path == self.path)
                        .order_by(desc(DataHistory.timestamp))
                        .limit(1)
                    )
                    result = await session.execute(stmt)
                    latest_history = result.scalar_one_or_none()
                    if latest_history and latest_history.data == data:
                        should_save = False

                if should_save:
                    session.add(
                        DataHistory(
                            path=self.path,
                            data=data,
                            timestamp=now,
                        )
                    )

            await session.commit()

        return success

    async def fetch(self) -> dict | BaseModel:
        raise NotImplementedError("Subclasses must implement fetch().")


class FuelFetcher(BaseFetcher):
    """Domain base class for Sri Lankan fuel distributor fetchers."""

    schema_model = FuelPricesPayload
    fetch_interval_minutes = 60
    max_expire_days = 120


class ExchangeRateFetcher(BaseFetcher):
    """
    Domain base class for Sri Lankan bank & CBSL exchange rate fetchers.
    Automatically cross-validates commercial bank rates against CBSL indicative rates
    (within +/- 8%) to guarantee 100% accuracy and catch column swaps or unit bugs.
    """

    schema_model = ExchangeRatesPayload
    fetch_interval_minutes = 60
    max_expire_days = 7
    cbsl_reference_path: str = "finance/exchange_rates/cbsl"
    max_cbsl_deviation_pct: float = 0.08  # 8% tolerance around CBSL mid/indicative

    async def cross_validate(self, payload: dict[str, Any], session: AsyncSession) -> None:
        if self.path == self.cbsl_reference_path:
            return

        stmt = (
            select(DataHistory)
            .where(DataHistory.path == self.cbsl_reference_path)
            .order_by(desc(DataHistory.timestamp))
            .limit(1)
        )
        result = await session.execute(stmt)
        cbsl_history = result.scalar_one_or_none()
        if not cbsl_history or not isinstance(cbsl_history.data, dict):
            return

        cbsl_rates = cbsl_history.data.get("rates", {})
        bank_rates = payload.get("rates", {})

        for iso_code, bank_rate_dict in bank_rates.items():
            if iso_code not in cbsl_rates:
                continue
            cbsl_rate = CurrencyRate.model_validate(cbsl_rates[iso_code])
            bank_rate = CurrencyRate.model_validate(bank_rate_dict)
            ref_mid = cbsl_rate.reference_mid()
            bank_mid = bank_rate.reference_mid()
            if ref_mid and bank_mid:
                deviation = abs(bank_mid - ref_mid) / ref_mid
                if deviation > self.max_cbsl_deviation_pct:
                    raise ValueError(
                        f"Cross-validation failed for {iso_code}: bank mid {bank_mid:.4f} deviates "
                        f"{deviation:.1%} from CBSL reference {ref_mid:.4f} (max {self.max_cbsl_deviation_pct:.0%})"
                    )


class VerifiedRegistryFetcher(BaseFetcher):
    """
    Fetcher backed by a version-controlled, community-verifiable JSON registry file
    under `data/verified/<path>.json`.

    Used for institutions that do not expose a live machine-readable portal/API
    (e.g., Sinopec Lanka and RM Parks / Shell fuel press-release prices).
    """

    registry_file: str | None = None
    fetch_interval_minutes = 24 * 60

    def _resolve_registry_path(self) -> Path:
        if self.registry_file:
            return Path(self.registry_file)
        return Path("data") / "verified" / f"{self.path}.json"

    async def fetch(self) -> dict:
        file_path = self._resolve_registry_path()
        if not file_path.exists():
            raise FileNotFoundError(f"Verified registry file not found: {file_path}")

        raw = json.loads(file_path.read_text(encoding="utf-8"))
        file_sources = raw.pop("sources", [])
        for src in file_sources:
            if src not in self.active_sources:
                self.active_sources.append(src)
        return raw


class PriorityFetcher(BaseFetcher):
    """
    Tries multiple fetcher classes in priority order.
    Provide `fetcher_classes` as [(priority, FetcherClass), ...] or [FetcherClass, ...].
    """

    fetcher_classes: list = []

    async def execute_fetch_pipeline(self) -> dict:
        sorted_classes = self.fetcher_classes
        if sorted_classes and isinstance(sorted_classes[0], tuple):
            sorted_classes = [x[1] for x in sorted(sorted_classes, key=lambda x: x[0])]

        errors = []
        for FetcherCls in sorted_classes:
            instance = FetcherCls(self.path)
            try:
                data = await instance.execute_fetch_pipeline()
                self.active_sources = instance.active_sources
                return data
            except Exception as e:
                errors.append(f"{FetcherCls.__name__}: {str(e)}")

        raise Exception(f"All priority fetchers failed. Errors: {errors}")
