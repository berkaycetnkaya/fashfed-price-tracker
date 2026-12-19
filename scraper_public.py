from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

LD_JSON_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class ProductCheckResult:
    name: str
    sku: str
    page_price: float
    currency: str
    in_stock: bool
    url: str


def normalize_fashfed_url(raw_url: str) -> str:
    """Clean malformed share URLs (e.g., double '?' from app shares) and strip UTM params."""
    url = raw_url.strip()
    if url.count("?") > 1:
        first_q = url.find("?")
        url = url[: first_q + 1] + url[first_q + 1 :].replace("?", "&")

    parts = urlsplit(url)
    clean_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith("utm_")
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(clean_params), ""))


def parse_price(raw: str | int | float) -> float:
    """Parse both standard decimal strings ('14499', '14499.50') and Turkish currency ('14.499,00 TL')."""
    if isinstance(raw, (int, float)):
        return float(raw)

    cleaned = re.sub(r"[^\d.,]", "", str(raw).strip())
    if not cleaned:
        raise ValueError(f"Fiyat ayrıştırılamadı: {raw!r}")

    if "," in cleaned and "." in cleaned:
        # e.g. '14.499,00' -> Turkish format (dot=thousands, comma=decimal)
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # e.g. '14,499.00' -> US format
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        # e.g. '9999,90' or '14,499'
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "." in cleaned:
        # e.g. '14.499' (Turkish thousands) vs '14499.50' (decimal)
        parts = cleaned.split(".")
        if len(parts[-1]) == 3 and len(parts[0]) <= 3:
            cleaned = cleaned.replace(".", "")

    return float(cleaned)


def _extract_product_ld(html: str) -> dict[str, Any]:
    for match in LD_JSON_RE.findall(html):
        try:
            data = json.loads(match.strip())
        except json.JSONDecodeError:
            continue

        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if isinstance(item, dict) and item.get("@type") == "Product":
                return item

    raise ValueError("Sayfada schema.org Product JSON-LD verisi bulunamadı.")


def parse_product_from_html(html: str, url: str) -> ProductCheckResult:
    prod = _extract_product_ld(html)
    offers = prod.get("offers", {})
    if isinstance(offers, list):
        offers = offers[0] if offers else {}

    raw_price = offers.get("price")
    if raw_price is None:
        raise ValueError("JSON-LD Product offers içinde 'price' alanı bulunamadı.")

    availability = str(offers.get("availability", ""))
    in_stock = "instock" in availability.lower()
    currency = str(offers.get("priceCurrency", "TRY")).upper()

    return ProductCheckResult(
        name=str(prod.get("name", "FashFed Ürün")),
        sku=str(prod.get("sku", "")),
        page_price=parse_price(raw_price),
        currency=currency,
        in_stock=in_stock,
        url=url,
    )


def fetch_public_product(raw_url: str, timeout: float = 20.0, retries: int = 2) -> ProductCheckResult:
    url = normalize_fashfed_url(raw_url)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with httpx.Client(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=timeout) as client:
                resp = client.get(url)
                resp.raise_for_status()
                return parse_product_from_html(resp.text, url)
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(3)
    assert last_err is not None
    raise last_err
