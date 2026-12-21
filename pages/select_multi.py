import flet as ft
import time, threading, io, base64, sys
from pathlib import Path
from pages.c_api_client import API_URL, get_fuels, get_oils, PUMP_MAP, create_gcash_dialog_checkout, check_gcash_status, manual_confirm_gcash

RED = "#8B0000"
LIGHT_GRAY = "#E9E9E9"
WHITE = "white"
COLOR_REGULAR = "#0CA940"
COLOR_PREMIUM = "#E3242B"
COLOR_DIESEL = "#EBB328"
BAR_GREEN = "#12B347"

FALLBACK_PRICES = {
    "Regular": 55.0,
    "Premium": 60.0,
    "Diesel": 50.0,
}

BASE_DIR = Path(__file__).parent if not getattr(sys, 'frozen', False) else Path(sys._MEIPASS)

if getattr(sys, 'frozen', False):
    PROJECT_ROOT = Path(sys._MEIPASS)
else:
    PROJECT_ROOT = Path(__file__).parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

def get_asset_path(relative_path: str) -> str:
    return str(PROJECT_ROOT / relative_path)

GCASH_MIN = 100.0
GCASH_STATIC_QR = get_asset_path("assets/gcash_qr_code.jpg")

def get_available_fifo_batches(fuel: dict | None, fallback_price: float, already_in_cart_liters: float = 0.0) -> list[dict]:
    if not fuel:
        return [{"liters": float("inf"), "price": float(fallback_price)}]

    raw_batches = fuel.get("batches") or []
    if not raw_batches:
        rem = max(0.0, float(fuel.get("actual_liters", 0) or 0) - already_in_cart_liters)
        return [{"liters": rem, "price": float(fuel.get("price", fallback_price))}]

    if len(raw_batches) > 1 and raw_batches[0].get("id", 0) > raw_batches[-1].get("id", 0):
        ordered = list(reversed(raw_batches))
    else:
        ordered = list(raw_batches)

    skip = float(already_in_cart_liters)
    result = []
    for b in ordered:
        rem = float(b.get("liters_remaining", b.get("remaining_liters", 0)) or 0)
        p = float(b.get("selling_price", b.get("price", fallback_price)) or fallback_price)
        if rem <= 0:
            continue
        if skip > 0:
            used = min(rem, skip)
            rem = round(rem - used, 6)
            skip = round(skip - used, 6)
        if rem > 0:
            result.append({"liters": rem, "price": p})
    return result


def fifo_liters_to_amount(liters: float, batches: list[dict]) -> tuple[float, list[tuple[float, float]]]:
    needed = float(liters)
    total = 0.0
    breakdown = []
    for b in batches:
        if needed <= 1e-9:
            break
        take = min(b["liters"], needed)
        total += take * b["price"]
        breakdown.append((take, b["price"]))
        needed -= take
    return round(total, 2), breakdown


def fifo_amount_to_liters(amount_php: float, batches: list[dict]) -> tuple[float, list[tuple[float, float]]]:
    money_left = float(amount_php)
    total_liters = 0.0
    breakdown = []
    for b in batches:
        if money_left <= 1e-9 or b["price"] <= 0:
            break
        max_cost = b["liters"] * b["price"]
        if money_left >= max_cost - 1e-9:
            take = b["liters"]
            money_left -= max_cost
        else:
            take = money_left / b["price"]
            money_left = 0.0
        total_liters += take
        breakdown.append((take, b["price"]))
    return round(total_liters, 6), breakdown

def reprice_fuel_items(items: list, fuel_name: str, fuel: dict | None):
    if not fuel:
        return
    used = 0.0
    for item in items:
        if item.get("fuel_name") != fuel_name:
            continue
        batches = get_available_fifo_batches(fuel, fuel.get("price", FALLBACK_PRICES.get(fuel_name, 60.0)), used)
        if batches:
            if item.get("by_amount"):
                total = item["total"]
                liters, breakdown = fifo_amount_to_liters(total, batches)
            else:
                liters = item["liters_sold"]
                total, breakdown = fifo_liters_to_amount(liters, batches)
            if liters > 0:
                item.update(liters_sold=round(liters, 3), total=total,
                            unit_price=round(total / liters, 2), fifo_breakdown=breakdown)
        used += item["liters_sold"]


def generate_qr_base64(url: str):
    try:
        import qrcode
        qr = qrcode.QRCode(version=1, box_size=8, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()
    except Exception as ex:
        print(f"[QR] Failed to generate QR: {ex}")
        return None

def create_fuel_card(title: str, price: float, percentage: float, on_click):
    base = title.split()[0]
    card_color = COLOR_REGULAR if "Regular" in base else COLOR_PREMIUM if "Premium" in base else COLOR_DIESEL

    return ft.Container(
        width=280, height=130, bgcolor=card_color, border_radius=18,
        border=ft.Border.all(1, "black"), padding=15, ink=True,
        on_click=lambda e: on_click(title, price, PUMP_MAP.get(title, 1)),
        content=ft.Column(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color="white"),
                        ft.Text(f"₱{price:.2f}", size=12, color="white"),
                    ]
                ),
                ft.Column(
                    spacing=4,
                    controls=[
                        ft.Text(f"{percentage:.0f}%", size=20, weight=ft.FontWeight.BOLD, color="white"),
                        ft.Stack(
                            controls=[
                                ft.Container(height=14, width=185, bgcolor="white", border_radius=10),
                                ft.Container(
                                    height=14, 
                                    width=max(0, min(185, 185 * (percentage / 100))), 
                                    bgcolor=BAR_GREEN, 
                                    border_radius=10
                                )
                            ]
                        )
                    ]
                )
            ]
        )
    )

def resolve_image_url(url):
    if url and url.startswith("/"):
        return f"{API_URL.rstrip('/')}{url}"
    return url

def oil_card_image(oil: dict, box_height: int):
    icon = ft.Icon(ft.Icons.WATER_DROP_OUTLINED, size=56, color="black")
    img_url = resolve_image_url(oil.get("image_url"))
    fallback = ft.Column(
        [icon, ft.Text(str(img_url), size=9, color="grey", max_lines=3,
                       text_align=ft.TextAlign.CENTER)],
        alignment=ft.MainAxisAlignment.CENTER,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=4,
    )
    content = ft.Image(
        src=img_url, height=box_height - 16, fit=ft.BoxFit.CONTAIN,
        error_content=fallback,
    ) if img_url else icon
    return ft.Container(
        height=box_height, bgcolor="#F4F4F5", border_radius=14, padding=8,
        alignment=ft.Alignment(0, 0), content=content,
    )

def create_oil_card(oil: dict, on_click):
    brand = oil.get("brand", "")
    name = oil.get("name", "")
    stock = oil.get("stock", 0)
    price = oil.get("price", 0.0)
    low = stock <= oil.get("low_stock_threshold", 5)
    card_bg = RED if low else WHITE
    text_main = WHITE if low else "#2B2D36"
    text_sub = "#FFD9DA" if low else "#5F6368"
    divider_color = "#E58A8D" if low else "#E5E7EB"

    def info_row(label, value):
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=8,
            controls=[
                ft.Text(label, size=13, weight=ft.FontWeight.W_500, color=text_sub),
                ft.Text(value, size=13, weight=ft.FontWeight.W_600, color=text_main,
                        expand=True, text_align=ft.TextAlign.RIGHT,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ],
        )

    return ft.Container(
        width=280,
        bgcolor=card_bg,
        border_radius=20,
        padding=14,
        border=ft.Border.all(1, RED if low else "#E5E7EB"),
        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.10, "black"), offset=ft.Offset(0, 4)),
        on_click=lambda e: on_click(oil),
        ink=True,
        content=ft.Column(
            spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                oil_card_image(oil, 150),
                ft.Text(f"Stock: {stock}", size=22, weight=ft.FontWeight.BOLD, color=text_main),
                ft.Text(f"₱{price:.2f}", size=17, weight=ft.FontWeight.W_600, color=text_main),
                ft.Divider(height=1, color=divider_color),
                info_row("Brand:", brand),
                info_row("Item:", name),
            ],
        ),
    )

def build_multi_page(page: ft.Page, auth: dict):
    page.title = "Sale"
    page.bgcolor = LIGHT_GRAY
    page.padding = 0

    if "cart" not in auth:
        auth["cart"] = {"fuel_items": [], "oil_items": []}
    cart = auth["cart"]

    def cart_subtotal():
        return round(sum(i["total"] for i in cart["fuel_items"]) + sum(i["total"] for i in cart["oil_items"]), 2)

    def cart_discount_amount():
        d = cart.get("discount")
        if not d:
            return 0.0
        sub = cart_subtotal()
        if d["type"] == "percent":
            amt = round(sub * float(d["value"]) / 100.0, 2)
        else:
            amt = round(float(d["value"]), 2)
        return amt if 0 < amt < sub - 0.009 else 0.0

    def cart_total():
        return round(cart_subtotal() - cart_discount_amount(), 2)

    def discount_api_args():
        d = cart.get("discount")
        if d and cart_discount_amount() > 0:
            return {"discount_type": d["type"], "discount_value": float(d["value"])}
        return {}

    def discount_tx_fields():
        amt = cart_discount_amount()
        d = cart.get("discount") or {}
        return {
            "subtotal": cart_subtotal(),
            "discount_amount": amt,
            "discount_type": d.get("type") if amt else None,
            "discount_value": float(d.get("value", 0)) if amt else 0.0,
            "discount_label": d.get("label", "") if amt else "",
        }

    cart_items_column = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
    total_text = ft.Text("₱0.00", size=24, weight=ft.FontWeight.BOLD, color=RED)
    subtotal_text = ft.Text("", size=13, color="grey")
    subtotal_row = ft.Row(visible=False, alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
        ft.Text("Subtotal:", size=13, color="grey"), subtotal_text,
    ])
    discount_label_text = ft.Text("Add discount", size=13, weight=ft.FontWeight.BOLD, color=RED)
    discount_amount_text = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color="#118C4F")
    remove_discount_btn = ft.IconButton(ft.Icons.CLOSE, icon_size=14, icon_color="grey", visible=False,
                                        tooltip="Remove discount", on_click=lambda e: clear_discount())
    discount_row = ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
        ft.Container(
            content=ft.Row(tight=True, spacing=6, controls=[ft.Icon(ft.Icons.LOCAL_OFFER_OUTLINED, size=16, color=RED), discount_label_text]),
            ink=True, border_radius=6, padding=ft.Padding.symmetric(horizontal=6, vertical=4),
            on_click=lambda e: open_discount_dialog(),
        ),
        ft.Row(tight=True, spacing=0, controls=[discount_amount_text, remove_discount_btn]),
    ])
    
    fuel_layout_column = ft.Column(spacing=15, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
    oil_layout_column = ft.Column(spacing=15, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
    
    left_content_area = ft.Container(
        expand=True, 
        padding=20,
        alignment=ft.Alignment(0, -1)
    )

    def show_snack(msg, color=RED):
        page.show_dialog(ft.SnackBar(content=ft.Text(msg), bgcolor=color))

    def go_back(e):
        auth["cart"] = {"fuel_items": [], "oil_items": []}
        from pages.select_pa import pa_selection
        page.controls.clear()
        page.add(pa_selection(page, auth))
        page.update()

    def refresh_cart_ui():
        cart_items_column.controls.clear()
        grand_total = 0.0

        for idx, item in enumerate(cart["fuel_items"]):
            grand_total += item["total"]
            def remove_fuel(e, i=idx):
                name = cart["fuel_items"].pop(i)["fuel_name"]
                fuel = next((f for f in auth.get("fuels_data", []) if f.get("name") == name), None)
                reprice_fuel_items(cart["fuel_items"], name, fuel)
                refresh_cart_ui()

            unit_p = item.get("unit_price") or (item["total"] / item["liters_sold"] if item["liters_sold"] else 0)
            cart_items_column.controls.append(
                ft.Container(
                    bgcolor="#F5F5F5", border_radius=8, padding=10,
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Column(spacing=2, controls=[
                                ft.Text(f"Fuel: {item['fuel_name']}", weight=ft.FontWeight.BOLD, size=13),
                                ft.Text(f"{item['liters_sold']:.3f}L x ₱{unit_p:.2f}", size=11, color="grey"),
                            ]),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color="red", icon_size=18, on_click=remove_fuel)
                        ]
                    )
                )
            )

        for idx, item in enumerate(cart["oil_items"]):
            grand_total += item["total"]
            def remove_oil(e, i=idx):
                cart["oil_items"].pop(i)
                refresh_cart_ui()

            cart_items_column.controls.append(
                ft.Container(
                    bgcolor="#F5F5F5", border_radius=8, padding=10,
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Column(spacing=2, controls=[
                                ft.Text(item['oil_name'], weight=ft.FontWeight.BOLD, size=13),
                                ft.Text(f"{item['quantity']} x ₱{item['price']:.2f}", size=11, color="grey"),
                            ]),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color="red", icon_size=18, on_click=remove_oil)
                        ]
                    )
                )
            )

        if cart.get("discount") and cart_discount_amount() == 0.0:
            cart.pop("discount", None)
            if cart["fuel_items"] or cart["oil_items"]:
                show_snack("Discount removed: it no longer fits the cart total", color=RED)

        disc = cart_discount_amount()
        subtotal_row.visible = disc > 0
        subtotal_text.value = f"₱{cart_subtotal():.2f}"
        remove_discount_btn.visible = disc > 0
        if disc > 0:
            discount_label_text.value = (cart.get("discount") or {}).get("label") or "Discount"
            discount_amount_text.value = f"-₱{disc:.2f}"
        else:
            discount_label_text.value = "Add discount"
            discount_amount_text.value = ""
        total_text.value = f"₱{cart_total():.2f}"
        page.update()

    refresh_cart_ui()

    def open_fuel_modal(fuel_pump_name: str, price: float, pump_id: int):
        fuel_clean_name = fuel_pump_name.split()[0]

        fuel = next((f for f in auth.get("fuels_data", []) if f.get("name") == fuel_clean_name), None)
        stock = fuel["actual_liters"] if fuel else None
        tank_capacity = fuel["tank_capacity"] if fuel else None
        in_cart = sum(i["liters_sold"] for i in cart["fuel_items"] if i.get("fuel_name") == fuel_clean_name)
        available = max(0.0, stock - in_cart) if stock is not None else None

        active_batches = get_available_fifo_batches(fuel, price, already_in_cart_liters=in_cart)
        active_price = active_batches[0]["price"] if active_batches else price

        liters_field = ft.TextField(label="Liters", keyboard_type=ft.KeyboardType.NUMBER, width=300, autofocus=True)
        amount_field = ft.TextField(label="Amount (PHP)", keyboard_type=ft.KeyboardType.NUMBER, width=300)
        fifo_hint = ft.Text("", color="#118C4F", size=11, weight=ft.FontWeight.BOLD)
        error_text = ft.Text("", color=RED, size=12)
        last_typed = {"field": None}

        info_controls = [
            ft.Text(
                f"Stock: {available:.2f}L available ({stock:.0f}L / {tank_capacity:.0f}L)"
                if fuel else f"Price: ₱{active_price:.2f}",
                size=12, color="grey"
            )
        ]

        def format_breakdown(breakdown: list[tuple[float, float]]) -> str:
            if len(breakdown) <= 1:
                return ""
            parts = [f"{l:.3f}L @ ₱{p:.2f}" for l, p in breakdown]
            return "FIFO Split: " + " + ".join(parts)

        def on_liters(e):
            last_typed["field"] = "liters"
            try:
                l = float(liters_field.value or 0)
                if l > 0:
                    total_php, breakdown = fifo_liters_to_amount(l, active_batches)
                    amount_field.value = f"{total_php:.2f}"
                    fifo_hint.value = format_breakdown(breakdown)
                else:
                    amount_field.value = ""
                    fifo_hint.value = ""
                error_text.value = f"Only {available:.2f}L left in tank" if available is not None and l > available + 1e-6 else ""
                page.update()
            except Exception:
                pass

        def on_amount(e):
            last_typed["field"] = "amount"
            try:
                a = float(amount_field.value or 0)
                if a > 0:
                    liters, breakdown = fifo_amount_to_liters(a, active_batches)
                    liters_field.value = f"{liters:.3f}"
                    fifo_hint.value = format_breakdown(breakdown)
                else:
                    liters = 0.0
                    liters_field.value = ""
                    fifo_hint.value = ""
                error_text.value = f"Only {available:.2f}L left in tank" if available is not None and liters > available + 1e-6 else ""
                page.update()
            except Exception:
                pass

        liters_field.on_change = on_liters
        amount_field.on_change = on_amount

        def add_fuel(e):
            try:
                l = float(liters_field.value or 0)
                a = float(amount_field.value or 0)
                if l <= 0 and a <= 0:
                    error_text.value = "Enter liters or amount"
                    page.update()
                    return

                by_amount = last_typed["field"] == "amount" and a > 0
                if by_amount:
                    a = round(a, 2)
                    l, breakdown = fifo_amount_to_liters(a, active_batches)
                else:
                    if l <= 0:
                        l, _ = fifo_amount_to_liters(a, active_batches)
                    l = round(l, 3)
                    a, breakdown = fifo_liters_to_amount(l, active_batches)

                if available is not None and l > available + 1e-6:
                    error_text.value = f"Insufficient stock ({available:.2f}L)"
                    page.update()
                    return

                effective_unit_price = round(a / l, 2) if l > 0 else active_price
                cart["fuel_items"].append({
                    "pump_id": pump_id,
                    "liters_sold": l,
                    "fuel_name": fuel_clean_name,
                    "unit_price": effective_unit_price,
                    "total": a,
                    "fifo_breakdown": breakdown,
                    "by_amount": by_amount,
                })
                refresh_cart_ui()
                page.pop_dialog()
            except Exception as ex:
                print(f"[Multi Fuel Add Error] {ex}")
                error_text.value = f"Invalid: {ex}"
                page.update()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Add {fuel_clean_name} (₱{active_price:.2f}/L)"),
            content=ft.Column(tight=True, spacing=12, controls=[
                *info_controls,
                liters_field,
                ft.Text("or", text_align=ft.TextAlign.CENTER),
                amount_field,
                fifo_hint,
                error_text,
            ]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("Add to Order", style=ft.ButtonStyle(bgcolor=RED, color="white"), on_click=add_fuel)
            ]
        )
        page.show_dialog(dlg)

    def open_oil_modal(oil: dict):
        qty_field = ft.TextField(label="Quantity", value="", keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)

        def add_oil(e):
            try:
                q = int(float(qty_field.value or 0))
                if q > 0:
                    cart["oil_items"].append({
                        "oil_id": oil["id"],
                        "quantity": q,
                        "oil_name": f"{oil['brand']} {oil['name']}".strip(),
                        "price": oil["price"],
                        "total": round(q * oil["price"], 2)
                    })
                    refresh_cart_ui()
                    page.pop_dialog()
            except Exception as ex:
                print(f"[Multi Oil Add Error] {ex}")

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Add {oil['brand']} {oil['name']}"),
            content=ft.Column([
                ft.Text(f"Price: ₱{oil['price']:.2f} | Stock: {oil['stock']}"),
                qty_field
            ], tight=True, spacing=10),
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("Add to Order", style=ft.ButtonStyle(bgcolor=RED, color="white"), on_click=add_oil)
            ]
        )
        page.show_dialog(dlg)

    def render_inventory_items():
        fuels_data = auth.get("fuels_data", [])
        fuel_lookup = {f["name"]: f for f in fuels_data}
        oils_data = auth.get("oils_data", [])

        row1_names = ["Regular 1", "Premium 1", "Diesel 1"]
        row2_names = ["Regular 2", "Premium 2", "Diesel 2"]

        row1_cards = []
        for p_name in row1_names:
            base = p_name.split()[0]
            f = fuel_lookup.get(base)
            price = f["price"] if f else FALLBACK_PRICES.get(base, 60.0)
            pct = f.get("display_percentage", 78) if f else (78 if "Regular" in p_name else 63 if "Premium" in p_name else 83)
            row1_cards.append(create_fuel_card(p_name, price, pct, open_fuel_modal))

        row2_cards = []
        for p_name in row2_names:
            base = p_name.split()[0]
            f = fuel_lookup.get(base)
            price = f["price"] if f else FALLBACK_PRICES.get(base, 60.0)
            pct = f.get("display_percentage", 78) if f else (78 if "Regular" in p_name else 63 if "Premium" in p_name else 83)
            row2_cards.append(create_fuel_card(p_name, price, pct, open_fuel_modal))

        fuel_layout_column.controls = [
            ft.Row(alignment=ft.MainAxisAlignment.CENTER, spacing=15, controls=row1_cards),
            ft.Row(alignment=ft.MainAxisAlignment.CENTER, spacing=15, controls=row2_cards)
        ]

        available_oils = [
            oil for oil in oils_data 
            if oil.get("stock", 0) > 0
        ]

        oil_cards = [create_oil_card(oil, open_oil_modal) for oil in available_oils]
        oil_rows = [
            ft.Row(alignment=ft.MainAxisAlignment.CENTER, spacing=15, controls=oil_cards[i:i+3])
            for i in range(0, len(oil_cards), 3)
        ]
        oil_layout_column.controls = oil_rows

        left_content_area.alignment = ft.Alignment(0, -1)
        left_content_area.content = ft.Column(
            scroll=ft.ScrollMode.AUTO, 
            expand=True, 
            spacing=20,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text("Pumps / Fuel Types", size=20, weight=ft.FontWeight.BOLD),
                fuel_layout_column,
                ft.Divider(height=2, color="#CCCCCC"),
                ft.Text("Engine Oils & Lubricants", size=20, weight=ft.FontWeight.BOLD),
                oil_layout_column,
            ]
        )

    if "fuels_data" in auth or "oils_data" in auth:
        render_inventory_items()
    else:
        left_content_area.content = ft.ProgressRing(width=40, color=RED)

    def load_multi_data():
        def bg():
            time.sleep(0.1)
            try:
                auth["fuels_data"] = get_fuels(auth)
            except Exception as ex:
                print(f"[Multi Load Fuels Error] {ex}")

            try:
                auth["oils_data"] = get_oils(auth)
            except Exception as ex:
                print(f"[Multi Load Oils Error] {ex}")

            render_inventory_items()
            try:
                if left_content_area.page is not None:
                    left_content_area.update()
            except Exception:
                pass

        page.run_thread(bg)

    load_multi_data()

    def clear_discount(e=None):
        cart.pop("discount", None)
        refresh_cart_ui()

    def open_discount_dialog(e=None):
        if not cart["fuel_items"] and not cart["oil_items"]:
            show_snack("Cart is empty", color=RED)
            return

        subtotal = cart_subtotal()
        current = cart.get("discount") or {}
        state = {"type": current.get("type", "percent")}

        value_field = ft.TextField(
            label="Discount %" if state["type"] == "percent" else "Discount amount",
            prefix=None if state["type"] == "percent" else "₱ ",
            keyboard_type=ft.KeyboardType.NUMBER, autofocus=True,
            value=(f"{float(current['value']):g}" if current else ""),
        )
        error_text = ft.Text("", color="red", size=12)
        preview_text = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color="#118C4F")
        mode_row = ft.Row(spacing=8)

        def parse_value():
            raw = (value_field.value or "").replace("₱", "").replace(",", "").replace("%", "").strip()
            try:
                return float(raw) if raw not in ("", ".") else 0.0
            except ValueError:
                return None

        def calc(v):
            return round(subtotal * v / 100.0, 2) if state["type"] == "percent" else round(v, 2)

        def validate():
            v = parse_value()
            if v is None or v <= 0:
                return None, "Enter a discount"
            if state["type"] == "percent" and v >= 100:
                return None, "Percent must be less than 100"
            amt = calc(v)
            if amt >= subtotal - 0.009:
                return None, f"Discount must be less than the total (₱{subtotal:.2f})"
            return amt, ""

        def update_preview(e=None):
            amt, err = validate()
            if amt:
                preview_text.value = f"Discount -₱{amt:.2f}   →   Total ₱{subtotal - amt:.2f}"
                error_text.value = ""
            else:
                preview_text.value = ""
                error_text.value = err if (value_field.value or "").strip() else ""
            page.update()

        def chip(text, active, on_click):
            return ft.Container(
                content=ft.Text(text, size=12, weight=ft.FontWeight.BOLD, color="white" if active else RED),
                bgcolor=RED if active else "white", border=ft.Border.all(1.5, RED), border_radius=16,
                padding=ft.Padding.symmetric(horizontal=12, vertical=6), ink=True, on_click=on_click,
            )

        def redraw():
            mode_row.controls = [
                chip("Percent (%)", state["type"] == "percent", lambda e: set_mode("percent")),
                chip("Amount (₱)", state["type"] == "fixed", lambda e: set_mode("fixed")),
            ]
            value_field.label = "Discount %" if state["type"] == "percent" else "Discount amount"
            value_field.prefix = None if state["type"] == "percent" else "₱ "
            update_preview()

        def set_mode(mode):
            state["type"] = mode
            redraw()

        value_field.on_change = update_preview

        def apply(e):
            amt, err = validate()
            if not amt:
                error_text.value = err
                page.update()
                return
            v = parse_value()
            if state["type"] == "percent":
                label = f"Discount {v:g}%"
            else:
                label = "Discount"
            cart["discount"] = {"type": state["type"], "value": v, "label": label}
            page.pop_dialog()
            refresh_cart_ui()

        def remove(e):
            page.pop_dialog()
            clear_discount()

        actions = [ft.TextButton("Cancel", on_click=lambda e: page.pop_dialog())]
        if current:
            actions.insert(0, ft.TextButton("Remove discount", on_click=remove))
        actions.append(ft.FilledButton("Apply", style=ft.ButtonStyle(bgcolor=RED, color="white"), on_click=apply))

        page.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text("Discount", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=12, width=320, controls=[
                ft.Text(f"Subtotal ₱{subtotal:.2f}", size=12, color="grey"),
                mode_row,
                value_field,
                preview_text,
                error_text,
            ]),
            actions=actions,
        ))
        redraw()

    def build_cash_tx():
        num_fuel = len(cart["fuel_items"])
        num_oil = len(cart["oil_items"])

        if num_fuel == 1 and num_oil == 0:
            f_item = cart["fuel_items"][0]
            unit_p = f_item.get("unit_price") or (f_item["total"] / f_item["liters_sold"] if f_item["liters_sold"] else 0)
            tx = {
                "label": f_item["fuel_name"],
                "details": f"{f_item['liters_sold']:.3f}L x ₱{unit_p:.2f}",
                "total": f_item["total"],
                "liters": f_item["liters_sold"],
                "pump_id": f_item["pump_id"],
                "fuel_name": f_item["fuel_name"],
                "type": "fuel",
                "payment_method": "cash"
            }

        elif num_fuel == 0 and num_oil == 1:
            o_item = cart["oil_items"][0]
            tx = {
                "label": o_item["oil_name"],
                "details": f"{o_item['quantity']} x ₱{o_item['price']:.2f}",
                "total": o_item["total"],
                "quantity": o_item["quantity"],
                "oil_id": o_item["oil_id"],
                "type": "oil",
                "payment_method": "cash"
            }

        else:
            tx = {
                "label": f"({num_fuel + num_oil} items)",
                "details": "Multi-item Checkout",
                "total": cart_total(),
                "type": "multi",
                "payment_method": "cash"
            }
        tx["total"] = cart_total()
        tx.update(discount_tx_fields())
        return tx

    def go_to_pos(tx):
        from pages.pos import build_pos_page
        page.controls.clear()
        page.add(build_pos_page(page, auth, tx))
        page.update()

    def proceed_checkout(e):
        if not cart["fuel_items"] and not cart["oil_items"]:
            show_snack("Cart is empty", color=RED)
            return

        auth["cart"] = cart
        go_to_pos(build_cash_tx())

    def static_gcash_dialog(gcash_amount: float, cash_amount: float):
        def received(e=None):
            page.pop_dialog()
            tx = build_cash_tx()
            tx.update({
                "total": cash_amount,
                "grand_total": cart_total(),
                "payment_method": "split",
                "gcash_amount": gcash_amount,
                "cash_amount": cash_amount,
                "gcash_paid": True,
                "gcash_manual": True,
            })
            auth["cart"] = cart
            go_to_pos(tx)

        qr_placeholder = ft.Container(
            width=240, height=240, bgcolor="#F4F4F5", border_radius=12, alignment=ft.Alignment(0, 0),
            content=ft.Text("GCash QR not set yet", color="grey", size=12),
        )
        page.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text(f"GCash - ₱{gcash_amount:.2f}", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=12, width=280, horizontal_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Image(src=GCASH_STATIC_QR, width=240, height=240, fit=ft.BoxFit.CONTAIN, error_content=qr_placeholder),
                ft.Text(f"Check the GCash app before confirming. Then collect ₱{cash_amount:.2f} cash.",
                        size=12, color="#007CFF", weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
            ]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("GCash Received", style=ft.ButtonStyle(bgcolor="#007CFF", color="white"), on_click=received),
            ],
        ))

    def open_split_dialog(e=None):
        if not cart["fuel_items"] and not cart["oil_items"]:
            show_snack("Cart is empty", color=RED)
            return

        grand_total = round(cart_total(), 2)
        gcash_field = ft.TextField(label="GCash amount", prefix="₱ ", keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)
        cash_field = ft.TextField(label="Cash amount", prefix="₱ ", keyboard_type=ft.KeyboardType.NUMBER)
        error_text = ft.Text("", color="red", size=12)

        def to_num(v):
            try:
                return float(v or 0)
            except ValueError:
                return None

        def on_gcash(e):
            g = to_num(gcash_field.value)
            if g is None:
                return
            cash_field.value = f"{max(grand_total - g, 0):.2f}" if g > 0 else ""
            error_text.value = ""
            page.update()

        def on_cash(e):
            c = to_num(cash_field.value)
            if c is None:
                return
            gcash_field.value = f"{max(grand_total - c, 0):.2f}" if c > 0 else ""
            error_text.value = ""
            page.update()

        gcash_field.on_change = on_gcash
        cash_field.on_change = on_cash

        def start_split(e):
            g = to_num(gcash_field.value)
            c = to_num(cash_field.value)
            if not g or not c or g <= 0 or c <= 0:
                error_text.value = "Enter an amount for both GCash and Cash"
                page.update()
                return
            g, c = round(g, 2), round(c, 2)
            if abs((g + c) - grand_total) > 0.009:
                error_text.value = f"GCash + Cash must equal ₱{grand_total:.2f}"
                page.update()
                return
            page.pop_dialog()
            static_gcash_dialog(g, c)

        page.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text("Split Payment", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, width=300, controls=[
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                    ft.Text("Total", weight=ft.FontWeight.BOLD),
                    ft.Text(f"₱{grand_total:.2f}", size=18, weight=ft.FontWeight.BOLD, color=RED),
                ]),
                gcash_field,
                cash_field,
                error_text,
            ]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("Collect GCash", style=ft.ButtonStyle(bgcolor="#007CFF", color="white"), on_click=start_split),
            ],
        ))

    def gcash_qr_dialog(gcash_data: dict, grand_total: float, prod_type: str = "multi"):
        total_amt = float(gcash_data.get("total_amount", grand_total))
        sale_id_captured = (
            gcash_data.get("transaction_ref") or 
            gcash_data.get("sale_id") or 
            gcash_data.get("oil_sale_id")
        )
        checkout_id_captured = gcash_data.get("checkout_id")
        checkout_url = gcash_data.get("checkout_url", "")

        qr_data_uri = generate_qr_base64(checkout_url)
        status_text = ft.Text("Waiting for GCash payment...", color="#007CFF", size=12, weight=ft.FontWeight.BOLD)
        polling = {"active": True}

        if qr_data_uri:
            qr_image = ft.Image(src=qr_data_uri, width=220, height=220, fit=ft.BoxFit.CONTAIN)
        else:
            qr_image = ft.Text("QR failed, use link below", size=10)

        def close_all(e=None):
            polling["active"] = False
            page.pop_dialog()

        def auto_poll():
            while polling["active"]:
                time.sleep(3)
                if not polling["active"]:
                    break
                try:
                    status = check_gcash_status(auth, checkout_id_captured)
                    if status.get("is_paid"):
                        def on_paid():
                            status_text.value = "Paid! Redirecting..."
                            page.update()
                            polling["active"] = False
                            page.pop_dialog()

                            result = manual_confirm_gcash(auth, sale_id_captured, product_type=prod_type)

                            from pages.change import build_change_page
                            if prod_type == "fuel":
                                f_item = cart["fuel_items"][0]
                                unit_p = f_item.get("unit_price") or (f_item["total"] / f_item["liters_sold"] if f_item["liters_sold"] else 0)
                                tx = {
                                    "label": f_item["fuel_name"],
                                    "details": f"{f_item['liters_sold']:.3f}L x ₱{unit_p:.2f}",
                                    "total": total_amt,
                                    "liters": f_item["liters_sold"],
                                    "pump_id": f_item["pump_id"],
                                    "fuel_name": f_item["fuel_name"],
                                    "type": "fuel",
                                    "payment_method": "gcash",
                                    "sale_id": status.get("sale_id") or sale_id_captured,
                                    "is_paid": True
                                }
                            elif prod_type == "oil":
                                o_item = cart["oil_items"][0]
                                tx = {
                                    "label": o_item["oil_name"],
                                    "details": f"{o_item['quantity']} x ₱{o_item['price']:.2f}",
                                    "total": total_amt,
                                    "quantity": o_item["quantity"],
                                    "oil_id": o_item["oil_id"],
                                    "type": "oil",
                                    "payment_method": "gcash",
                                    "sale_id": status.get("sale_id") or sale_id_captured,
                                    "is_paid": True
                                }
                            else:
                                tx = {
                                    "label": f"({len(cart['fuel_items']) + len(cart['oil_items'])} items)",
                                    "details": f"GCash PAID - ₱{total_amt:.2f}",
                                    "total": total_amt,
                                    "type": "multi",
                                    "payment_method": "gcash",
                                    "sale_id": status.get("sale_id") or sale_id_captured,
                                    "is_paid": True
                                }

                            tx.update(discount_tx_fields())
                            auth["cart"] = {"fuel_items": [], "oil_items": []}
                            page.controls.clear()
                            page.add(build_change_page(page, auth, tx, paid=total_amt, change=0, sale=result, tx_type=prod_type))
                            page.update()
                        page.run_thread(on_paid)
                        break
                except Exception as ex:
                    print(f"[GCash Multi Poll] {ex}")

        qr_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"GCash - ₱{total_amt:.2f}", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=12, width=280, horizontal_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                ft.Container(alignment=ft.Alignment.CENTER, content=qr_image),
                status_text
            ]),
            actions=[
                ft.TextButton("Cancel", on_click=close_all),
            ],
        )
        page.show_dialog(qr_dialog)
        threading.Thread(target=auto_poll, daemon=True).start()

    def confirm_gcash_multi(e=None):
        num_fuel = len(cart["fuel_items"])
        num_oil = len(cart["oil_items"])

        if num_fuel == 0 and num_oil == 0:
            show_snack("Cart is empty", color=RED)
            return

        grand_total = cart_total()
        if grand_total < GCASH_MIN:
            show_snack(f"GCash minimum total is ₱{GCASH_MIN:.2f} (Current: ₱{grand_total:.2f})", color=RED)
            return

        attendant_name = auth.get("selected_attendant") or auth.get("user", {}).get("name") or "Attendant 1"
        disc_args = discount_api_args()

        loading_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Creating GCash Checkout..."),
            content=ft.Column(tight=True, controls=[ft.ProgressRing(), ft.Text("Contacting PayMongo...")])
        )
        page.show_dialog(loading_dialog)

        def do_create():
            try:
                if num_fuel == 1 and num_oil == 0:
                    f_item = cart["fuel_items"][0]
                    gcash_data = create_gcash_dialog_checkout(
                        auth,
                        product_type="fuel",
                        attendant_name=attendant_name,
                        pump_id=f_item["pump_id"],
                        liters_sold=f_item["liters_sold"],
                        **disc_args,
                    )
                    prod_type = "fuel"
                elif num_fuel == 0 and num_oil == 1:
                    o_item = cart["oil_items"][0]
                    gcash_data = create_gcash_dialog_checkout(
                        auth,
                        product_type="oil",
                        attendant_name=attendant_name,
                        oil_product_id=o_item["oil_id"],
                        quantity=o_item["quantity"],
                        **disc_args,
                    )
                    prod_type = "oil"
                else:
                    f_items = [{"pump_id": f["pump_id"], "liters_sold": f["liters_sold"]} for f in cart["fuel_items"]]
                    o_items = [{"oil_product_id": o["oil_id"], "quantity": o["quantity"]} for o in cart["oil_items"]]

                    gcash_data = create_gcash_dialog_checkout(
                        auth,
                        product_type="multi",
                        attendant_name=attendant_name,
                        fuel_items=f_items,
                        oil_items=o_items,
                        **disc_args,
                    )
                    prod_type = "multi"

                def show_qr():
                    page.pop_dialog()
                    gcash_qr_dialog(gcash_data, grand_total, prod_type=prod_type)
                page.run_thread(show_qr)
            except Exception as ex:
                error_msg = str(ex)
                print(f"Multi GCash error: {error_msg}")
                def show_error():
                    page.pop_dialog()
                    show_snack(f"GCash failed: {error_msg}", color=RED)
                page.run_thread(show_error)

        threading.Thread(target=do_create, daemon=True).start()

    right_summary = ft.Container(
        width=340, bgcolor="white", padding=20, border_radius=15, margin=10,
        content=ft.Column(
            expand=True, spacing=15,
            controls=[
                ft.Text("Cart", size=20, weight=ft.FontWeight.BOLD),
                cart_items_column,
                ft.Divider(),
                subtotal_row,
                discount_row,
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                    ft.Text("Total:", size=16, weight=ft.FontWeight.BOLD),
                    total_text
                ]),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    spacing=10,
                    controls=[
                        ft.FilledButton(
                            "Cash Checkout",
                            style=ft.ButtonStyle(bgcolor=RED, color="white"),
                            expand=True, height=45,
                            on_click=proceed_checkout
                        ),
                        ft.Button(
                            style=ft.ButtonStyle(bgcolor="#007CFF", color="white"),
                            expand=True, height=45,
                            on_click=confirm_gcash_multi,
                            content=ft.Row(
                                alignment=ft.MainAxisAlignment.CENTER, tight=True,
                                controls=[
                                    ft.Image(src=get_asset_path("assets/gcash_logo.png"), width=20, height=20, fit=ft.BoxFit.CONTAIN, error_content=ft.Icon(ft.Icons.PAYMENT, size=16, color="white")),
                                    ft.Text("GCash", weight=ft.FontWeight.BOLD),
                                ],
                            ),
                        ),
                    ]
                ),
                ft.Row(controls=[
                    ft.Button(
                        style=ft.ButtonStyle(bgcolor="#6B6B6B", color="white"),
                        expand=True, height=45,
                        on_click=open_split_dialog,
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.CENTER, tight=True, spacing=8,
                            controls=[
                                ft.Icon(ft.Icons.CALL_SPLIT, size=16, color="white"),
                                ft.Text("Split Payment: GCash + Cash", weight=ft.FontWeight.BOLD),
                            ],
                        ),
                    ),
                ]),
            ]
        )
    )

    header = ft.Container(
        bgcolor=RED, height=100, padding=20,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(spacing=10, controls=[
                    ft.TextButton("← Back", style=ft.ButtonStyle(color="white"), on_click=go_back),
                    ft.Text("Sale", size=28, weight=ft.FontWeight.BOLD, color="white"),
                ]),
                ft.Row(spacing=15, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                    ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"),
                    ft.Container(width=70, height=70, bgcolor="white", border_radius=12,
                        content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN)),
                ]),
            ],
        ),
    )
    footer = ft.Container(
        height=80,
        bgcolor=RED,
        padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    body = ft.Row(expand=True, controls=[left_content_area, right_summary], spacing=0)

    return ft.Column(spacing=0, expand=True, controls=[header, body, footer])