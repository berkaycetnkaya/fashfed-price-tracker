from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from notifier import format_tl, notify_all, send_email, send_telegram
from scraper_cart import CartCheckResult, check_cart_price, load_storage_state
from scraper_public import fetch_public_product, normalize_fashfed_url
from state_manager import (
    load_state,
    save_state,
    should_notify_price_drop,
    should_send_daily_summary,
    tr_today_str,
    utc_now_iso,
)

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
STATE_PATH = ROOT / "state.json"
LOCAL_SESSION_PATH = ROOT / "session_state.json"


def load_config() -> dict:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    env_max = os.getenv("TARGET_MAX_PRICE", "").strip()
    if env_max:
        cfg["target_max_price"] = float(env_max)
    return cfg


def build_price_alert_messages(
    name: str,
    size: str,
    page_price: float,
    cart_price: float | None,
    effective_price: float,
    target_max_price: float,
    in_stock: bool,
    url: str,
    cart_price_qty2_per_unit: float | None = None,
    cart_price_qty2_total: float | None = None,
) -> tuple[str, str, str, str]:
    stock_label = "Stokta Var" if in_stock else "Stok Yok"
    subject = f"FashFed Fiyat Düştü: {format_tl(effective_price)} - {name}"

    cart_line_tg = f"\n🛒 <b>Sepet (1 Adet):</b> {format_tl(cart_price)}" if cart_price is not None else ""
    cart_line_txt = f"\nSepet (1 Adet): {format_tl(cart_price)}" if cart_price is not None else ""
    cart_line_html = f"<p><strong>Sepet (1 Adet):</strong> {format_tl(cart_price)}</p>" if cart_price is not None else ""

    qty2_line_tg = (
        f"\n🛒🛒 <b>Sepet (2 Adet → Adet Başı):</b> {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})"
        if cart_price_qty2_per_unit is not None
        else ""
    )
    qty2_line_txt = (
        f"\nSepet (2 Adet -> Adet Başı): {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})"
        if cart_price_qty2_per_unit is not None
        else ""
    )
    qty2_line_html = (
        f"<p><strong>Sepet (2 Adet → Adet Başı):</strong> {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})</p>"
        if cart_price_qty2_per_unit is not None
        else ""
    )

    safe_name = html.escape(name)
    safe_url = html.escape(url, quote=True)

    telegram_html = (
        f"🚨 <b>FİYAT HEDEF ARALIĞA DÜŞTÜ!</b>\n\n"
        f"👟 <b>Ürün:</b> {safe_name}\n"
        f"📏 <b>Beden:</b> {html.escape(size)} ({stock_label})\n"
        f"🏷️ <b>Ürün Sayfası Fiyatı:</b> {format_tl(page_price)}"
        f"{cart_line_tg}"
        f"{qty2_line_tg}\n"
        f"✅ <b>Geçerli En Düşük Adet Fiyatı:</b> <b>{format_tl(effective_price)}</b>\n"
        f"🎯 <b>Hedef Eşik:</b> &lt;= {format_tl(target_max_price)}\n\n"
        f"🔗 <a href=\"{safe_url}\">FashFed Ürüne Git</a>"
    )

    email_text = (
        f"FİYAT HEDEF ARALIĞA DÜŞTÜ!\n\n"
        f"Ürün: {name}\n"
        f"Beden: {size} ({stock_label})\n"
        f"Ürün Sayfası Fiyatı: {format_tl(page_price)}"
        f"{cart_line_txt}"
        f"{qty2_line_txt}\n"
        f"Geçerli En Düşük Adet Fiyatı: {format_tl(effective_price)}\n"
        f"Hedef Eşik: {format_tl(target_max_price)}\n\n"
        f"Link: {url}\n"
    )

    email_html = (
        f"<h2>FashFed Fiyat Düştü!</h2>"
        f"<p><strong>Ürün:</strong> {name}</p>"
        f"<p><strong>Beden:</strong> {size} ({stock_label})</p>"
        f"<p><strong>Ürün Sayfası Fiyatı:</strong> {format_tl(page_price)}</p>"
        f"{cart_line_html}"
        f"{qty2_line_html}"
        f"<p><strong>Geçerli En Düşük Adet Fiyatı:</strong> <span style='color:#0a7f2e;font-size:18px'>{format_tl(effective_price)}</span></p>"
        f"<p><strong>Hedef Eşik:</strong> {format_tl(target_max_price)}</p>"
        f"<p><a href='{url}' style='display:inline-block;padding:10px 16px;background:#111;color:#fff;text-decoration:none;border-radius:6px'>Ürüne Git</a></p>"
    )

    return subject, telegram_html, email_text, email_html


def build_daily_summary_messages(
    name: str,
    size: str,
    page_price: float,
    cart_price: float | None,
    effective_price: float,
    target_max_price: float,
    in_stock: bool,
    url: str,
    cart_price_qty2_per_unit: float | None = None,
    cart_price_qty2_total: float | None = None,
) -> tuple[str, str, str, str]:
    stock_label = "Stokta Var" if in_stock else "Stok Yok"
    subject = f"FashFed Günlük Özet: {format_tl(effective_price)} - {name}"

    cart_line_tg = f"\n🛒 <b>Sepet (1 Adet):</b> {format_tl(cart_price)}" if cart_price is not None else ""
    cart_line_txt = f"\nSepet (1 Adet): {format_tl(cart_price)}" if cart_price is not None else ""
    cart_line_html = f"<p><strong>Sepet (1 Adet):</strong> {format_tl(cart_price)}</p>" if cart_price is not None else ""

    qty2_line_tg = (
        f"\n🛒🛒 <b>Sepet (2 Adet → Adet Başı):</b> {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})"
        if cart_price_qty2_per_unit is not None
        else ""
    )
    qty2_line_txt = (
        f"\nSepet (2 Adet -> Adet Başı): {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})"
        if cart_price_qty2_per_unit is not None
        else ""
    )
    qty2_line_html = (
        f"<p><strong>Sepet (2 Adet → Adet Başı):</strong> {format_tl(cart_price_qty2_per_unit)} "
        f"(Toplam: {format_tl(cart_price_qty2_total)})</p>"
        if cart_price_qty2_per_unit is not None
        else ""
    )

    safe_name = html.escape(name)
    safe_url = html.escape(url, quote=True)

    telegram_html = (
        f"☀️ <b>Günlük FashFed Takip Özeti (Sistem Aktif)</b>\n\n"
        f"👟 <b>Ürün:</b> {safe_name}\n"
        f"📏 <b>Beden:</b> {html.escape(size)} ({stock_label})\n"
        f"🏷️ <b>Ürün Sayfası:</b> {format_tl(page_price)}"
        f"{cart_line_tg}"
        f"{qty2_line_tg}\n"
        f"💰 <b>Güncel En Düşük Adet Fiyatı:</b> <b>{format_tl(effective_price)}</b>\n"
        f"🎯 <b>Hedef Eşik:</b> &lt;= {format_tl(target_max_price)}\n\n"
        f"🔗 <a href=\"{safe_url}\">Ürüne Git</a>"
    )

    email_text = (
        f"Günlük FashFed Takip Özeti (Sistem Aktif)\n\n"
        f"Ürün: {name}\n"
        f"Beden: {size} ({stock_label})\n"
        f"Ürün Sayfası: {format_tl(page_price)}"
        f"{cart_line_txt}"
        f"{qty2_line_txt}\n"
        f"Güncel En Düşük Adet Fiyatı: {format_tl(effective_price)}\n"
        f"Hedef Eşik: <= {format_tl(target_max_price)}\n\n"
        f"Link: {url}\n"
    )

    email_html = (
        f"<h3>Günlük FashFed Takip Özeti (Sistem Aktif)</h3>"
        f"<p><strong>Ürün:</strong> {name}</p>"
        f"<p><strong>Beden:</strong> {size} ({stock_label})</p>"
        f"<p><strong>Ürün Sayfası:</strong> {format_tl(page_price)}</p>"
        f"{cart_line_html}"
        f"{qty2_line_html}"
        f"<p><strong>Güncel En Düşük Adet Fiyatı:</strong> {format_tl(effective_price)}</p>"
        f"<p><strong>Hedef Eşik:</strong> &lt;= {format_tl(target_max_price)}</p>"
        f"<p><a href='{url}'>Ürüne Git</a></p>"
    )

    return subject, telegram_html, email_text, email_html


def run_test_notify(cfg: dict) -> int:
    url = normalize_fashfed_url(cfg["product_url"])
    subject = "FashFed Fiyat Takipçisi — Test Bildirimi"
    tg_msg = (
        "✅ <b>Test Bildirimi Başarılı!</b>\n\n"
        f"FashFed takipçisi aktif. Hedef eşik: <b>{format_tl(cfg['target_max_price'])}</b>\n"
        f"🔗 <a href=\"{url}\">Takip Edilen Ürün</a>"
    )
    txt_msg = f"Test bildirimi başarılı! Hedef eşik: {format_tl(cfg['target_max_price'])}\nLink: {url}"
    results = notify_all(subject, tg_msg, txt_msg, include_alert_only=True)
    for ch, (ok, msg) in results.items():
        print(f"[{ch.upper()}] {'OK' if ok else 'HATA'}: {msg}")
    return 0 if any(ok for ok, _ in results.values()) else 1


def main() -> int:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description="FashFed Fiyat & Sepet Takipçisi")
    parser.add_argument("--public-only", action="store_true", help="Yalnızca ürün sayfası fiyatını kontrol et (Playwright kullanmaz)")
    parser.add_argument("--dry-run", action="store_true", help="Bildirim gönderme ve state.json dosyasını değiştirme")
    parser.add_argument("--test-notify", action="store_true", help="Telegram ve E-posta bağlantılarını test et")
    args = parser.parse_args()

    cfg = load_config()
    if args.test_notify:
        return run_test_notify(cfg)

    product_url = normalize_fashfed_url(cfg["product_url"])
    target_size = str(cfg.get("target_size", "39"))
    target_max_price = float(cfg["target_max_price"])
    min_drop = float(cfg.get("min_drop_to_renotify", 50.0))
    notify_oos = bool(cfg.get("notify_on_out_of_stock", False))

    state = load_state(STATE_PATH)

    # Layer 1: Public product page check
    print(f"[Katman 1] Ürün sayfası kontrol ediliyor: {product_url}")
    product = fetch_public_product(product_url)
    print(
        f"  -> Ürün: {product.name} | SKU: {product.sku} | "
        f"Sayfa Fiyatı: {format_tl(product.page_price)} | "
        f"Stok: {'VAR' if product.in_stock else 'YOK'}"
    )

    # Layer 2: Guest cart (default) or authenticated cart check via Playwright
    cart_res: CartCheckResult | None = None
    storage_state = None if args.public_only else load_storage_state(local_file=LOCAL_SESSION_PATH)

    if args.public_only:
        print("[Katman 2] --public-only ile atlandı.")
    else:
        mode_label = "oturum ile" if storage_state else "misafir sepeti (girişsiz) ile"
        print(f"[Katman 2] FashFed sepet indirimi {mode_label} kontrol ediliyor...")
        cart_res = check_cart_price(
            product_url=product_url,
            product_name_hint=product.name,
            target_size=target_size,
            storage_state=storage_state,
            check_qty2=bool(cfg.get("check_qty2", True)),
        )
        if cart_res.session_valid and cart_res.cart_price is not None:
            qty2_log = (
                f" | 2 Adet Adet Başı: {format_tl(cart_res.cart_price_qty2_per_unit)} "
                f"(Toplam: {format_tl(cart_res.cart_price_qty2_total)})"
                if cart_res.cart_price_qty2_per_unit is not None
                else ""
            )
            print(
                f"  -> Sepet Fiyatı ({cart_res.mode}, 1 Adet): {format_tl(cart_res.cart_price)} "
                f"(İndirim: {format_tl(cart_res.discount_amount)}){qty2_log}"
            )
            state.session_expired_notified = False
        else:
            print(f"  -> [UYARI] Sepet kontrolü tamamlanamadı: {cart_res.error}")
            if storage_state and not cart_res.session_valid and not state.session_expired_notified:
                warn_subject = "FashFed Takipçisi — Sepet Oturumu Yenileme Gerekli"
                warn_tg = (
                    "⚠️ <b>FashFed Sepet Oturumunun Süresi Doldu</b>\n\n"
                    f"Detay: {cart_res.error}\n"
                    "Ürün sayfası fiyat takibi kesintisiz devam ediyor."
                )
                warn_txt = (
                    f"FashFed sepet oturumunun süresi doldu ({cart_res.error}). "
                    "Ürün sayfası takibi devam ediyor."
                )
                if args.dry_run:
                    print("[DRY-RUN] Oturum süresi doldu uyarısı gönderilecekti.")
                else:
                    notify_all(warn_subject, warn_tg, warn_txt)
                    state.session_expired_notified = True

    cart_price = cart_res.cart_price if (cart_res and cart_res.cart_price is not None) else None
    cart_qty2_unit = (
        cart_res.cart_price_qty2_per_unit
        if (cart_res and cart_res.cart_price_qty2_per_unit is not None)
        else None
    )
    cart_qty2_total = (
        cart_res.cart_price_qty2_total
        if (cart_res and cart_res.cart_price_qty2_total is not None)
        else None
    )
    price_candidates = [p for p in (product.page_price, cart_price, cart_qty2_unit) if p is not None]
    effective_price = min(price_candidates)
    print(f"[Özet] Geçerli En Düşük Adet Fiyatı: {format_tl(effective_price)} | Hedef: <= {format_tl(target_max_price)}")

    # Reset last_notified_price if price climbed back above threshold
    if effective_price > target_max_price and state.last_notified_price is not None:
        state.last_notified_price = None

    should_send, reason = should_notify_price_drop(
        effective_price=effective_price,
        in_stock=product.in_stock,
        target_max_price=target_max_price,
        state=state,
        min_drop_to_renotify=min_drop,
        notify_on_out_of_stock=notify_oos,
    )
    print(f"[Karar] Bildirim: {'EVET' if should_send else 'HAYIR'} — {reason}")

    if should_send:
        subject, tg_html, email_txt, email_html = build_price_alert_messages(
            name=product.name,
            size=target_size,
            page_price=product.page_price,
            cart_price=cart_price,
            effective_price=effective_price,
            target_max_price=target_max_price,
            in_stock=product.in_stock,
            url=product.url,
            cart_price_qty2_per_unit=cart_qty2_unit,
            cart_price_qty2_total=cart_qty2_total,
        )
        if args.dry_run:
            print("[DRY-RUN] Bildirim gönderilmedi. Önizleme:\n" + email_txt)
        else:
            results = notify_all(subject, tg_html, email_txt, email_html, include_alert_only=True)
            sent_any = False
            for ch, (ok, msg) in results.items():
                print(f"  [{ch.upper()}] {'OK' if ok else 'HATA'}: {msg}")
                if ok:
                    sent_any = True
            if sent_any:
                state.last_notified_price = effective_price
                state.last_notified_at = utc_now_iso()
                state.last_daily_summary_date = tr_today_str()
    else:
        sent_tg_this_run = False
        daily_hour_tr = cfg.get("daily_summary_hour_tr", 9)
        if daily_hour_tr is not None and should_send_daily_summary(state, int(daily_hour_tr)):
            print(f"[Günlük Özet] Saat {daily_hour_tr:02d}:00+ (TR) günlük durum özeti gönderiliyor...")
            d_subj, d_tg, d_txt, d_html = build_daily_summary_messages(
                name=product.name,
                size=target_size,
                page_price=product.page_price,
                cart_price=cart_price,
                effective_price=effective_price,
                target_max_price=target_max_price,
                in_stock=product.in_stock,
                url=product.url,
                cart_price_qty2_per_unit=cart_qty2_unit,
                cart_price_qty2_total=cart_qty2_total,
            )
            if args.dry_run:
                print("[DRY-RUN] Günlük özet gönderilmedi. Önizleme:\n" + d_txt)
            else:
                d_results = notify_all(d_subj, d_tg, d_txt, d_html)
                sent_any = False
                for ch, (ok, msg) in d_results.items():
                    print(f"  [{ch.upper()}] {'OK' if ok else 'HATA'}: {msg}")
                    if ok:
                        sent_any = True
                        if ch == "telegram":
                            sent_tg_this_run = True
                if sent_any:
                    state.last_daily_summary_date = tr_today_str()

        if cfg.get("notify_every_check", False) and not sent_tg_this_run:
            stock_icon = "✅ Stokta Var" if product.in_stock else "❌ Stok Yok"
            stock_plain = "Stokta Var" if product.in_stock else "Stok Yok"
            safe_name = html.escape(product.name)
            safe_url = html.escape(product.url, quote=True)

            cart_part_tg = (
                f"\n🛒 <b>Sepet (1 Adet):</b> {format_tl(cart_price)}"
                if cart_price is not None
                else "\n🛒 <b>Sepet (1 Adet):</b> Okunamadı"
            )
            qty2_part_tg = (
                f"\n🛒🛒 <b>Sepet (2 Adet → Adet Başı):</b> {format_tl(cart_qty2_unit)} "
                f"(Toplam: {format_tl(cart_qty2_total)})"
                if cart_qty2_unit is not None
                else ""
            )
            cart_part_txt = (
                f"\nSepet (1 Adet): {format_tl(cart_price)}"
                if cart_price is not None
                else "\nSepet (1 Adet): Okunamadı"
            )
            qty2_part_txt = (
                f"\nSepet (2 Adet -> Adet Başı): {format_tl(cart_qty2_unit)} (Toplam: {format_tl(cart_qty2_total)})"
                if cart_qty2_unit is not None
                else ""
            )
            cart_part_html = (
                f"<p><strong>Sepet (1 Adet):</strong> {format_tl(cart_price)}</p>"
                if cart_price is not None
                else "<p><strong>Sepet (1 Adet):</strong> Okunamadı</p>"
            )
            qty2_part_html = (
                f"<p><strong>Sepet (2 Adet → Adet Başı):</strong> {format_tl(cart_qty2_unit)} "
                f"(Toplam: {format_tl(cart_qty2_total)})</p>"
                if cart_qty2_unit is not None
                else ""
            )

            hb_subj = f"FashFed 30dk Kontrol: {format_tl(effective_price)} - {product.name}"
            heartbeat_tg = (
                f"⏱️ <b>FashFed Fiyat Takibi</b>\n\n"
                f"👟 <b>Ürün:</b> {safe_name}\n"
                f"📏 <b>Beden:</b> {html.escape(target_size)} ({stock_icon})\n\n"
                f"🏷️ <b>Ürün Sayfası:</b> {format_tl(product.page_price)}"
                f"{cart_part_tg}"
                f"{qty2_part_tg}\n\n"
                f"🎯 <b>Hedef Eşik:</b> &lt;= {format_tl(target_max_price)}\n"
                f"🔗 <a href=\"{safe_url}\">Ürüne Git</a>"
            )
            heartbeat_txt = (
                f"FashFed 30dk Kontrol\n\n"
                f"Ürün: {product.name}\n"
                f"Beden: {target_size} ({stock_plain})\n\n"
                f"Ürün Sayfası: {format_tl(product.page_price)}"
                f"{cart_part_txt}"
                f"{qty2_part_txt}\n\n"
                f"Hedef Eşik: <= {format_tl(target_max_price)}\n"
                f"Link: {product.url}\n"
            )
            heartbeat_html = (
                f"<h3>FashFed Fiyat Takibi</h3>"
                f"<p><strong>Ürün:</strong> {product.name}</p>"
                f"<p><strong>Beden:</strong> {target_size} ({stock_plain})</p>"
                f"<p><strong>Ürün Sayfası:</strong> {format_tl(product.page_price)}</p>"
                f"{cart_part_html}"
                f"{qty2_part_html}"
                f"<p><strong>Hedef Eşik:</strong> &lt;= {format_tl(target_max_price)}</p>"
                f"<p><a href='{product.url}'>Ürüne Git</a></p>"
            )
            if args.dry_run:
                print("[DRY-RUN] 30dk Telegram + E-posta durum mesajı:\n" + heartbeat_txt)
            else:
                hb_results = notify_all(hb_subj, heartbeat_tg, heartbeat_txt, heartbeat_html)
                for ch, (ok, msg) in hb_results.items():
                    print(f"  [{ch.upper()}-30DK] {'OK' if ok else 'HATA'}: {msg}")

    state.last_page_price = product.page_price
    state.last_cart_price = cart_price
    state.last_cart_price_qty2_per_unit = cart_qty2_unit
    state.last_cart_error = cart_res.error if cart_res else None
    state.last_effective_price = effective_price
    state.last_in_stock = product.in_stock
    state.last_checked_at = utc_now_iso()

    if not args.dry_run:
        save_state(STATE_PATH, state)
        print(f"[Durum] {STATE_PATH.name} güncellendi.")
    else:
        print("[DRY-RUN] state.json değiştirilmedi.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
