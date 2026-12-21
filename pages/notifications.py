import os
import threading
from typing import Dict, List, Tuple
import requests

CHECK_EVERY_SECONDS = 300
FIRST_CHECK_DELAY = 5
INCLUDE_EARLY_WARNING = True
APP_NAME = "GAStoKITA"
MAX_LINES = 3
ICON_FILE = os.path.join("assets", "GAStoKITA.png")

_lock = threading.Lock()
_thread = None
_stop = threading.Event()
_auth: dict = {}
_known: Dict[Tuple[str, int], str] = {}

def _notify(title: str, message: str) -> bool:
    try:
        from winotify import Notification, audio
        icon = os.path.abspath(ICON_FILE) if os.path.exists(ICON_FILE) else ""
        toast = Notification(app_id=APP_NAME, title=title, msg=message, icon=icon, duration="long")
        toast.set_audio(audio.Default, loop=False)
        toast.show()
        return True
    except ImportError:
        pass
    except Exception as ex:
        print(f"[low-stock] winotify failed: {ex}")

    try:
        from plyer import notification
        notification.notify(title=title, message=message, app_name=APP_NAME, timeout=15)
        return True
    except Exception as ex:
        print(f"[low-stock] no notification backend available (pip install winotify): {ex}")
        print(f"[low-stock] {title} | {message}")
        return False

def _fetch(auth: dict) -> List[dict]:
    from pages.c_api_client import API_URL, _headers
    r = requests.get(
        f"{API_URL}/api/notifications/low-stock",
        params={"product_type": "all", "include_warning": INCLUDE_EARLY_WARNING},
        headers=_headers(auth), timeout=8,
    )
    r.raise_for_status()
    return r.json().get("items", []) or []

def _key(item: dict) -> Tuple[str, int]:
    return (item.get("product_type", ""), int(item.get("product_id") or 0))

RANK = {"nearing": 1, "low": 2, "critical": 3}

def _level(it: dict) -> str:
    if it.get("urgency") == "critical":
        return "critical"
    stock = float(it.get("current_stock") or 0)
    threshold = float(it.get("threshold") or 0)
    if threshold <= 0:
        return "low"
    if stock <= threshold * 0.5:
        return "critical"
    return "low" if stock <= threshold else "nearing"


def find_new_alerts(items, known):
    alerts, new_known = [], {}
    for it in items:
        k = _key(it)
        level = _level(it)
        new_known[k] = level
        if RANK[level] > RANK.get(known.get(k), 0):
            alerts.append(it)
    return alerts, new_known

def _num(v) -> str:
    v = float(v or 0)
    return f"{v:,.0f}" if v.is_integer() else f"{v:,.1f}"

def _line(it: dict) -> str:
    note = " (nearing)" if _level(it) == "nearing" else ""
    return f"{it.get('product_name', 'Item')}: {_num(it.get('current_stock'))} {it.get('unit', '')} left{note}"

def build_message(alerts: List[dict]) -> Tuple[str, str]:
    alerts = sorted(alerts, key=lambda x: (-RANK[_level(x)],
                                           (x.get("current_stock") or 0) / (x.get("threshold") or 1)))
    levels = [_level(a) for a in alerts]
    prefix = "CRITICAL - " if "critical" in levels else ""

    if len(alerts) == 1:
        a = alerts[0]
        label = "Nearing restock level" if levels[0] == "nearing" else "Low stock"
        title = f"{prefix}{label}: {a.get('product_name', 'Item')}"
        body = (f"{_num(a.get('current_stock'))} {a.get('unit', '')} left "
                f"(restock level {_num(a.get('threshold'))} {a.get('unit', '')})")
        return title, body

    if all(lv == "nearing" for lv in levels):
        title = f"{len(alerts)} products nearing restock level"
    elif "nearing" in levels:
        title = f"{prefix}Stock alert: {len(alerts)} products"
    else:
        title = f"{prefix}Low stock: {len(alerts)} products need restocking"
    lines = [_line(a) for a in alerts[:MAX_LINES]]
    if len(alerts) > MAX_LINES:
        lines.append(f"...and {len(alerts) - MAX_LINES} more")
    return title, "\n".join(lines)

def check_now() -> int:
    global _known
    with _lock:
        auth = _auth
    if not auth:
        return 0
    try:
        items = _fetch(auth)
    except Exception as ex:
        print(f"[low-stock] check skipped: {ex}")
        return 0

    with _lock:
        alerts, _known = find_new_alerts(items, _known)
    if alerts:
        title, body = build_message(alerts)
        _notify(title, body)
    return len(alerts)

def _loop():
    if _stop.wait(FIRST_CHECK_DELAY):
        return
    while not _stop.is_set():
        try:
            check_now()
        except Exception as ex:
            print(f"[low-stock] unexpected error: {ex}")
        if _stop.wait(CHECK_EVERY_SECONDS):
            return

def start_low_stock_notifier(auth: dict):
    global _thread, _auth
    with _lock:
        _auth = auth
        if _thread is not None and _thread.is_alive():
            return
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="low-stock-notifier", daemon=True)
        _thread.start()

def stop_low_stock_notifier():
    global _thread, _auth, _known
    _stop.set()
    with _lock:
        _auth = {}
        _known = {}
    _thread = None

if __name__ == "__main__":
    demo = [
        {"product_type": "fuel", "product_id": 1, "product_name": "Diesel", "unit": "L",
         "current_stock": 320.5, "threshold": 1000, "urgency": "critical"},
        {"product_type": "oil", "product_id": 4, "product_name": "Shell Helix Ultra", "unit": "pcs",
         "current_stock": 4, "threshold": 5, "urgency": "warning"},
        {"product_type": "oil", "product_id": 5, "product_name": "Petron Rev-X", "unit": "pcs",
         "current_stock": 7, "threshold": 5, "urgency": "warning"},
    ]
    t, b = build_message(demo)
    print(t, "|", b)
    _notify(t, b)