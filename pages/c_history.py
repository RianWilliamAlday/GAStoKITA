import flet as ft
import os, time, re
from datetime import datetime, date, timedelta
from pages.sidebar import Sidebar
from pages.c_api_client import get_cashier_history, get_unified_history, export_history_csv, save_receipt_pdf

DARK_RED   = "#8B0000"
RED = "#8B0000"
GREEN_BUTTON = "#118C4F"

PRINTER_NAME = "XP-58H"

_PRINTER_STATUS_BAD = 0x2 | 0x80 | 0x1000     
_PRINTER_ATTR_WORK_OFFLINE = 0x400            
_JOB_CONTROL_DELETE = 5

def _spooler_name(printer_name: str):
    import win32print
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    for p in win32print.EnumPrinters(flags):
        n = p[2]
        if n.lower() == printer_name.lower() or n.lower().endswith("\\" + printer_name.lower()):
            return n
    return None

def printer_is_ready(printer_name: str):
    try:
        import win32print
    except Exception:
        return None
    try:
        name = _spooler_name(printer_name)
        if not name:
            return False
        h = win32print.OpenPrinter(name)
        try:
            info = win32print.GetPrinter(h, 2)
        finally:
            win32print.ClosePrinter(h)
        if info.get("Status", 0) & _PRINTER_STATUS_BAD:
            return False
        if info.get("Attributes", 0) & _PRINTER_ATTR_WORK_OFFLINE:
            return False
        return True
    except Exception as ex:
        print(f"[history] printer status check failed: {ex}")
        return None

def _queued_job_ids(printer_name: str):
    try:
        import win32print
        name = _spooler_name(printer_name)
        if not name:
            return None
        h = win32print.OpenPrinter(name)
        try:
            return {j["JobId"] for j in win32print.EnumJobs(h, 0, -1, 1)}
        finally:
            win32print.ClosePrinter(h)
    except Exception:
        return None

def wait_until_printed(printer_name: str, jobs_before, wait: float = 6.0) -> bool:
    if jobs_before is None:
        return True
    try:
        import win32print
        name = _spooler_name(printer_name)
        if not name:
            return True
        deadline = time.time() + wait
        while True:
            h = win32print.OpenPrinter(name)
            try:
                mine = [j["JobId"] for j in win32print.EnumJobs(h, 0, -1, 1) if j["JobId"] not in jobs_before]
                if not mine:
                    return True
                if time.time() >= deadline:
                    for jid in mine:
                        try:
                            win32print.SetJob(h, jid, 0, None, _JOB_CONTROL_DELETE)
                        except Exception as ex:
                            print(f"[history] could not delete stuck job {jid}: {ex}")
                    return False
            finally:
                win32print.ClosePrinter(h)
            time.sleep(0.4)
    except Exception as ex:
        print(f"[history] print queue check failed: {ex}")
        return True

def _num(v, default=0.0):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default

def build_receipt_payload(s: dict) -> dict:
    tx_type = str(s.get("product_type", "fuel")).lower()
    total = _num(s.get("total_amount"))
    paid = _num(s.get("paid_amount") or s.get("amount_paid") or s.get("cash_given") or s.get("cash"), total)
    change = _num(s.get("change_amount") or s.get("change") or s.get("change_given"))

    items = []
    try:
        from pages.receipt import build_items_list
        items = build_items_list(s) or []
    except Exception as ex:
        print(f"[history] build_items_list failed: {ex}")

    if not items:
        name = str(s.get("product_name") or "").replace("₱", "P").strip()
        qty = _num(s.get("quantity"))
        m = re.search(r"\(([\d.]+)\s*(L|pcs?)\)", name, re.I)
        if qty <= 0 and m:
            qty = _num(m.group(1))
        base_name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()

        unit_price = _num(s.get("unit_price") or s.get("base_price") or s.get("price_per_liter") or s.get("price"))
        pre_discount = _num(s.get("subtotal"), total + _num(s.get("discount_amount")))

        if tx_type == "fuel" and qty > 0:
            price = unit_price or pre_discount / qty
            items.append(f"{(base_name or 'Fuel').split()[0]} {qty:.3f}L x P{price:.2f}")
        elif tx_type == "oil" and qty > 0:
            brand = str(s.get("brand") or "").strip()
            oil_name = base_name or "Oil"
            if brand and brand.lower() not in oil_name.lower():
                oil_name = f"{brand} {oil_name}"
            price = unit_price or pre_discount / qty
            items.append(f"{oil_name} {int(qty)} x P{price:.2f}")
        elif name:
            items = [part.strip() for part in re.split(r"\s\+\s|(?<=\)),\s*", name) if part.strip()]

    discount_amt = _num(s.get("discount_amount"))
    discount_label = str(s.get("discount_label") or "Discount").replace("₱", "P") if discount_amt > 0 else ""
    is_split = str(s.get("payment_method", "")).lower() == "split"
    gcash_part = _num(s.get("gcash_amount")) if is_split else 0.0
    grand_total = _num(s.get("grand_total"), total) if is_split else total
    cash_due = max(grand_total - gcash_part, 0.0) if gcash_part else total
    subtotal_amt = _num(s.get("subtotal"), grand_total + discount_amt) if discount_amt > 0 else grand_total
    cash_paid = max(paid - gcash_part, 0.0) if gcash_part else paid

    return {
        "label": "" if items else str(s.get("product_name", "")).replace("₱", "P"),
        "details": "",
        "total": cash_due,
        "paid": cash_paid,
        "change": change,
        "items": items,
        "discount": discount_amt,
        "discount_label": discount_label,
        "subtotal": subtotal_amt,
        "gcash": gcash_part,
        "grand_total": grand_total,
    }

def cashier_history(page: ft.Page, auth: dict):
    page.title = "Transaction History"
    page.bgcolor = "#F5F5F5"
    page.padding = 0
    page.theme = ft.Theme(color_scheme_seed=DARK_RED)

    sidebar = Sidebar(page, auth, active="history")

    cache = auth.get("history_cache", {})

    total_sales_text = ft.Text(f"₱{cache.get('total_amount', 0):,.2f}" if cache else "₱0.00", size=20, weight=ft.FontWeight.BOLD, color="#4CAF50")
    transactions_text = ft.Text(str(cache.get("total_count", 0)) if cache else "0", size=20, weight=ft.FontWeight.BOLD, color="#1565C0")
    
    cached_sales = cache.get("sales", [])

    fuel_count_init = cache.get("total_fuel_count", sum(1 if s.get("product_type") == "fuel" else str(s.get("product_name", "")).count("L)") for s in cached_sales))
    oil_count_init  = cache.get("total_oil_count", sum(1 if s.get("product_type") == "oil" else str(s.get("product_name", "")).count("pcs)") for s in cached_sales))

    fuel_sales_text = ft.Text(str(fuel_count_init), size=20, weight=ft.FontWeight.BOLD, color="#C62828")
    oil_sales_text  = ft.Text(str(oil_count_init), size=20, weight=ft.FontWeight.BOLD, color="#6A1B9A")

    pagination_state = {
        "current_page": 1,
        "page_size": 50,
        "total_count": cache.get("total_count", 0)
    }

    type_dropdown = ft.DropdownM2(
        label="Type", value="all", filled=True, fill_color="white", border_radius=6, 
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=110, 
        options=[ft.dropdownm2.Option("all","All"), ft.dropdownm2.Option("fuel","Fuel"), ft.dropdownm2.Option("oil","Oils")]
    )

    known_attendants = set(s.get("attendant_name") for s in cached_sales if s.get("attendant_name"))

    attendant_dropdown = ft.DropdownM2(
        label="Attendant", value="all", filled=True, fill_color="white", border_radius=6, 
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=180, 
        options=[ft.dropdownm2.Option("all", "All Attendants")]
    )

    known_fuel_products = {s.get("product_name") for s in cached_sales if s.get("product_type") == "fuel" and s.get("product_name")}
    known_oil_products  = {s.get("product_name") for s in cached_sales if s.get("product_type") == "oil" and s.get("product_name")}
    last_loaded_sales = {"data": cached_sales}

    product_dropdown = ft.DropdownM2(
        label="Product", value="all", filled=True, fill_color="white", border_radius=6,
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=160,
        options=[ft.dropdownm2.Option("all", "All Products")]
    )

    max_pages_init = max(1, (pagination_state["total_count"] + pagination_state["page_size"] - 1) // pagination_state["page_size"])
    page_info_text = ft.Text(f"Page 1 of {max_pages_init}", size=13, weight=ft.FontWeight.BOLD, color="#555555")
    prev_btn = ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, icon_color=DARK_RED, tooltip="Previous Page", disabled=True)
    next_btn = ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, icon_color=DARK_RED, tooltip="Next Page", disabled=(pagination_state["current_page"] >= max_pages_init))

    def is_mounted(control):
        try:
            return control.page is not None
        except (RuntimeError, AttributeError):
            return False

    def safe_ui_refresh(*controls):
        for c in controls:
            try:
                if is_mounted(c):
                    c.update()
            except Exception as ue:
                print(f"[history] control update failed: {ue}")

    def refresh_attendants(sales_list: list):
        new_names = {s.get("attendant_name") for s in sales_list if s.get("attendant_name")}
        if new_names - known_attendants or len(attendant_dropdown.options) == 1:
            known_attendants.update(new_names)
            curr_val = attendant_dropdown.value
            opts = [ft.dropdownm2.Option("all", "All Attendants")]
            for name in sorted(known_attendants):
                opts.append(ft.dropdownm2.Option(name, name))
            attendant_dropdown.options = opts
            attendant_dropdown.value = curr_val if curr_val in [o.key for o in opts] else "all"
            safe_ui_refresh(attendant_dropdown)

    def rebuild_product_options():
        t = type_dropdown.value
        names = known_fuel_products if t == "fuel" else known_oil_products if t == "oil" else (known_fuel_products | known_oil_products)
        curr_val = product_dropdown.value
        opts = [ft.dropdownm2.Option("all", "All Products")] + [ft.dropdownm2.Option(n, n) for n in sorted(names)]
        product_dropdown.options = opts
        product_dropdown.value = curr_val if curr_val in [o.key for o in opts] else "all"
        safe_ui_refresh(product_dropdown)

    def refresh_products(sales_list: list):
        known_fuel_products.update(s.get("product_name") for s in sales_list if s.get("product_type") == "fuel" and s.get("product_name"))
        known_oil_products.update(s.get("product_name") for s in sales_list if s.get("product_type") == "oil" and s.get("product_name"))
        rebuild_product_options()

    def apply_product_filter(sales: list):
        if product_dropdown.value and product_dropdown.value != "all":
            return [s for s in sales if product_dropdown.value in s.get("product_name", "")]
        return sales

    refresh_attendants(cached_sales)
    refresh_products(cached_sales)

    def handle_from_date_change(e):
        if from_datepicker.value:
            val = from_datepicker.value
            from_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_dropdown.value = "all"
            pagination_state["current_page"] = 1
            safe_ui_refresh(period_dropdown, from_date)
            load_data(silent=False)

    def handle_to_date_change(e):
        if to_datepicker.value:
            val = to_datepicker.value
            to_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_dropdown.value = "all"
            pagination_state["current_page"] = 1
            safe_ui_refresh(period_dropdown, to_date)
            load_data(silent=False)

    from_datepicker = ft.DatePicker(on_change=handle_from_date_change)
    to_datepicker = ft.DatePicker(on_change=handle_to_date_change)
    page.overlay.extend([from_datepicker, to_datepicker])

    def open_from_picker(e):
        from_datepicker.open = True
        page.update()

    def open_to_picker(e):
        to_datepicker.open = True
        page.update()

    def clear_from_date(e):
        from_date.value = ""
        from_datepicker.value = None
        period_dropdown.value = "all"
        pagination_state["current_page"] = 1
        safe_ui_refresh(period_dropdown, from_date)
        load_data(silent=False)

    def clear_to_date(e):
        to_date.value = ""
        to_datepicker.value = None
        period_dropdown.value = "all"
        pagination_state["current_page"] = 1
        safe_ui_refresh(period_dropdown, to_date)
        load_data(silent=False)

    def handle_period_change(e):
        today = date.today()
        if period_dropdown.value == "daily":
            from_date.value = today.strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif period_dropdown.value == "weekly":
            from_date.value = (today - timedelta(days=6)).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif period_dropdown.value == "monthly":
            from_date.value = today.replace(day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif period_dropdown.value == "yearly":
            from_date.value = today.replace(month=1, day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif period_dropdown.value == "all":
            from_date.value = ""
            to_date.value = ""
            from_datepicker.value = None
            to_datepicker.value = None

        pagination_state["current_page"] = 1
        safe_ui_refresh(from_date, to_date)
        load_data(silent=False)

    period_dropdown = ft.DropdownM2(
        label="Period", value="all", filled=True, fill_color="white", border_radius=6, 
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=130, 
        options=[
            ft.dropdownm2.Option("all","All"),
            ft.dropdownm2.Option("daily","Daily"), 
            ft.dropdownm2.Option("weekly","Weekly"), 
            ft.dropdownm2.Option("monthly","Monthly"),
            ft.dropdownm2.Option("yearly","Yearly")
        ],
        on_change=handle_period_change
    )

    from_date = ft.TextField(
        label="From Date", hint_text="Select date", read_only=True, filled=True, fill_color="white", 
        border_radius=6, border_color="#CCCCCC", focused_border_color=DARK_RED, width=170, 
        text_style=ft.TextStyle(size=13),
        suffix=ft.Row(
            controls=[
                ft.IconButton(icon=ft.Icons.CLEAR, icon_size=16, icon_color="#888888", on_click=clear_from_date, tooltip="Clear From Date"),
                ft.IconButton(icon=ft.Icons.CALENDAR_MONTH, icon_size=18, icon_color=DARK_RED, on_click=open_from_picker, tooltip="Select From Date"),
            ],
            tight=True, spacing=0,
        ),
        on_click=open_from_picker
    )
    to_date = ft.TextField(
        label="To Date", hint_text="Select date", read_only=True, filled=True, fill_color="white", 
        border_radius=6, border_color="#CCCCCC", focused_border_color=DARK_RED, width=170, 
        text_style=ft.TextStyle(size=13),
        suffix=ft.Row(
            controls=[
                ft.IconButton(icon=ft.Icons.CLEAR, icon_size=16, icon_color="#888888", on_click=clear_to_date, tooltip="Clear To Date"),
                ft.IconButton(icon=ft.Icons.CALENDAR_MONTH, icon_size=18, icon_color=DARK_RED, on_click=open_to_picker, tooltip="Select To Date"),
            ],
            tight=True, spacing=0,
        ),
        on_click=open_to_picker
    )

    columns = ["Attendant", "Date & Time", "Type", "Item", "Pump", "Quantity", "Amount", "Paid", "Change", "Payment", "Action"]
    col_widths = [110, 140, 75, 240, 85, 85, 80, 80, 80, 70, 80]

    def header_cell(text, width): 
        return ft.Container(content=ft.Text(text, size=12, color="#555555", weight=ft.FontWeight.W_600), width=width, padding=ft.Padding.symmetric(horizontal=8, vertical=10))
    def data_cell(text, width, bold=False, color="#111111"): 
        return ft.Container(content=ft.Text(text, size=12, color=color, weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL, overflow=ft.TextOverflow.ELLIPSIS), width=width, padding=ft.Padding.symmetric(horizontal=8, vertical=12))
    
    def item_cell(text, width):
        return ft.Container(
            width=width,
            padding=ft.Padding.symmetric(horizontal=8, vertical=8),
            alignment=ft.Alignment(-1, 0),
            content=ft.Row(
                scroll=ft.ScrollMode.AUTO,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(text, size=12, color="#111111", no_wrap=True)
                ]
            )
        )

    def fuel_badge(label: str):
        lbl = str(label or "fuel").lower()
        bg = "#C62828" if lbl == "fuel" else "#6A1B9A" if lbl == "oil" else "#0F3057"
        icon = (
            ft.Icons.LOCAL_GAS_STATION if lbl == "fuel" 
            else ft.Icons.WATER_DROP if lbl == "oil" 
            else ft.Icons.SHOPPING_CART
        )
        return ft.Container(
            content=ft.Row(
                controls=[
                    ft.Icon(icon, size=12, color="white"), 
                    ft.Text(lbl, size=11, color="white", weight=ft.FontWeight.BOLD)
                ], 
                spacing=4, tight=True
            ), 
            bgcolor=bg, border_radius=12, padding=ft.Padding.symmetric(horizontal=8, vertical=4)
        )

    table_header = ft.Container(content=ft.Row(controls=[header_cell(col, col_widths[i]) for i, col in enumerate(columns)], spacing=0), border=ft.Border.only(bottom=ft.BorderSide(1, "#E0E0E0")))
    
    def show_snack(msg, color=DARK_RED):
        snack = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=color, open=True)
        page.overlay.append(snack)
        page.update()

    def go_back(e):
        from pages.select_pa import pa_selection
        page.controls.clear()
        page.add(pa_selection(page, auth))
        page.update()

    def make_summary_card(label, text_control, icon, icon_color):
        return ft.Container(
            content=ft.Column(controls=[ft.Row(controls=[ft.Text(label, size=12, color="#555555"), ft.Icon(icon, size=16, color=icon_color)], spacing=6), text_control], spacing=6, tight=True),
            bgcolor="white", border_radius=8, padding=ft.Padding.symmetric(horizontal=16, vertical=14), width=160, shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        )

    def reprint_receipt(s: dict):
        def bg_print():
            tx_type = s.get("product_type", "fuel")
            sale_id = s.get("id") or s.get("sale_id")
            payload = build_receipt_payload(s)
            print(f"[history] reprint row: {s}")
            print(f"[history] reprint payload: {payload}")
            try:
                from pages.change import (
                    print_receipt_bluetooth, print_receipt_usb,
                    BT_COM_PORT, BT_MAC, PRINTER_MODE,
                )
                mode = (PRINTER_MODE or "auto").lower()
                method = None
                errors = []

                if mode in ("auto", "bluetooth") and (mode == "bluetooth" or BT_COM_PORT or BT_MAC):
                    try:
                        print_receipt_bluetooth(payload)
                        method = "Bluetooth"
                    except Exception as bt_err:
                        errors.append(f"Bluetooth: {bt_err}")

                if method is None and mode in ("auto", "usb"):
                    try:
                        if printer_is_ready(PRINTER_NAME) is False:
                            raise RuntimeError(f"{PRINTER_NAME} is not connected or is offline")
                        jobs_before = _queued_job_ids(PRINTER_NAME)
                        print_receipt_usb(payload, PRINTER_NAME)
                        if not wait_until_printed(PRINTER_NAME, jobs_before):
                            raise RuntimeError("the printer is not responding")
                        method = "USB"
                    except Exception as usb_err:
                        errors.append(f"USB: {usb_err}")

                if method is None:
                    raise RuntimeError(" | ".join(errors) or f"no printer method available for mode '{mode}'")
                show_snack(f"Receipt printed directly to thermal printer ({method})!", color=GREEN_BUTTON)
            except Exception as err:
                print(f"[history] Thermal printer error: {err}. Falling back to PDF...")
                try:
                    from pages.change import log_print_error
                    log_print_error(f"[history] thermal printer error, falling back to PDF: {err}")
                except Exception:
                    pass
                try:
                    receipt_no = s.get("receipt_no") or f"REC-{sale_id}"
                    pdf_id = s.get("receipt_no") if str(tx_type).lower() == "multi" else sale_id
                    if not pdf_id:
                        raise ValueError("this sale has no id/reference")
                    path = save_receipt_pdf(auth, pdf_id, receipt_no, tx_type)
                    show_snack(f"Printer failed ({str(err)[:90]}) - Receipt PDF saved to {path}", color=GREEN_BUTTON)
                except Exception as pdf_err:
                    show_snack(f"Failed to generate receipt: {pdf_err}", color=DARK_RED)

        page.run_thread(bg_print)

    def build_rows(sales: list, search_query=""):
        if search_query:
            sq = search_query.lower()
            sales = [s for s in sales if sq in s.get("product_name","").lower() or sq in s.get("attendant_name","").lower() or sq in s.get("pump_name","").lower()]

        rows = []
        for i, s in enumerate(sales):
            try: dt_str = datetime.fromisoformat(str(s.get("sold_at","")).replace("Z","+00:00")).strftime("%b %d, %Y, %I:%M %p")
            except: dt_str = str(s.get("sold_at",""))[:16]

            total_amt = float(s.get("total_amount") or 0.0)
            qty_val   = float(s.get("quantity") or 0.0)
            paid      = float(s.get("paid_amount") or s.get("amount_paid") or s.get("cash_given") or s.get("cash") or total_amt)
            change    = float(s.get("change_amount") or s.get("change") or s.get("change_given") or 0.0)

            print_button = ft.Container(
                content=ft.Row([
                    ft.Icon(ft.Icons.PRINT, size=13, color=DARK_RED),
                    ft.Text("Print", size=11, weight=ft.FontWeight.BOLD, color=DARK_RED)
                ], spacing=3, tight=True, alignment=ft.MainAxisAlignment.CENTER),
                border=ft.Border.all(1, DARK_RED),
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=6, vertical=4),
                ink=True,
                on_click=lambda e, sale=s: reprint_receipt(sale),
                tooltip="Reprint Receipt"
            )

            action_cell = ft.Container(
                content=print_button,
                width=col_widths[10],
                padding=ft.Padding.symmetric(horizontal=4, vertical=8),
                alignment=ft.Alignment(0, 0)
            )

            row = ft.Container(
                content=ft.Row(controls=[
                    data_cell(s.get("attendant_name","Unknown"), col_widths[0]), 
                    data_cell(dt_str, col_widths[1]),
                    ft.Container(content=fuel_badge(s.get("product_type","")), width=col_widths[2], padding=ft.Padding.symmetric(horizontal=8, vertical=8)),
                    item_cell(s.get("product_name",""), col_widths[3]), 
                    data_cell(s.get("pump_name","-") or "-", col_widths[4]),
                    data_cell(f"{qty_val:.1f}{s.get('unit','')}", col_widths[5]), 
                    data_cell(f"₱{total_amt:.2f}", col_widths[6], bold=True, color=DARK_RED),
                    data_cell(f"₱{paid:.2f}", col_widths[7], bold=True), 
                    data_cell(f"₱{change:.2f}", col_widths[8], color="#2E7D32"),
                    data_cell(s.get("payment_method","cash"), col_widths[9]), 
                    action_cell,
                ], spacing=0), bgcolor="#FAFAFA" if i%2==0 else "white", border=ft.Border.only(bottom=ft.BorderSide(1, "#F0F0F0")),
            )
            rows.append(row)

        if not rows:
            rows = [ft.Container(padding=20, content=ft.Text("No transactions found", size=13, color="#888888", text_align=ft.TextAlign.CENTER))]
        return rows

    initial_controls = [table_header]
    if cache:
        initial_controls.extend(build_rows(cached_sales, ""))
    else:
        initial_controls.append(ft.Container(padding=20, content=ft.Row([ft.ProgressRing(width=16, height=16, color=DARK_RED), ft.Text("Loading transactions...", size=13, color="#777777")], spacing=10)))

    table_column = ft.Column(controls=initial_controls, spacing=0, scroll=ft.ScrollMode.ADAPTIVE)

    def load_data(silent=True):
        if not silent and is_mounted(table_column):
            table_column.controls = [
                table_header, 
                ft.Container(
                    padding=20, 
                    content=ft.Row([
                        ft.ProgressRing(width=16, height=16, color=DARK_RED), 
                        ft.Text("Updating transactions...", size=13, color="#777777")
                    ], spacing=10)
                )
            ]
            safe_ui_refresh(table_column)

        def bg():
            time.sleep(0.1)
            sd = from_date.value.strip() if from_date.value else None
            ed = to_date.value.strip() if to_date.value else None
            try: 
                if sd: date.fromisoformat(sd)
            except: sd = None
            try: 
                if ed: date.fromisoformat(ed)
            except: ed = None

            ptype = type_dropdown.value if type_dropdown.value != "all" else None
            att_name = attendant_dropdown.value if attendant_dropdown.value != "all" else None

            try:
                user_obj = auth.get("user") if isinstance(auth.get("user"), dict) else {}
                cashier_id = auth.get("user_id") or auth.get("id") or user_obj.get("id")

                if cashier_id:
                    data = get_cashier_history(
                        auth,
                        cashier_id=cashier_id,
                        product_type=ptype,
                        attendant_name=att_name,
                        start_date=sd,
                        end_date=ed,
                        page=pagination_state["current_page"],
                        page_size=pagination_state["page_size"]
                    )
                else:
                    data = get_unified_history(
                        auth,
                        product_type=ptype,
                        attendant_name=att_name,
                        start_date=sd,
                        end_date=ed,
                        page=pagination_state["current_page"],
                        page_size=pagination_state["page_size"]
                    )

                auth["history_cache"] = data

                total_sales_text.value = f"₱{float(data.get('total_amount',0) or 0):,.2f}"
                total_cnt = int(data.get("total_count",0) or 0)
                transactions_text.value = str(total_cnt)
                pagination_state["total_count"] = total_cnt

                sales = data.get("sales",[]) or []

                fuel_sales_text.value = str(data.get("total_fuel_count", 0))
                oil_sales_text.value  = str(data.get("total_oil_count", 0))

                refresh_attendants(sales)
                refresh_products(sales)
                last_loaded_sales["data"] = sales

                table_column.controls = [table_header] + build_rows(apply_product_filter(sales))

                max_pages = max(1, (total_cnt + pagination_state["page_size"] - 1) // pagination_state["page_size"])
                page_info_text.value = f"Page {pagination_state['current_page']} of {max_pages}"
                prev_btn.disabled = (pagination_state["current_page"] <= 1)
                next_btn.disabled = (pagination_state["current_page"] >= max_pages)

                safe_ui_refresh(
                    total_sales_text, 
                    transactions_text, 
                    fuel_sales_text, 
                    oil_sales_text, 
                    table_column,
                    page_info_text,
                    prev_btn,
                    next_btn
                )
            except Exception as ex:
                print(f"[history] load_data error: {ex}")
                if not auth.get("history_cache"):
                    table_column.controls = [
                        table_header, 
                        ft.Container(padding=20, content=ft.Text(f"Failed to load transactions: {ex}", size=13, color="#C62828"))
                    ]
                    safe_ui_refresh(table_column)

        page.run_thread(bg)

    def on_prev_page(e):
        if pagination_state["current_page"] > 1:
            pagination_state["current_page"] -= 1
            load_data(silent=False)

    def on_next_page(e):
        max_pages = max(1, (pagination_state["total_count"] + pagination_state["page_size"] - 1) // pagination_state["page_size"])
        if pagination_state["current_page"] < max_pages:
            pagination_state["current_page"] += 1
            load_data(silent=False)

    prev_btn.on_click = on_prev_page
    next_btn.on_click = on_next_page

    def handle_type_change(e):
        pagination_state["current_page"] = 1
        rebuild_product_options()
        load_data(silent=False)

    def handle_product_change(e):
        filtered = apply_product_filter(last_loaded_sales["data"])
        table_column.controls = [table_header] + build_rows(filtered)
        safe_ui_refresh(table_column)

    def handle_attendant_change(e):
        pagination_state["current_page"] = 1
        load_data(silent=False)

    type_dropdown.on_change = handle_type_change
    product_dropdown.on_change = handle_product_change
    attendant_dropdown.on_change = handle_attendant_change

    def do_export(e):
        def bg():
            time.sleep(0.05)
            try:
                sd, ed = from_date.value.strip() if from_date.value else None, to_date.value.strip() if to_date.value else None
                ptype = type_dropdown.value if type_dropdown.value != "all" else None
                csv_text = export_history_csv(auth, product_type=ptype, start_date=sd, end_date=ed)
                downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
                os.makedirs(downloads_dir, exist_ok=True)
                filename = f"sales_{sd or 'all'}_{ed or 'all'}.csv"
                path = os.path.join(downloads_dir, filename)
                with open(path, "w", encoding="utf-8", newline="") as f: f.write(csv_text)
                show_snack(f"Exported to Downloads: {filename}", "#2E7D32")
            except Exception as ex:
                show_snack(f"Export failed: {ex}", DARK_RED)
        page.run_thread(bg)

    export_button = ft.Button(content="EXPORT CSV", icon=ft.Icons.DOWNLOAD, bgcolor=DARK_RED, color="white", style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6), text_style=ft.TextStyle(size=13, weight=ft.FontWeight.BOLD)), height=40, on_click=do_export)

    summary_row = ft.Row(controls=[
        make_summary_card("Total Sales", total_sales_text, ft.Icons.TRENDING_UP, "#4CAF50"),
        make_summary_card("Transactions", transactions_text, ft.Icons.LIST_ALT, "#1565C0"),
        make_summary_card("Fuel Sales", fuel_sales_text, ft.Icons.LOCAL_GAS_STATION, "#C62828"),
        make_summary_card("Oil Sales", oil_sales_text, ft.Icons.WATER_DROP, "#6A1B9A"),
    ], spacing=12)

    filters_section = ft.Container(
        content=ft.Column(controls=[
            ft.Text("Filters", size=14, weight=ft.FontWeight.BOLD, color="#222222"), 
            ft.Container(height=8), 
            ft.Row(controls=[type_dropdown, product_dropdown, attendant_dropdown, period_dropdown, from_date, to_date], spacing=12, wrap=True)
        ], spacing=0, tight=True),
        bgcolor="white", border_radius=8, padding=ft.Padding.symmetric(horizontal=20, vertical=16), shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
    )

    pagination_row = ft.Container(
        content=ft.Row(
            controls=[
                ft.Text("Page Size: 50", size=12, color="#777777"),
                ft.Row([prev_btn, page_info_text, next_btn], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        ),
        padding=ft.Padding.symmetric(horizontal=16, vertical=8)
    )

    table_section = ft.Container(
        content=ft.Column([table_column, pagination_row], spacing=0), 
        bgcolor="white", border_radius=8, 
        shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)), 
        clip_behavior=ft.ClipBehavior.HARD_EDGE, 
        expand=True
    )

    header = ft.Container(
        bgcolor=RED, height=100, padding=20,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(spacing=10, controls=[
                    sidebar.menu_button(),
                    ft.Text("History", size=28, weight=ft.FontWeight.BOLD, color="white"),
                ]),
                ft.Row(spacing=15, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                    ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"),
                    ft.Container(width=70, height=70, bgcolor="white", border_radius=12,
                        content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN)),
                ]),
            ],
        ),
    )

    footer = ft.Container(height=80, bgcolor=RED)

    content = ft.Container(
        content=ft.Column(controls=[summary_row, ft.Container(height=16), filters_section, ft.Container(height=16), table_section, ft.Container(height=16), ft.Row(controls=[export_button], alignment=ft.MainAxisAlignment.END)], scroll=ft.ScrollMode.ADAPTIVE, spacing=0, expand=True),
        padding=ft.Padding.all(24), expand=True,
    )

    load_data(silent=True)

    return sidebar.wrap(ft.Column(controls=[header, content, footer], spacing=0, expand=True))