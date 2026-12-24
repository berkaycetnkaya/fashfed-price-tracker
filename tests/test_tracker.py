from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from notifier import format_tl, send_email, send_telegram
from scraper_cart import _extract_summary_prices, _is_logged_out_or_blocked
from scraper_public import normalize_fashfed_url, parse_price, parse_product_from_html
from state_manager import TrackerState, should_notify_price_drop, should_send_daily_summary


def test_normalize_fashfed_url_fixes_double_question_mark_and_utm():
    raw = (
        "https://www.fashfed.com/urun/ugg-classic-ultra-mini-platform-kadin-kahverengi-bot-1135092-2/"
        "?seller_id=1&integration_renk=CHE&integration_beden=39"
        "?utm_source=fashfed_app&utm_medium=app_product_share&utm_campaign=app_product_share"
    )
    cleaned = normalize_fashfed_url(raw)
    assert cleaned == (
        "https://www.fashfed.com/urun/ugg-classic-ultra-mini-platform-kadin-kahverengi-bot-1135092-2/"
        "?seller_id=1&integration_renk=CHE&integration_beden=39"
    )


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("14499", 14499.0),
        ("14499.50", 14499.5),
        ("14.499,00 TL", 14499.0),
        ("9.850,90 TL", 9850.9),
        ("9.999 TL", 9999.0),
        (9500, 9500.0),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


def test_parse_product_from_html_extracts_json_ld():
    sample_html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Product",
      "name": "UGG Classic Ultra Mini Platform Kadın Kahverengi Bot",
      "sku": "1-4723987",
      "offers": {
        "@type": "Offer",
        "priceCurrency": "try",
        "price": "14499",
        "availability": "https://schema.org/InStock"
      }
    }
    </script>
    </head></html>
    """
    res = parse_product_from_html(sample_html, "https://www.fashfed.com/urun/test")
    assert res.name == "UGG Classic Ultra Mini Platform Kadın Kahverengi Bot"
    assert res.sku == "1-4723987"
    assert res.page_price == 14499.0
    assert res.currency == "TRY"
    assert res.in_stock is True


def test_extract_summary_prices_from_basket_text():
    text = """
    Sepetim (1 Ürün)
    UGG Classic Ultra Mini Platform Kadın Kahverengi Bot
    Beden: 39
    Ara Toplam: 14.499,00 TL
    Sepette İndirim: -4.500,00 TL
    Ödenecek Tutar
    9.999,00 TL
    """
    cart_price, discount = _extract_summary_prices(text)
    assert cart_price == 9999.0
    assert discount == 4500.0


def test_logged_out_detection():
    assert _is_logged_out_or_blocked("https://www.fashfed.com/login", "Giriş", require_auth=True) is True
    assert _is_logged_out_or_blocked("https://www.fashfed.com/basket/", "Sepetim Ödenecek Tutar 9.999 TL", require_auth=True) is False
    assert _is_logged_out_or_blocked("https://www.fashfed.com/basket/", "Sepetim Ödenecek Tutar 9.999 TL", require_auth=False) is False


def test_should_notify_anti_spam_logic():
    state = TrackerState()

    # Above threshold -> no
    ok, _ = should_notify_price_drop(14499.0, True, 10000.0, state)
    assert ok is False

    # Below threshold but out of stock -> no
    ok, _ = should_notify_price_drop(9800.0, False, 10000.0, state)
    assert ok is False

    # First time below threshold & in stock -> yes
    ok, _ = should_notify_price_drop(9900.0, True, 10000.0, state)
    assert ok is True

    # Already notified at 9900 -> small drop (20 TL) -> no
    state.last_notified_price = 9900.0
    ok, _ = should_notify_price_drop(9880.0, True, 10000.0, state, min_drop_to_renotify=50.0)
    assert ok is False

    # Bigger drop (>= 50 TL) -> yes
    ok, _ = should_notify_price_drop(9500.0, True, 10000.0, state, min_drop_to_renotify=50.0)
    assert ok is True


def test_format_tl():
    assert format_tl(14499.0) == "14.499 TL"
    assert format_tl(9850.5) == "9.850,50 TL"
    assert format_tl(None) == "-"


def test_send_telegram_mock(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:ABC")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "99999")
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    with patch("notifier.httpx.post", return_value=mock_resp) as mock_post:
        ok, _ = send_telegram("Test")
        assert ok is True
        mock_post.assert_called_once()


def test_send_email_mock(monkeypatch):
    # Empty SMTP_HOST/SMTP_PORT simulates unset GitHub Actions secrets
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("SMTP_PORT", "")
    monkeypatch.setenv("SMTP_USER", "user@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("EMAIL_TO", "one@hotmail.com, two@gmail.com; three@outlook.com")
    with patch("notifier.smtplib.SMTP") as mock_smtp:
        ok, _ = send_email("Konu", "Mesaj")
        assert ok is True
        mock_smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=20)
        smtp_inst = mock_smtp.return_value.__enter__.return_value
        smtp_inst.login.assert_called_once_with("user@gmail.com", "abcdefghijklmnop")
        _, kwargs = smtp_inst.send_message.call_args
        assert kwargs["to_addrs"] == ["one@hotmail.com", "two@gmail.com", "three@outlook.com"]


def test_should_send_daily_summary():
    state = TrackerState()
    # 08:30 TR (05:30 UTC) -> too early
    assert should_send_daily_summary(state, target_hour_tr=9, now_utc=datetime(2026, 12, 18, 5, 30, tzinfo=timezone.utc)) is False
    # 09:05 TR (06:05 UTC) -> send!
    assert should_send_daily_summary(state, target_hour_tr=9, now_utc=datetime(2026, 12, 18, 6, 5, tzinfo=timezone.utc)) is True
    # Already sent today -> False
    state.last_daily_summary_date = "2026-12-18"
    assert should_send_daily_summary(state, target_hour_tr=9, now_utc=datetime(2026, 12, 18, 6, 35, tzinfo=timezone.utc)) is False
    # Next day 09:00 TR (06:00 UTC) -> send again!
    assert should_send_daily_summary(state, target_hour_tr=9, now_utc=datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)) is True


def test_telegram_html_has_no_unescaped_le():
    from main import build_daily_summary_messages, build_price_alert_messages

    _, alert_tg, _, _ = build_price_alert_messages(
        "UGG", "39", 14499.0, 9999.0, 9999.0, 10000.0, True, "https://www.fashfed.com/urun/x?a=1&b=2"
    )
    _, daily_tg, _, _ = build_daily_summary_messages(
        "UGG", "39", 14499.0, 13049.1, 13049.1, 10000.0, True, "https://www.fashfed.com/urun/x?a=1&b=2"
    )
    assert "<=" not in alert_tg
    assert "<=" not in daily_tg
    assert "&lt;=" in daily_tg
    assert "&amp;" in daily_tg


def test_extract_fashfed_qty2_basket_text():
    from scraper_cart import _has_two_items_in_basket

    text = """
    Ara toplam(2 ürün)
    28.998,00 TL
    -2.899,80 TL
    Ürünlerin Toplamı
    26.098,20 TL
    Sepeti Onayla (2 ürün)
    """
    assert _has_two_items_in_basket(text) is True
    total, discount = _extract_summary_prices(text)
    assert total == 26098.2
    assert discount == 2899.8
    assert round(total / 2.0, 2) == 13049.1


def test_email_recipient_routing_always_vs_alert_only(monkeypatch):
    from notifier import get_email_recipients

    monkeypatch.delenv("EMAIL_TO", raising=False)
    monkeypatch.setenv("EMAIL_TO_ALWAYS", "hep@hotmail.com")
    monkeypatch.setenv("EMAIL_TO_ALERT_ONLY", "sadece_indirim@gmail.com, hep@hotmail.com")

    # 30-min / daily summary -> only EMAIL_TO_ALWAYS
    assert get_email_recipients(include_alert_only=False) == ["hep@hotmail.com"]
    # Price drop alert -> both (deduplicated)
    assert get_email_recipients(include_alert_only=True) == ["hep@hotmail.com", "sadece_indirim@gmail.com"]


def test_parse_mango_stock_and_price():
    from scraper_mango import parse_mango_price, parse_mango_stock

    stock_payload = {
        "colors": {
            "99": {
                "sizes": {
                    "35": {"available": True},
                    "38": {"available": False},
                    "39": {"available": False},
                    "41": {"available": True},
                }
            }
        }
    }
    in_stock, avail = parse_mango_stock(stock_payload, color_id="99", target_size="39")
    assert in_stock is False
    assert avail == ["35", "41"]

    stock_payload["colors"]["99"]["sizes"]["39"]["available"] = True
    in_stock2, avail2 = parse_mango_stock(stock_payload, color_id="99", target_size="39")
    assert in_stock2 is True
    assert "39" in avail2

    price_payload = {
        "99": {
            "default": {
                "price": 4799.99,
                "previousPrices": {"originalShop": 7999.99},
                "discountRate": 40.0,
            }
        }
    }
    price, orig, disc = parse_mango_price(price_payload, color_id="99")
    assert price == 4799.99
    assert orig == 7999.99
    assert disc == 40.0
