from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

MANGO_STOCK_API = "https://online-orchestrator.mango.com/v3/stock/products"
MANGO_PRICE_API = "https://online-orchestrator.mango.com/v4/prices/products"

MANGO_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Origin": "https://shop.mango.com",
    "Referer": "https://shop.mango.com/",
}


@dataclass
class MangoStockResult:
    name: str
    product_id: str
    color_id: str
    target_size: str
    in_stock: bool
    available_sizes: list[str]
    price: float | None
    original_price: float | None
    discount_rate: float | None
    url: str


def parse_mango_stock(
    stock_payload: dict[str, Any],
    color_id: str,
    target_size: str,
) -> tuple[bool, list[str]]:
    colors = stock_payload.get("colors", {})
    color_entry = colors.get(str(color_id))
    if not isinstance(color_entry, dict):
        raise ValueError(f"Mango stok verisinde renk '{color_id}' bulunamadı.")

    sizes = color_entry.get("sizes", {})
    if not isinstance(sizes, dict) or not sizes:
        raise ValueError(f"Mango stok verisinde beden listesi boş (renk '{color_id}').")

    available_sizes = [
        str(sz)
        for sz, info in sizes.items()
        if isinstance(info, dict) and bool(info.get("available"))
    ]
    target_info = sizes.get(str(target_size), {})
    in_stock = isinstance(target_info, dict) and bool(target_info.get("available"))
    return in_stock, available_sizes


def parse_mango_price(
    price_payload: dict[str, Any],
    color_id: str,
) -> tuple[float | None, float | None, float | None]:
    color_entry = price_payload.get(str(color_id), {})
    if not isinstance(color_entry, dict):
        return None, None, None
    default_entry = color_entry.get("default", {})
    if not isinstance(default_entry, dict):
        return None, None, None

    raw_price = default_entry.get("price")
    price = float(raw_price) if raw_price is not None else None

    prev = default_entry.get("previousPrices", {})
    raw_orig = prev.get("originalShop") if isinstance(prev, dict) else None
    orig_price = float(raw_orig) if raw_orig is not None else None

    raw_disc = default_entry.get("discountRate")
    disc_rate = float(raw_disc) if raw_disc is not None else None

    return price, orig_price, disc_rate


def fetch_mango_stock(
    name: str,
    product_url: str,
    product_id: str,
    color_id: str = "99",
    target_size: str = "39",
    country_iso: str = "TR",
    channel_id: str = "shop",
    timeout: float = 20.0,
    retries: int = 2,
) -> MangoStockResult:
    params = {
        "countryIso": country_iso,
        "channelId": channel_id,
        "productId": str(product_id),
    }
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with httpx.Client(headers=MANGO_HEADERS, follow_redirects=True, timeout=timeout) as client:
                stock_resp = client.get(MANGO_STOCK_API, params=params)
                stock_resp.raise_for_status()
                in_stock, available_sizes = parse_mango_stock(
                    stock_resp.json(), color_id=str(color_id), target_size=str(target_size)
                )

                price: float | None = None
                orig_price: float | None = None
                disc_rate: float | None = None
                try:
                    price_resp = client.get(MANGO_PRICE_API, params=params)
                    price_resp.raise_for_status()
                    price, orig_price, disc_rate = parse_mango_price(
                        price_resp.json(), color_id=str(color_id)
                    )
                except Exception:
                    pass

                return MangoStockResult(
                    name=name,
                    product_id=str(product_id),
                    color_id=str(color_id),
                    target_size=str(target_size),
                    in_stock=in_stock,
                    available_sizes=available_sizes,
                    price=price,
                    original_price=orig_price,
                    discount_rate=disc_rate,
                    url=product_url,
                )
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(3)

    assert last_err is not None
    raise last_err
