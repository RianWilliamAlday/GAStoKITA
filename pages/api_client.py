import requests, pathlib
from typing import Optional, Dict, Any, List

from config import get_api_url

def __getattr__(name):
    if name == "API_URL":
        return get_api_url()
    raise AttributeError(name)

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

def restock_fuel(auth: dict, fuel_id: int, liters_added: float, cost: float = 0, supplier: str = "Admin", selling_price: float = 0):
    payload = {"liters_added": liters_added, "cost": cost, "selling_price": float(selling_price)}
    if supplier and isinstance(supplier, str) and supplier.strip():
        payload["supplier"] = supplier.strip()
    r = requests.post(f"{get_api_url()}/api/fuels/{fuel_id}/restock", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def update_fuel_price(auth: dict, fuel_id: int, new_price: float):
    r = requests.patch(f"{get_api_url()}/api/fuels/{fuel_id}/price", json={"price": new_price}, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def update_fuel_threshold(auth: dict, fuel_id: int, new_threshold: float):
    r = requests.patch(f"{get_api_url()}/api/fuels/{fuel_id}/threshold", json={"threshold": new_threshold}, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def dipstick_convert(auth: dict, cm: int, fuel_name: str):
    r = requests.get(f"{get_api_url()}/api/fuels/dipstick", params={"cm": cm, "fuel_name": fuel_name}, headers=_headers(auth), timeout=5)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def sync_dipstick(auth: dict, fuel_id: int, cm: int):
    r = requests.post(f"{get_api_url()}/api/fuels/{fuel_id}/sync-dipstick?cm={cm}", headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def create_oil_product(auth: dict, brand: str, name: str, stock: int, price: float, cost: float = 0.0, variant: str = "", low_threshold: int = 5):
    payload = {"brand": brand, "name": name, "variant": variant or None, "stock": stock, "price": price, "cost": cost, "low_stock_threshold": low_threshold}
    r = requests.post(f"{get_api_url()}/oils/", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def restock_oil(auth: dict, oil_id: int, quantity: int, unit_cost: float, supplier: str = "Admin"):
    payload = {"quantity_added": quantity, "unit_cost": unit_cost, "supplier": supplier}
    r = requests.post(f"{get_api_url()}/oils/{oil_id}/restock", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail)
    return r.json()

def get_peak_hours(auth: dict, days: int = 30, product_type: str = "all", fuel_id=None, oil_id=None):
    params = {"days": days, "product_type": product_type}
    if fuel_id: params["fuel_id"] = fuel_id
    if oil_id: params["oil_id"] = oil_id
    r = requests.get(f"{get_api_url()}/analytics/peak-hours", params=params, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_heatmap(auth: dict, days: int = 30, product_type: str = "fuel"):
    r = requests.get(f"{get_api_url()}/analytics/heatmap", params={"days": days, "product_type": product_type}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_sales_trend(auth: dict, days: int = 30):
    r = requests.get(f"{get_api_url()}/analytics/sales-trend", params={"days": days}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_fuel_profit_margins(auth: dict, days: int = 30):
    r = requests.get(f"{get_api_url()}/analytics/profit-margins/fuel", params={"days": days}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_unified_profit_margins(auth: dict, days: int = 30):
    r = requests.get(f"{get_api_url()}/analytics/profit-margins/unified", params={"days": days}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_revenue_summary(auth: dict, days: int = 30):
    r = requests.get(f"{get_api_url()}/analytics/revenue/summary", params={"days": days}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
    return r.json()

def get_daily_liters_summary(auth: dict, fuel_id: Optional[int] = None):
    params = {"fuel_id": fuel_id} if fuel_id else {}
    r = requests.get(f"{get_api_url()}/api/sales/daily-liters-summary", params=params, headers=_headers(auth), timeout=8)
    r.raise_for_status()
    return r.json()

def get_top_oils(auth: dict, days: int = 30, limit: int = 5):
    r = requests.get(f"{get_api_url()}/analytics/oil/top-selling", params={"days": days, "limit": limit}, headers=_headers(auth), timeout=10)
    r.raise_for_status()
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


def update_oil(auth: dict, oil_id: int, payload: dict):
    r = requests.put(f"{get_api_url()}/oils/{oil_id}", json=payload, headers=_headers(auth), timeout=10)
    if r.status_code != 200:
        raise Exception(f"Server error ({r.status_code}): {r.text}")
    return r.json()

def get_attendant_rankings(auth, days=30, product_type="all", sort_by="revenue", limit=10, include_breakdown=False):
    r = requests.get(f"{get_api_url()}/analytics/attendants/ranking", params={
        "days": days, "product_type": product_type, "sort_by": sort_by, "limit": limit, "include_breakdown": include_breakdown
    }, headers=_headers(auth), timeout=10)
    r.raise_for_status(); return r.json()

def get_attendant_performance(auth, attendant_name, days=30):
    r = requests.get(f"{get_api_url()}/analytics/attendants/{attendant_name}/performance", params={"days": days}, headers=_headers(auth), timeout=10)
    r.raise_for_status(); return r.json()

def get_unified_expenses(auth: dict, start_date: Optional[str] = None, end_date: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {}
    if start_date: params["start_date"] = start_date
    if end_date: params["end_date"] = end_date
    r = requests.get(f"{get_api_url()}/expenses/", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch expenses ({r.status_code})")
    return r.json()

def create_operational_expense(
    auth: dict, 
    category: str, 
    amount: float, 
    description: str = "", 
    expense_date: Optional[str] = None
) -> Dict[str, Any]:
    payload = {
        "category": category, 
        "amount": amount, 
        "description": description
    }
    if expense_date:
        payload["expense_date"] = expense_date
        
    r = requests.post(
        f"{get_api_url()}/expenses/", 
        json=payload,
        headers=_headers(auth), 
        timeout=8
    )
    if r.status_code >= 400:
        try: 
            detail = r.json().get("detail")
        except Exception: 
            detail = r.text
        raise Exception(detail or f"Record operational expense failed ({r.status_code})")
    return r.json()

def delete_operational_expense(auth: dict, expense_id: int) -> Dict[str, Any]:
    r = requests.delete(f"{get_api_url()}/expenses/{expense_id}", headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Delete operational expense failed ({r.status_code})")
    return r.json()

def get_cashiers(auth: dict) -> List[Dict[str, Any]]:
    r = requests.get(f"{get_api_url()}/api/employees/", headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch cashiers ({r.status_code})")
    return r.json()

def get_attendants(auth: dict, include_inactive: bool = False) -> List[Dict[str, Any]]:
    params = {"include_inactive": include_inactive}
    r = requests.get(f"{get_api_url()}/api/employees/cashiers", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch attendants ({r.status_code})")
    return r.json()

def create_attendant(auth: dict, name: str, employee_id: str = None, contact: str = None) -> Dict[str, Any]:
    payload = {"name": name, "employee_id": employee_id, "contact": contact}
    r = requests.post(f"{get_api_url()}/api/employees/attendants", json=payload, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to add attendant ({r.status_code})")
    return r.json()

def update_attendant(auth: dict, attendant_id: int, name: str = None, employee_id: str = None, contact: str = None, is_active: bool = None) -> Dict[str, Any]:
    payload = {}
    if name is not None: payload["name"] = name
    if employee_id is not None: payload["employee_id"] = employee_id
    if contact is not None: payload["contact"] = contact
    if is_active is not None: payload["is_active"] = is_active
    
    r = requests.put(f"{get_api_url()}/api/employees/attendants/{attendant_id}", json=payload, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to update attendant ({r.status_code})")
    return r.json()

def delete_attendant(auth: dict, attendant_id: int, force: bool = False) -> Dict[str, Any]:
    params = {"force": force}
    r = requests.delete(f"{get_api_url()}/api/employees/attendants/{attendant_id}", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to delete attendant ({r.status_code})")
    return r.json()

def get_low_stock(auth: dict, include_warning=True, product_type: str = "all"):
    try:
        r = requests.get(f"{get_api_url()}/api/notifications/low-stock", params={"product_type":product_type,"include_warning":include_warning}, headers=_headers(auth), timeout=5)
        r.raise_for_status()
        return r.json()
    except Exception as ex:
        print(f"[low-stock] {ex}")
        return {"total_count":0, "items":[]}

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

def upload_oil_image(auth: dict, oil_id: int, file_bytes: bytes, file_name: str) -> dict:
    headers = {"Authorization": f"Bearer {auth.get('token')}"}
    files = {"file": (file_name, file_bytes, "image/jpeg")}
    res = requests.post(f"{get_api_url()}/oils/{oil_id}/upload-image", headers=headers, files=files)
    if res.status_code != 200:
        raise Exception(f"Failed to upload image: {res.text}")
    return res.json()

def clock_out_user(auth: dict, user_id: int, attendance_id: Optional[int] = None,
                   clock_out_time: Optional[str] = None, notes: Optional[str] = None):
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

def get_admin_attendance_overview(auth: dict, target_date: Optional[str] = None):
    params = {}
    if target_date:
        params["target_date"] = target_date

    r = requests.get(f"{get_api_url()}/api/employees/admin/attendance/overview", params=params, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"Failed to fetch admin overview ({r.status_code})")
    return r.json()

def _user_request(method: str, auth: dict, path: str, fail_msg: str, **kwargs) -> Dict[str, Any]:
    r = requests.request(method, f"{get_api_url()}{path}", headers=_headers(auth), timeout=8, **kwargs)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except: detail = r.text
        raise Exception(detail or f"{fail_msg} ({r.status_code})")
    return r.json()

def create_cashier_account(auth: dict, name: str, email: str, password: str) -> Dict[str, Any]:
    payload = {"name": name, "email": email, "password": password, "role": "employee"}
    return _user_request("POST", auth, "/api/auth/create-account", "Failed to create account", json=payload)

def deactivate_user(auth: dict, user_id: int) -> Dict[str, Any]:
    return _user_request("POST", auth, f"/api/auth/users/{user_id}/deactivate", "Failed to deactivate account")

def reactivate_user(auth: dict, user_id: int) -> Dict[str, Any]:
    return _user_request("POST", auth, f"/api/auth/users/{user_id}/reactivate", "Failed to reactivate account")

def delete_user(auth: dict, user_id: int) -> Dict[str, Any]:
    return _user_request("DELETE", auth, f"/api/auth/users/{user_id}", "Failed to delete account")

def _fail(r, fallback: str):
    try:
        detail = r.json().get("detail")
    except Exception:
        detail = r.text
    raise Exception(detail if isinstance(detail, str) and detail else f"{fallback} ({r.status_code})")

def get_attendant_logins(auth: dict) -> List[Dict[str, Any]]:
    r = requests.get(f"{get_api_url()}/clock/admin/attendants", headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        _fail(r, "Failed to load attendant logins")
    return r.json()

def set_attendant_login(auth: dict, attendant_id: int, username: str, password: str) -> Dict[str, Any]:
    payload = {"username": username, "password": password}
    r = requests.put(f"{get_api_url()}/clock/admin/attendants/{int(attendant_id)}/credentials",
                     json=payload, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        _fail(r, "Failed to save login")
    return r.json()

def remove_attendant_login(auth: dict, attendant_id: int) -> Dict[str, Any]:
    r = requests.delete(f"{get_api_url()}/clock/admin/attendants/{int(attendant_id)}/credentials",
                        headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        _fail(r, "Failed to remove login")
    return r.json()

def reset_attendant_device(auth: dict, attendant_id: int) -> Dict[str, Any]:
    r = requests.delete(f"{get_api_url()}/clock/admin/attendants/{int(attendant_id)}/device",
                        headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        _fail(r, "Failed to reset device")
    return r.json()
def generate_business_report(auth: dict, period_type: str, start_date: Optional[str] = None, end_date: Optional[str] = None, rolling_days: Optional[int] = None) -> Dict[str, Any]:
    payload = {"period_type": period_type}
    if period_type == "custom":
        if rolling_days:
            payload["rolling_days"] = int(rolling_days)
        else:
            payload["start_date"] = start_date
            payload["end_date"] = end_date
    r = requests.post(f"{get_api_url()}/business-reports/generate", json=payload, headers=_headers(auth), timeout=120)
    if r.status_code >= 400:
        _fail(r, "Failed to generate report")
    return r.json()

def list_business_reports(auth: dict, limit: int = 50) -> List[Dict[str, Any]]:
    r = requests.get(f"{get_api_url()}/business-reports", params={"limit": limit}, headers=_headers(auth), timeout=10)
    if r.status_code >= 400:
        _fail(r, "Failed to load report history")
    return r.json()

def download_business_report_pdf(auth: dict, report_id: int) -> bytes:
    r = requests.get(f"{get_api_url()}/business-reports/{int(report_id)}/pdf", headers=_headers(auth), timeout=30)
    if r.status_code >= 400:
        _fail(r, "Failed to export report PDF")
    return r.content

def save_business_report_pdf(auth: dict, report_id: int, save_dir=None) -> str:
    pdf_bytes = download_business_report_pdf(auth, report_id)
    if save_dir is None:
        save_dir = pathlib.Path.home() / "Downloads"
    save_dir = pathlib.Path(save_dir)
    save_dir.mkdir(parents=True, exist_ok=True)
    file_path = save_dir / f"GAStoKITA_Business_Report_{int(report_id)}.pdf"
    file_path.write_bytes(pdf_bytes)
    return str(file_path)

def get_dipstick_logs(auth: dict, fuel_id: int | None = None, limit: int = 50):
    params = {"limit": limit}
    if fuel_id is not None:
        params["fuel_id"] = fuel_id
    r = requests.get(f"{get_api_url()}/api/fuels/dipstick-logs", headers=_headers(auth), params=params, timeout=10)
    r.raise_for_status()
    return r.json()

def clock_out_attendant(auth: dict, attendance_id: int, clock_out_time: Optional[str] = None, notes: Optional[str] = None):
    payload = {"clock_out_time": clock_out_time or None, "note": notes or None}
    r = requests.post(f"{get_api_url()}/clock/admin/shifts/{int(attendance_id)}/close",
                      json=payload, headers=_headers(auth), timeout=8)
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except Exception: detail = r.text
        raise Exception(detail or f"Clock-out failed ({r.status_code})")
    return r.json()