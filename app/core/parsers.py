"""Shared deterministic parsing helpers for Sri Lankan financial & energy sources."""

from datetime import datetime, timedelta, timezone
import re

SLST = timezone(timedelta(hours=5, minutes=30))

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# Canonical currency name -> ISO 4217 3-letter code mapping for Sri Lankan bank tables
CURRENCY_NAME_TO_ISO: dict[str, str] = {
    "us dollar": "USD",
    "us dollars": "USD",
    "u.s. dollar": "USD",
    "u.s. dollars": "USD",
    "united states dollar": "USD",
    "united states dollars": "USD",
    "american dollar": "USD",
    "euro": "EUR",
    "euros": "EUR",
    "british pound": "GBP",
    "british pounds": "GBP",
    "british pound sterling": "GBP",
    "pound sterling": "GBP",
    "sterling pound": "GBP",
    "sterling pounds": "GBP",
    "uk pound": "GBP",
    "u.k. pound": "GBP",
    "great britain pound": "GBP",
    "australian dollar": "AUD",
    "australian dollars": "AUD",
    "canadian dollar": "CAD",
    "canadian dollars": "CAD",
    "singapore dollar": "SGD",
    "singapore dollars": "SGD",
    "japanese yen": "JPY",
    "swiss franc": "CHF",
    "swiss francs": "CHF",
    "chinese yuan": "CNY",
    "chinese renminbi": "CNY",
    "renminbi": "CNY",
    "china renminbi": "CNY",
    "indian rupee": "INR",
    "indian rupees": "INR",
    "hong kong dollar": "HKD",
    "hong kong dollars": "HKD",
    "new zealand dollar": "NZD",
    "new zealand dollars": "NZD",
    "uae dirham": "AED",
    "u.a.e. dirham": "AED",
    "dirham": "AED",
    "saudi riyal": "SAR",
    "saudi riyals": "SAR",
    "saudi arabian riyal": "SAR",
    "qatari riyal": "QAR",
    "qatar riyal": "QAR",
    "kuwaiti dinar": "KWD",
    "kuwait dinar": "KWD",
    "omani rial": "OMR",
    "oman rial": "OMR",
    "bahraini dinar": "BHD",
    "bahrain dinar": "BHD",
    "jordanian dinar": "JOD",
    "danish krone": "DKK",
    "danish kroner": "DKK",
    "norwegian krone": "NOK",
    "norwegian kroner": "NOK",
    "swedish krona": "SEK",
    "swedish kroner": "SEK",
    "swedish kronar": "SEK",
    "thai baht": "THB",
    "malaysian ringgit": "MYR",
    "south african rand": "ZAR",
    "south korean won": "KRW",
    "korean won": "KRW",
    "pakistani rupee": "PKR",
    "bangladeshi taka": "BDT",
    "maldivian rufiyaa": "MVR",
    "nepalese rupee": "NPR",
}

VALID_ISO_CODES = set(CURRENCY_NAME_TO_ISO.values())


def parse_float(raw: str | int | float | None) -> float | None:
    """Safely parse a numeric rate cell. Returns None for blanks, dashes, N/A, or zeros."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if val > 0 else None

    cleaned = str(raw).strip()
    if not cleaned or cleaned in {"-", "--", "N/A", "n/a", "NA", "0", "0.0", "0.00", "0.0000"}:
        return None

    # Remove thousands commas and currency prefixes/suffixes
    cleaned = cleaned.replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    if not match:
        return None
    val = float(match.group(1))
    return val if val > 0 else None


def resolve_currency_code(raw: str) -> str | None:
    """Resolve either an ISO code (e.g. 'USD') or bank label (e.g. 'US Dollars') to ISO 4217."""
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw).strip()

    # Exact 3-letter ISO code
    upper = cleaned.upper()
    if len(upper) == 3 and upper in VALID_ISO_CODES:
        return upper

    # ISO code in parentheses like "US Dollars (USD)" or "USD - US Dollar"
    paren_match = re.search(r"\b([A-Z]{3})\b", upper)
    if paren_match and paren_match.group(1) in VALID_ISO_CODES:
        return paren_match.group(1)

    # Full name lookup
    lower = cleaned.lower()
    # Strip trailing notes like "(100)" or "*"
    lower_clean = re.sub(r"\s*\([^)]*\)", "", lower).strip(" *-")
    if lower_clean in CURRENCY_NAME_TO_ISO:
        return CURRENCY_NAME_TO_ISO[lower_clean]

    # Substring fallback against longest keys first
    for name in sorted(CURRENCY_NAME_TO_ISO.keys(), key=len, reverse=True):
        if name in lower_clean:
            return CURRENCY_NAME_TO_ISO[name]

    return None


def normalize_effective_date(raw: str | None) -> str | None:
    """
    Normalize heterogeneous bank/distributor date strings into strict ISO 8601:
      - Date-only sources  -> 'YYYY-MM-DD'
      - Timestamp sources  -> 'YYYY-MM-DDTHH:MM:SS+05:30' (Sri Lanka Standard Time)

    Examples handled:
      '15.12.2026 06:30:05 PM'                 -> '2026-12-15T18:30:05+05:30'
      '15-Dec-2026 17:13:19 PM'                -> '2026-12-15T17:13:19+05:30'
      '2026-12-15 06:42:45pm'                  -> '2026-12-15T18:42:45+05:30'
      'Tuesday, December 15 2026, 08:10:34 AM' -> '2026-12-15T08:10:34+05:30'
      '2026-12-15T04:09:03.000Z'               -> '2026-12-15T09:39:03+05:30'
      '15th December 2026' / '15 Dec 2026'     -> '2026-12-15'
    """
    if not raw:
        return None

    text = re.sub(r"\s+", " ", str(raw)).strip()
    if not text:
        return None

    # Already ISO date-only
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text

    # Already ISO timestamp (with Z or explicit offset)
    if "T" in text and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", text):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=SLST)
            return dt.astimezone(SLST).replace(microsecond=0).isoformat()
        except ValueError:
            pass

    # Clean ordinal suffixes ("15th December 2026" -> "15 December 2026")
    cleaned = re.sub(r"\b(\d{1,2})\s*(?:st|nd|rd|th)\b", r"\1", text, flags=re.IGNORECASE)
    # Strip leading weekday ("Tuesday, December 15 2026..." -> "December 15 2026...")
    cleaned = re.sub(
        r"^(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Ensure space before attached am/pm ("06:42:45pm" -> "06:42:45 PM")
    cleaned = re.sub(r"(\d)(am|pm)\b", r"\1 \2", cleaned, flags=re.IGNORECASE)
    # Remove redundant AM/PM on 24-hour times like "17:13:19 PM" (Cargills PDF)
    cleaned = re.sub(
        r"\b(1[3-9]|2[0-3]):(\d{2})(?::(\d{2}))?\s*(?:AM|PM)\b",
        lambda m: f"{m.group(1)}:{m.group(2)}:{m.group(3) or '00'}",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,")

    datetime_formats = [
        "%d.%m.%Y %I:%M:%S %p",
        "%d.%m.%Y %H:%M:%S",
        "%d-%b-%Y %I:%M:%S %p",
        "%d-%b-%Y %H:%M:%S",
        "%d-%B-%Y %I:%M:%S %p",
        "%d-%B-%Y %H:%M:%S",
        "%Y-%m-%d %I:%M:%S %p",
        "%Y-%m-%d %H:%M:%S",
        "%B %d %Y, %I:%M:%S %p",
        "%B %d, %Y %I:%M:%S %p",
        "%b %d %Y, %I:%M:%S %p",
        "%d %B %Y %I:%M:%S %p",
        "%d %b %Y %I:%M:%S %p",
        "%d/%m/%Y %I:%M:%S %p",
        "%d/%m/%Y %H:%M:%S",
    ]
    for fmt in datetime_formats:
        try:
            dt = datetime.strptime(cleaned, fmt).replace(tzinfo=SLST)
            return dt.isoformat()
        except ValueError:
            continue

    date_formats = [
        "%Y-%m-%d",
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d %B %Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d-%b-%Y",
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %Y",
        "%b %d %Y",
    ]
    for fmt in date_formats:
        try:
            return datetime.strptime(cleaned, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Return original string unchanged if an unfamiliar format appears
    return text
