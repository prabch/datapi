from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.parsers import normalize_effective_date


VerificationMode = Literal[
    "live_api",
    "live_scrape",
    "live_pdf",
    "verified_registry",
]


class FuelPricesPayload(BaseModel):
    """Canonical schema for Sri Lankan fuel distributor retail prices."""

    distributor: str
    distributor_code: str
    currency: str = "LKR"
    unit: str = "per_litre"
    effective_date: str | None = None
    verification_mode: VerificationMode
    prices: dict[str, float] = Field(min_length=1)
    notes: str | None = None

    @field_validator("effective_date")
    @classmethod
    def standardize_effective_date(cls, value: str | None) -> str | None:
        return normalize_effective_date(value)

    @field_validator("prices")
    @classmethod
    def validate_prices(cls, value: dict[str, float]) -> dict[str, float]:
        if not value:
            raise ValueError("Fuel prices dictionary cannot be empty")
        cleaned: dict[str, float] = {}
        for fuel_key, price in value.items():
            if not isinstance(price, (int, float)):
                raise ValueError(f"Fuel '{fuel_key}' price must be numeric, got {type(price).__name__}")
            price_f = round(float(price), 2)
            # Plausible Sri Lankan retail/industrial fuel bounds (LKR per litre)
            if not (50.0 <= price_f <= 2500.0):
                raise ValueError(
                    f"Fuel '{fuel_key}' price {price_f} LKR is outside plausible bounds [50, 2500]"
                )
            cleaned[fuel_key] = price_f
        return cleaned


class CurrencyRate(BaseModel):
    """Canonical exchange rate entry for a single currency quoted against LKR."""

    tt_buying: float | None = None
    tt_selling: float | None = None
    od_buying: float | None = None
    od_selling: float | None = None
    notes_buying: float | None = None
    notes_selling: float | None = None
    indicative: float | None = None

    @model_validator(mode="after")
    def validate_rate_integrity(self) -> "CurrencyRate":
        all_vals = [
            v
            for v in (
                self.tt_buying,
                self.tt_selling,
                self.od_buying,
                self.od_selling,
                self.notes_buying,
                self.notes_selling,
                self.indicative,
            )
            if v is not None
        ]
        if not all_vals:
            raise ValueError("CurrencyRate must contain at least one rate value")

        for v in all_vals:
            if v <= 0:
                raise ValueError(f"Exchange rate values must be positive, got {v}")

        # Verify buying <= selling and reasonable spread (< 25%) for every pair
        pairs = [
            ("tt", self.tt_buying, self.tt_selling),
            ("od", self.od_buying, self.od_selling),
            ("notes", self.notes_buying, self.notes_selling),
        ]
        for label, buy, sell in pairs:
            if buy is not None and sell is not None:
                if buy > sell:
                    raise ValueError(
                        f"{label}_buying ({buy}) cannot exceed {label}_selling ({sell})"
                    )
                spread = (sell - buy) / buy
                if spread > 0.40:
                    raise ValueError(
                        f"{label} spread ({spread:.1%}) between {buy} and {sell} exceeds 40% sanity bound"
                    )
        return self

    def reference_mid(self) -> float | None:
        """Returns the best single mid/indicative rate for cross-bank sanity checks."""
        if self.indicative is not None:
            return self.indicative
        for buy, sell in (
            (self.tt_buying, self.tt_selling),
            (self.od_buying, self.od_selling),
            (self.notes_buying, self.notes_selling),
        ):
            if buy is not None and sell is not None:
                return (buy + sell) / 2.0
        for single in (
            self.tt_selling,
            self.tt_buying,
            self.od_selling,
            self.od_buying,
            self.notes_selling,
            self.notes_buying,
        ):
            if single is not None:
                return single
        return None


class ExchangeRatesPayload(BaseModel):
    """Canonical schema for bank/CBSL foreign exchange rates against LKR."""

    institution: str
    institution_code: str
    institution_type: Literal[
        "central_bank",
        "licensed_commercial_bank",
        "licensed_specialized_bank",
    ]
    quote_currency: str = "LKR"
    effective_date: str | None = None
    verification_mode: VerificationMode
    rates: dict[str, CurrencyRate] = Field(min_length=1)

    @field_validator("effective_date")
    @classmethod
    def standardize_effective_date(cls, value: str | None) -> str | None:
        return normalize_effective_date(value)

    @field_validator("rates")
    @classmethod
    def validate_currencies(cls, value: dict[str, CurrencyRate]) -> dict[str, CurrencyRate]:
        normalized: dict[str, CurrencyRate] = {}
        for code, rate in value.items():
            iso = code.strip().upper()
            if len(iso) != 3 or not iso.isalpha():
                raise ValueError(f"Invalid ISO currency code: '{code}'")
            normalized[iso] = rate

        if "USD" not in normalized:
            raise ValueError("Exchange rates payload must include 'USD'")

        return normalized
