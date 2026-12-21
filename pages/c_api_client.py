import requests, pathlib
from typing import Optional, Dict, Any

from config import get_api_url

def __getattr__(name):
    if name == "API_URL":
        return get_api_url()
    raise AttributeError(name)
DEFAULT_ATTENDANTS = ["Attendant 1", "Attendant 2", "Attendant 3"]
PUMP_MAP = {"Regular 1":1,"Regular 2":2,"Premium 1":3,"Premium 2":4,"Diesel 1":5,"Diesel 2":6}

def _headers(auth: dict):
    token = auth.get("access_token") or auth.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}

def get_fuels(auth: dict):
    r = requests.get(f"{get_api_url()}/api/fuels", headers=_headers(auth), timeout=5)
    r.raise_for_status()
    return r.json()

def get_oils(auth: dict):
    r = requests.get(f"{get_api_url()}/oils", headers=_headers(auth), timeout=5)
    if r.status_code == 404:
        r = requests.get(f"{get_api_url()}/api/oils", headers=_headers(auth), timeout=5)
    r.raise_for_status()
    return r.json()

def _apply_discount(payload: dict, discount_type=None, discount_value=0.0):
    try:
        value = float(discount_value or 0)
    except (TypeError, ValueError):
        value = 0.0
    if discount_type and value > 0:
        payload["discount_type"] = str(discount_type).lower()
        payload["discount_value"] = round(value, 2)

def create_fuel_sale(auth: dict, pump_id: int, liters_sold: float, attendant_name: str, payment_method: str = "cash", amount_paid: float = 0, gcash_amount: float = 0.0, discount_type: str = None, discount_value: float = 0.0):
    payload = {"pump_id": pump_id, "liters_sold": liters_sold, "attendant_name": attendant_name, "payment_method": payment_method, "amount_paid": amount_paid}
    if gcash_amount:
        payload["gcash_amount"] = round(float(gcash_amount), 2)
    _apply_discount(payload, discount_type, discount_value)
    r = requests.post(f"{get_api_url()}/api/sales/fuel", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Fuel sale failed {r.status_code}")
    return r.json()

def create_oil_sale(auth: dict, oil_id: int, quantity: int, attendant_name: str, payment_method: str = "cash", amount_paid: float = 0, gcash_amount: float = 0.0, discount_type: str = None, discount_value: float = 0.0):
    payload = {"oil_id": oil_id, "quantity": quantity, "payment_method": payment_method, "attendant_name": attendant_name, "amount_paid": amount_paid}
    if gcash_amount:
        payload["gcash_amount"] = round(float(gcash_amount), 2)
    _apply_discount(payload, discount_type, discount_value)
    r = requests.post(f"{get_api_url()}/api/sales/oil", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Oil sale failed {r.status_code}")
    return r.json()

def get_unified_history(auth: dict, product_type=None, attendant_name=None, start_date=None, end_date=None, page=1, page_size=100):
    params = {"page": page, "page_size": page_size}
    if product_type and product_type != "all": params["product_type"] = product_type
    if attendant_name and attendant_name != "all": params["attendant_name"] = attendant_name
    if start_date: params["start_date"] = start_date
    if end_date: params["end_date"] = end_date
    r = requests.get(f"{get_api_url()}/api/sales/history", params=params, headers=_headers(auth), timeout=8)
    r.raise_for_status()
    return r.json()

def get_cashier_history(auth: dict, cashier_id: int, product_type=None, attendant_name=None, start_date=None, end_date=None, payment_method=None, page=1, page_size=50):
    params = {"page": page, "page_size": page_size}
    if product_type and product_type != "all": params["product_type"] = product_type
    if attendant_name and attendant_name != "all": params["attendant_name"] = attendant_name
    if payment_method: params["payment_method"] = payment_method
    if start_date: params["start_date"] = start_date
    if end_date: params["end_date"] = end_date
    r = requests.get(f"{get_api_url()}/api/employees/{cashier_id}/history", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch cashier history ({r.status_code})")
    return r.json()

def submit_multi_sale(auth: dict, *args, **kwargs):
    data = {}
    for a in args:
        if a is None:
            continue
        if isinstance(a, dict):
            data.update(a)
        elif isinstance(a, (list, tuple)):
            first = a[0] if a else {}
            if isinstance(first, dict) and "pump_id" in first:
                data["fuel_items"] = list(a)
            elif isinstance(first, dict) and ("oil_id" in first or "oil_product_id" in first):
                data["oil_items"] = list(a)
            elif not a:
                pass
            else:
                raise TypeError(f"submit_multi_sale: can't tell what this list is: {a!r}")
        elif isinstance(a, str):
            if a.strip().lower() in ("cash", "gcash", "split"):
                data["payment_method"] = a.strip().lower()
            else:
                data["attendant_name"] = a
        elif isinstance(a, (int, float)) and not isinstance(a, bool):
            data["amount_paid"] = float(a)
        else:
            raise TypeError(f"submit_multi_sale: unexpected argument {a!r}")
    data.update(kwargs)

    if data.get("gcash_amount"):
        data["gcash_amount"] = round(float(data["gcash_amount"]), 2)
    else:
        data.pop("gcash_amount", None)

    _apply_discount(data, data.pop("discount_type", None), data.pop("discount_value", 0))

    cart = auth.get("cart", {})
    if "fuel_items" not in data or not data["fuel_items"]:
        data["fuel_items"] = cart.get("fuel_items", [])
    if "oil_items" not in data or not data["oil_items"]:
        data["oil_items"] = cart.get("oil_items", [])

    if "attendant_name" not in data or not data["attendant_name"]:
        attendant = auth.get("selected_attendant") or auth.get("name") or auth.get("user") or "Attendant 1"
        if isinstance(attendant, dict):
            attendant = attendant.get("name", "Attendant 1")
        data["attendant_name"] = attendant

    data.setdefault("payment_method", "cash")
    data.setdefault("amount_paid", 0)

    fixed = []
    for o in data["oil_items"]:
        o = dict(o)
        if "oil_id" not in o and "oil_product_id" in o:
            o["oil_id"] = o["oil_product_id"]
        fixed.append(o)
    data["oil_items"] = fixed

    r = requests.post(f"{get_api_url()}/api/sales/multi", json=data, headers=_headers(auth), timeout=15)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Multi sale failed {r.status_code}")
    return r.json()

def download_receipt_pdf(auth: dict, sale_id: int, product_type="fuel"):
    try:
        r = requests.get(
            f"{get_api_url()}/api/receipts/{product_type}/{sale_id}/pdf", 
            headers=_headers(auth), 
            timeout=15
        )
        r.raise_for_status()
        return r.content
    except Exception as ex:
        raise Exception(f"Receipt PDF failed: {ex}")

def save_receipt_pdf(auth: dict, sale_id: int, receipt_no: str, product_type="fuel", save_dir=None):
    pdf_bytes = download_receipt_pdf(auth, sale_id, product_type)
    
    if save_dir is None:
        save_dir = pathlib.Path.home() / "Downloads"
    
    file_path = pathlib.Path(save_dir) / f"receipt_{receipt_no}.pdf"
    file_path.write_bytes(pdf_bytes)
    return str(file_path)

def get_active_attendants(auth: dict):
    try:
        r = requests.get(f"{get_api_url()}/api/employees/attendants/active", headers=_headers(auth), timeout=5)
        if r.status_code == 200:
            data = r.json()
            print(f"[API] /active -> {len(data)} attendants")
            return data
    except Exception as e:
        print(f"[API ERROR] get_active_attendants: {e}")
    return []


def get_attendant_names(auth: dict) -> list[str]:
    try:
        r = requests.get(f"{get_api_url()}/api/employees/attendants/names", headers=_headers(auth), timeout=5)
        if r.status_code == 200:
            names = r.json()
            print(f"[API] /names -> {names}")
            return names if names else DEFAULT_ATTENDANTS
    except Exception as e:
        print(f"[API ERROR] get_attendant_names: {e}")
    active = get_active_attendants(auth)
    if active and isinstance(active[0], dict):
        return [a.get("name") or a.get("display_name") for a in active]

    return DEFAULT_ATTENDANTS

def create_gcash_dialog_checkout(auth: dict, product_type: str = "fuel", attendant_name: str = "", pump_id: int = None, fuel_id: int = None, liters_sold: float = None, oil_product_id: int = None, quantity: int = None, fuel_items: list = None, oil_items: list = None, discount_type: str = None, discount_value: float = 0.0):
    payload = {
        "product_type": product_type,
        "attendant_name": attendant_name
    }
    if product_type == "multi":
        payload["fuel_items"] = fuel_items or []
        payload["oil_items"] = oil_items or []
    elif product_type == "fuel":
        if pump_id is not None: payload["pump_id"] = pump_id
        if fuel_id is not None: payload["fuel_id"] = fuel_id
        if liters_sold is not None: payload["liters_sold"] = float(liters_sold)
    else:
        if oil_product_id is not None: payload["oil_product_id"] = int(oil_product_id)
        if quantity is not None: payload["quantity"] = int(quantity)

    _apply_discount(payload, discount_type, discount_value)
    r = requests.post(f"{get_api_url()}/api/payments/gcash/dialog-checkout", json=payload, headers=_headers(auth), timeout=15)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"GCash checkout failed {r.status_code}: {r.text}")
    return r.json()

def check_gcash_status(auth: dict, checkout_id: str):
    r = requests.get(f"{get_api_url()}/api/payments/gcash/status/{checkout_id}", headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"GCash status check failed {r.status_code}")
    return r.json()

def manual_confirm_gcash(auth: dict, sale_id: int, product_type: str = "fuel", gcash_ref: str = None):
    params = {"product_type": product_type}
    if gcash_ref: params["gcash_ref"] = gcash_ref
    r = requests.post(f"{get_api_url()}/api/payments/gcash/manual-confirm/{sale_id}", params=params, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Manual confirm failed {r.status_code}")
    return r.json()

def export_history_csv(auth: dict, product_type=None, start_date=None, end_date=None):
    params = {}
    if product_type and product_type != "all": params["product_type"] = product_type
    if start_date: params["start_date"] = start_date
    if end_date: params["end_date"] = end_date
    try:
        r = requests.get(f"{get_api_url()}/api/sales/history/export", params=params, headers=_headers(auth), timeout=15)
        r.raise_for_status()
        return r.text
    except Exception as ex:
        raise Exception(f"Export failed: {ex}")

def get_attendance_logs(auth: dict, start_date: Optional[str] = None, end_date: Optional[str] = None):
    params = {}
    if start_date: params["start_date"] = start_date
    if end_date: params["end_date"] = end_date
    r = requests.get(f"{get_api_url()}/api/employees/attendance/logs", params=params, headers=_headers(auth), timeout=8)
    r.raise_for_status()
    return r.json()

def get_attendance_summary(auth: dict, target_date: Optional[str] = None):
    params = {}
    if target_date: params["target_date"] = target_date

    r = requests.get(f"{get_api_url()}/api/employees/attendance/summary", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch attendance summary ({r.status_code})")
    return r.json()

def auto_login_clock_in(auth: dict, notes: str = "System Login Auto Clock-In"):
    user_obj = auth.get("user") if isinstance(auth.get("user"), dict) else {}
    user_id = auth.get("user_id") or auth.get("id") or user_obj.get("id")
    
    if not user_id:
        return None

    payload = {"user_id": int(user_id), "notes": notes}
    try:
        r = requests.post(f"{get_api_url()}/api/employees/user-attendance/login-clock-in", json=payload, headers=_headers(auth), timeout=8)
        if r.status_code == 200:
            return r.json()
    except Exception as ex:
        print(f"[AUTO CLOCK-IN ERROR] {ex}")
    return None

def clock_out_user(auth: dict, user_id: int, attendance_id: Optional[int] = None,
                   clock_out_time: Optional[str] = None, notes: Optional[str] = None):
    """
    POST /api/employees/user-attendance/clock-out
    payload: { "user_id": int, "attendance_id": int | None, "clock_out_time": str | None, "notes": str | None }
    Closes a cashier/user login shift (attendance_id = one specific record, e.g. admin clicking a row).
    """
    payload = {
        "user_id": int(user_id),
        "attendance_id": int(attendance_id) if attendance_id else None,
        "clock_out_time": clock_out_time if clock_out_time else None,
        "notes": notes if notes else None
    }
    r = requests.post(f"{get_api_url()}/api/employees/user-attendance/clock-out", json=payload, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Clock-out failed ({r.status_code})")
    return r.json()

def auto_logout_clock_out(auth: dict, notes: str = "System Logout Auto Clock-Out"):
    user_obj = auth.get("user") if isinstance(auth.get("user"), dict) else {}
    user_id = auth.get("user_id") or auth.get("id") or user_obj.get("id")
    if not user_id:
        return None
    try:
        return clock_out_user(auth, user_id, notes=notes)
    except Exception as ex:
        print(f"[AUTO CLOCK-OUT ERROR] {ex}")
        return None

def _auth_user_id(auth: dict):
    user_obj = auth.get("user") if isinstance(auth.get("user"), dict) else {}
    return auth.get("user_id") or auth.get("id") or user_obj.get("id")

def get_my_clock_status(auth: dict) -> Dict[str, Any]:
    user_id = _auth_user_id(auth)
    if not user_id:
        raise Exception("No logged-in user")
    r = requests.get(f"{get_api_url()}/api/employees/user-attendance/status", params={"user_id": int(user_id)}, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch clock status ({r.status_code})")
    return r.json()

def clock_out_me(auth: dict, clock_out_time: Optional[str] = None, notes: Optional[str] = None, attendance_id: Optional[int] = None):
    user_id = _auth_user_id(auth)
    if not user_id:
        raise Exception("No logged-in user")
    return clock_out_user(auth, user_id, attendance_id=attendance_id, clock_out_time=clock_out_time, notes=notes)