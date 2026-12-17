from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scraper_public import normalize_fashfed_url, parse_price

BASKET_URL = "https://www.fashfed.com/basket/"

PRICE_TEXT_RE = re.compile(
    r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{4,6}(?:,\d{1,2})?)\s*(?:TL|₺)",
    re.IGNORECASE,
)


@dataclass
class CartCheckResult:
    cart_price: float | None
    discount_amount: float | None
    mode: str  # "guest" | "authenticated"
    session_valid: bool
    product_in_cart: bool
    cart_price_qty2_total: float | None = None
    cart_price_qty2_per_unit: float | None = None
    discount_qty2: float | None = None
    error: str | None = None


def load_storage_state(
    b64_env_var: str = "FASHFED_STORAGE_STATE_B64",
    local_file: Path | None = None,
) -> dict[str, Any] | None:
    """Load optional Playwright storage_state dict from env secret (base64) or local JSON file."""
    b64_val = os.getenv(b64_env_var, "").strip()
    if b64_val:
        raw_bytes = base64.b64decode(b64_val)
        return json.loads(raw_bytes.decode("utf-8"))

    if local_file and local_file.exists():
        return json.loads(local_file.read_text(encoding="utf-8"))

    return None


def _tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _extract_summary_prices(page_text: str) -> tuple[float | None, float | None]:
    """Extract final payable total and optional discount from Turkish basket summary text."""
    lines = [line.strip() for line in page_text.splitlines() if line.strip()]
    cart_price: float | None = None
    discount_amount: float | None = None

    total_keywords = (
        "ürünlerin toplamı",
        "ödenecek tutar",
        "genel toplam",
        "toplam tutar",
        "sipariş toplamı",
    )
    discount_keywords = ("sepet indirimi", "sepette indirim", "kampanya indirimi", "indirim")

    for i, line in enumerate(lines):
        low = _tr_lower(line)
        window = " ".join(lines[i : i + 3])

        if cart_price is None and any(k in low for k in total_keywords):
            m = PRICE_TEXT_RE.search(window)
            if m:
                cart_price = parse_price(m.group(1))

        if discount_amount is None and any(k in low for k in discount_keywords):
            m = PRICE_TEXT_RE.search(window)
            if m:
                discount_amount = parse_price(m.group(1))

    # Also catch negative discount lines like "-2.899,80 TL" if no keyword matched
    if discount_amount is None:
        neg_match = re.search(
            r"-\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{3,6}(?:,\d{1,2})?)\s*(?:TL|₺)",
            page_text,
            re.IGNORECASE,
        )
        if neg_match:
            discount_amount = parse_price(neg_match.group(1))

    # Fallback: pick the last realistic price on the basket page if labeled total wasn't matched
    if cart_price is None:
        all_matches = [parse_price(m.group(1)) for m in PRICE_TEXT_RE.finditer(page_text)]
        realistic = [p for p in all_matches if p >= 500]
        if realistic:
            cart_price = realistic[-1]

    return cart_price, discount_amount


def _is_logged_out_or_blocked(current_url: str, page_text: str, require_auth: bool = False) -> bool:
    low_url = _tr_lower(current_url)
    low_text = _tr_lower(page_text)
    if any(tok in low_url for tok in ("challenge", "captcha")):
        return True
    if "robot olmadığınızı" in low_text:
        return True
    if require_auth:
        if any(tok in low_url for tok in ("/login", "/uye-girisi")):
            return True
        if "üye girişi" in low_text and "sepetim" not in low_text:
            return True
        if "doğrulama kodu" in low_text:
            return True
    return False


def _dismiss_cookie_banner(page: Any) -> None:
    # Remove Emarsys marketing/webpush popups (#wps_popup) that intercept clicks on fresh sessions
    try:
        page.evaluate(
            """() => {
                document.querySelectorAll('#wps_popup, [data-wps-popup], .wps-popup-overlay').forEach(el => el.remove());
            }"""
        )
    except Exception:
        pass

    for selector in (
        "button:has-text('Tümünü Kabul Et')",
        "button:has-text('Kabul Et')",
        "button:has-text('Onayla')",
    ):
        btn = page.locator(selector).first
        try:
            if btn.count() > 0 and btn.is_visible(timeout=1500):
                btn.click(timeout=2000)
                page.wait_for_timeout(500)
                return
        except Exception:
            continue


def _goto_settled(page: Any, url: str) -> None:
    try:
        page.goto(url, wait_until="networkidle", timeout=20000)
        page.wait_for_timeout(1500)
    except Exception:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)


def _add_one_to_cart(page: Any, product_url: str, target_size: str) -> tuple[bool, str | None]:
    _goto_settled(page, product_url)
    _dismiss_cookie_banner(page)

    size_btn = page.locator(f"button:text-is('{target_size}')").first
    if size_btn.count() > 0:
        try:
            size_btn.click(timeout=2500)
            page.wait_for_timeout(600)
        except Exception:
            pass

    add_btn = page.locator("button[data-testid='product-add-to-cart'], button:has-text('Sepete Ekle')").first
    try:
        add_btn.wait_for(state="visible", timeout=10000)
        add_btn.scroll_into_view_if_needed(timeout=3000)
        _dismiss_cookie_banner(page)
        try:
            add_btn.click(timeout=5000)
        except Exception:
            # Retry once after clearing any late-appearing marketing overlay
            _dismiss_cookie_banner(page)
            add_btn.click(timeout=5000, force=True)
        page.wait_for_timeout(3500)
        return True, None
    except Exception as exc:
        return False, f"Ürün sepete eklenemedi: {exc}"


def _has_two_items_in_basket(page_text: str) -> bool:
    low = _tr_lower(page_text)
    return "(2 ürün)" in low or "2 ürün" in low


def check_cart_price(
    product_url: str,
    product_name_hint: str = "UGG Classic Ultra Mini Platform",
    target_size: str = "39",
    storage_state: dict[str, Any] | None = None,
    check_qty2: bool = True,
    timeout_ms: int = 25000,
) -> CartCheckResult:
    """Check FashFed basket price for qty=1 and optionally qty=2 (per-unit discount check)."""
    mode = "authenticated" if storage_state else "guest"

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return CartCheckResult(
            cart_price=None,
            discount_amount=None,
            mode=mode,
            session_valid=False,
            product_in_cart=False,
            error=f"Playwright kurulu değil: {exc}",
        )

    clean_url = normalize_fashfed_url(product_url)
    hint_words = [_tr_lower(w) for w in product_name_hint.split()[:4]]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx_kwargs: dict[str, Any] = {
                "locale": "tr-TR",
                "timezone_id": "Europe/Istanbul",
                "viewport": {"width": 1280, "height": 900},
                "user_agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "extra_http_headers": {
                    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
                },
            }
            if storage_state:
                ctx_kwargs["storage_state"] = storage_state

            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
            page.set_default_timeout(timeout_ms)

            in_cart = False
            body_text = ""

            # If authenticated, check existing basket first
            if storage_state:
                _goto_settled(page, BASKET_URL)
                body_text = page.inner_text("body")

                if _is_logged_out_or_blocked(page.url, body_text, require_auth=True):
                    return CartCheckResult(
                        cart_price=None,
                        discount_amount=None,
                        mode=mode,
                        session_valid=False,
                        product_in_cart=False,
                        error="FashFed oturumu sona ermiş veya ek doğrulama gerekiyor.",
                    )

                in_cart = all(w in _tr_lower(body_text) for w in hint_words)

            # Qty = 1
            if not in_cart:
                added, add_err = _add_one_to_cart(page, clean_url, target_size)
                if not added:
                    return CartCheckResult(
                        cart_price=None,
                        discount_amount=None,
                        mode=mode,
                        session_valid=True,
                        product_in_cart=False,
                        error=add_err,
                    )

                _goto_settled(page, BASKET_URL)
                body_text = page.inner_text("body")

                if _is_logged_out_or_blocked(page.url, body_text, require_auth=False):
                    return CartCheckResult(
                        cart_price=None,
                        discount_amount=None,
                        mode=mode,
                        session_valid=False,
                        product_in_cart=False,
                        error="Sepet sayfası erişim kontrolü/doğrulama nedeniyle açılamadı.",
                    )

                in_cart = all(w in _tr_lower(body_text) for w in hint_words)

            if not in_cart:
                return CartCheckResult(
                    cart_price=None,
                    discount_amount=None,
                    mode=mode,
                    session_valid=True,
                    product_in_cart=False,
                    error="Ürün sepete eklendikten sonra sepette görünmedi.",
                )

            cart_price, discount = _extract_summary_prices(body_text)
            if cart_price is None:
                return CartCheckResult(
                    cart_price=None,
                    discount_amount=discount,
                    mode=mode,
                    session_valid=True,
                    product_in_cart=True,
                    error="Sepet sayfasından toplam tutar okunamadı.",
                )

            # Qty = 2 check (extra multi-buy discount)
            qty2_total: float | None = None
            qty2_per_unit: float | None = None
            qty2_discount: float | None = None

            if check_qty2:
                added2, _ = _add_one_to_cart(page, clean_url, target_size)
                if added2:
                    _goto_settled(page, BASKET_URL)
                    body_text_2 = page.inner_text("body")
                    if _has_two_items_in_basket(body_text_2):
                        t2, d2 = _extract_summary_prices(body_text_2)
                        if t2 is not None and t2 > cart_price:
                            qty2_total = t2
                            qty2_per_unit = round(t2 / 2.0, 2)
                            qty2_discount = d2

            return CartCheckResult(
                cart_price=cart_price,
                discount_amount=discount,
                mode=mode,
                session_valid=True,
                product_in_cart=True,
                cart_price_qty2_total=qty2_total,
                cart_price_qty2_per_unit=qty2_per_unit,
                discount_qty2=qty2_discount,
            )
        finally:
            browser.close()
