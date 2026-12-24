from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

TR_TZ = timezone(timedelta(hours=3))


@dataclass
class TrackerState:
    last_page_price: float | None = None
    last_cart_price: float | None = None
    last_cart_price_qty2_per_unit: float | None = None
    last_effective_price: float | None = None
    last_in_stock: bool | None = None
    last_notified_price: float | None = None
    last_notified_at: str | None = None
    last_checked_at: str | None = None
    last_daily_summary_date: str | None = None
    last_cart_error: str | None = None
    session_expired_notified: bool = False
    mango_last_in_stock: bool | None = None
    mango_last_notified_in_stock: bool = False
    mango_last_price: float | None = None
    mango_last_error: str | None = None


def load_state(path: Path) -> TrackerState:
    if not path.exists():
        return TrackerState()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return TrackerState(
            last_page_price=data.get("last_page_price"),
            last_cart_price=data.get("last_cart_price"),
            last_cart_price_qty2_per_unit=data.get("last_cart_price_qty2_per_unit"),
            last_effective_price=data.get("last_effective_price"),
            last_in_stock=data.get("last_in_stock"),
            last_notified_price=data.get("last_notified_price"),
            last_notified_at=data.get("last_notified_at"),
            last_checked_at=data.get("last_checked_at"),
            last_daily_summary_date=data.get("last_daily_summary_date"),
            last_cart_error=data.get("last_cart_error"),
            session_expired_notified=bool(data.get("session_expired_notified", False)),
            mango_last_in_stock=data.get("mango_last_in_stock"),
            mango_last_notified_in_stock=bool(data.get("mango_last_notified_in_stock", False)),
            mango_last_price=data.get("mango_last_price"),
            mango_last_error=data.get("mango_last_error"),
        )
    except (json.JSONDecodeError, OSError):
        return TrackerState()


def save_state(path: Path, state: TrackerState) -> None:
    path.write_text(
        json.dumps(asdict(state), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tr_today_str(now_utc: datetime | None = None) -> str:
    dt = (now_utc or datetime.now(timezone.utc)).astimezone(TR_TZ)
    return dt.strftime("%Y-%m-%d")


def should_send_daily_summary(
    state: TrackerState,
    target_hour_tr: int = 9,
    now_utc: datetime | None = None,
) -> bool:
    """Return True once per day (Turkey time UTC+3) at or after target_hour_tr."""
    dt_tr = (now_utc or datetime.now(timezone.utc)).astimezone(TR_TZ)
    today_str = dt_tr.strftime("%Y-%m-%d")
    if dt_tr.hour < target_hour_tr:
        return False
    return state.last_daily_summary_date != today_str


def should_notify_price_drop(
    effective_price: float,
    in_stock: bool,
    target_max_price: float,
    state: TrackerState,
    min_drop_to_renotify: float = 50.0,
    notify_on_out_of_stock: bool = False,
) -> tuple[bool, str]:
    """Decide whether a price-drop alert should be sent, with anti-spam protection."""
    if effective_price > target_max_price:
        return False, f"Fiyat ({effective_price:.2f}) hedef üstünde ({target_max_price:.2f})."

    if not in_stock and not notify_on_out_of_stock:
        return False, "Fiyat hedef aralıkta ancak 39 numara stokta değil."

    if state.last_notified_price is None:
        return True, "Fiyat ilk kez hedef aralığa düştü!"

    if effective_price <= state.last_notified_price - min_drop_to_renotify:
        return (
            True,
            f"Fiyat önceki bildirime göre daha da düştü ({state.last_notified_price:.2f} -> {effective_price:.2f}).",
        )

    return (
        False,
        f"Bu fiyat seviyesi için daha önce bildirim gönderildi (son bildirim: {state.last_notified_price:.2f}).",
    )
