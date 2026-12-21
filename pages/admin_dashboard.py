import flet as ft
import threading, asyncio
from pages.api_client import (get_low_stock) 
from pages.notifications import start_low_stock_notifier

DARK_RED    = "#8B0000"
MED_RED     = "#A00000"
LIGHT_CARD  = "#E8E8E8"
WHITE       = "#FFFFFF"
GREEN_ALERT = "#90EE90"
LIGHT_RED   = "#FFCDD2"
LIGHT_ORANGE = "#FFE0B2"
TEXT_DARK   = "#1A1A1A"
TEXT_WHITE  = "#FFFFFF"
BODY_BG     = "#C0C0C0"
DARK_GREEN  = "#2E7D32"

def animated_fuel_stat_card(page: ft.Page, auth: dict):
    fuel_name = ft.Text("Loading...", color=TEXT_WHITE, size=11, weight=ft.FontWeight.BOLD)
    stock_value = ft.Text("--L / --L", color=TEXT_WHITE, size=22, weight=ft.FontWeight.BOLD)
    progress_text = ft.Text("0%", color=TEXT_WHITE, size=10)
    progress_bar = ft.ProgressBar(value=0, color="#4CAF50", bgcolor="#6B0000", bar_height=8, border_radius=4)

    anim_content = ft.Column([
        ft.Row([
            ft.Row([
                ft.Container(ft.Icon(ft.Icons.LOCAL_GAS_STATION, color=TEXT_WHITE, size=20), bgcolor=MED_RED, border_radius=6, padding=6),
                ft.Container(content=fuel_name, bgcolor="#5A0000", border_radius=12, padding=ft.Padding.symmetric(horizontal=10, vertical=4)),
            ], spacing=8),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        ft.Text("Current Fuel Stock", color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD),
        stock_value,
        ft.Row([ft.Text("Tank Level", color=TEXT_WHITE, size=10), progress_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        progress_bar
    ], spacing=8)

    card = ft.Container(
        content=anim_content,
        bgcolor=DARK_RED, border_radius=10, padding=14, expand=True,
        animate_opacity=ft.Animation(duration=500, curve=ft.AnimationCurve.EASE_IN_OUT),
        animate_scale=ft.Animation(duration=500, curve=ft.AnimationCurve.EASE_IN_OUT),
        ink=True
    )

    fuels_data = []

    def load_from_backend():
        nonlocal fuels_data
        try:
            from pages.api_client import get_fuels
            fuels_data = get_fuels(auth)
            if not fuels_data:
                return
            f = fuels_data[0]
            fuel_name.value = f["name"]
            stock_value.value = f"{f['actual_liters']:,.0f}L / {f['tank_capacity']:,.0f}L"
            pct = f["actual_liters"] / f["tank_capacity"] if f["tank_capacity"] else 0
            progress_bar.value = pct
            progress_text.value = f"{int(pct*100)}%"
            page.update()
        except Exception as e:
            fuel_name.value = "Error"
            stock_value.value = str(e)[:30]
            page.update()

    page.run_thread(load_from_backend)

    idx = 0
    async def auto_cycle():
        nonlocal idx
        while True:
            await asyncio.sleep(4.5) 
            if len(fuels_data) <= 1:
                continue

            card.opacity = 0.0
            card.scale = ft.Scale(0.93)
            page.update()
            await asyncio.sleep(0.8)

            idx = (idx + 1) % len(fuels_data)
            f = fuels_data[idx]
            fuel_name.value = f["name"]
            stock_value.value = f"{f['actual_liters']:,.0f}L / {f['tank_capacity']:,.0f}L"
            pct = f["actual_liters"] / f["tank_capacity"] if f["tank_capacity"] else 0
            progress_bar.value = pct
            progress_text.value = f"{int(pct*100)}%"

            card.opacity = 1.0
            card.scale = ft.Scale(1.0)
            page.update()

    def on_click(e):
        page.run_task(cycle_once)

    async def cycle_once():
        nonlocal idx
        if not fuels_data: return
        card.opacity = 0
        page.update()
        await asyncio.sleep(0.35)
        idx = (idx + 1) % len(fuels_data)
        f = fuels_data[idx]
        fuel_name.value = f["name"]
        stock_value.value = f"{f['actual_liters']:,.0f}L / {f['tank_capacity']:,.0f}L"
        progress_bar.value = f["actual_liters"] / f["tank_capacity"] if f["tank_capacity"] else 0
        progress_text.value = f"{int(progress_bar.value*100)}%"
        card.opacity = 1
        page.update()

    card.on_click = on_click
    page.run_task(auto_cycle)
    return card

def action_button(label: str, on_click=None) -> ft.Container:
    return ft.Container(
        width=float("inf"), alignment=ft.Alignment.CENTER,
        content=ft.Text(label, color=TEXT_DARK, size=13, weight=ft.FontWeight.W_500),
        border=ft.Border.all(1.5, DARK_RED), border_radius=6,
        padding=ft.Padding.symmetric(vertical=12, horizontal=16),
        bgcolor=WHITE, ink=True, on_click=on_click,
        on_hover=lambda e: (setattr(e.control, "bgcolor", "#F5E6E6" if e.data == "true" else WHITE), e.control.update()),
    )

def animated_daily_sales_card(page: ft.Page, auth: dict):
    sales_category = ft.Text("TOTAL SALES", color=TEXT_WHITE, size=11, weight=ft.FontWeight.BOLD)
    sales_value = ft.Text("₱ 0.00", color=TEXT_WHITE, size=22, weight=ft.FontWeight.BOLD)
    sub_label = ft.Text("Transactions", color=TEXT_WHITE, size=10)
    sub_value = ft.Text("0 txns", color=TEXT_WHITE, size=10, weight=ft.FontWeight.BOLD)

    anim_content = ft.Column([
        ft.Row([
            ft.Row([
                ft.Container(ft.Icon(ft.Icons.TRENDING_UP, color=TEXT_WHITE, size=20), bgcolor=MED_RED, border_radius=6, padding=6),
                ft.Container(content=sales_category, bgcolor="#5A0000", border_radius=12, padding=ft.Padding.symmetric(horizontal=10, vertical=4)),
            ], spacing=8),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        ft.Text("Daily Revenue", color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD),
        sales_value,
        ft.Row([sub_label, sub_value], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
    ], spacing=10)

    card = ft.Container(
        content=anim_content,
        bgcolor=DARK_RED, border_radius=10, padding=14, expand=True,
        animate_opacity=ft.Animation(duration=500, curve=ft.AnimationCurve.EASE_IN_OUT),
        animate_scale=ft.Animation(duration=500, curve=ft.AnimationCurve.EASE_IN_OUT),
        ink=True
    )

    modes_data = []

    def update_card_view(data):
        sales_category.value = data["category"]
        sales_value.value = f"₱ {data['revenue']:,.2f}"
        sub_label.value = data["sub_label"]
        sub_value.value = data["sub_val"]

    def load_from_backend():
        nonlocal modes_data
        try:
            from pages.api_client import get_revenue_summary
            res = get_revenue_summary(auth, days=1)
            f = res.get("fuel", {})
            o = res.get("oil", {})
            c = res.get("combined", {})

            modes_data = [
                {
                    "category": "TOTAL SALES",
                    "revenue": c.get("revenue", 0.0),
                    "sub_label": "Transactions",
                    "sub_val": f"{c.get('transactions', 0)} txns"
                },
                {
                    "category": "FUEL SALES",
                    "revenue": f.get("revenue", 0.0),
                    "sub_label": "Volume Sold",
                    "sub_val": f"{f.get('liters', 0.0):,.2f} L ({f.get('transactions', 0)} txns)"
                },
                {
                    "category": "OIL SALES",
                    "revenue": o.get("revenue", 0.0),
                    "sub_label": "Units Sold",
                    "sub_val": f"{o.get('quantity', 0)} pcs ({o.get('transactions', 0)} txns)"
                }
            ]

            if modes_data:
                update_card_view(modes_data[0])
            page.update()
        except Exception as e:
            sales_category.value = "ERROR"
            sales_value.value = "₱ --"
            sub_label.value = "Status"
            sub_value.value = str(e)[:25]
            page.update()

    page.run_thread(load_from_backend)

    idx = 0

    async def auto_cycle():
        nonlocal idx
        while True:
            await asyncio.sleep(4.5)
            if len(modes_data) <= 1:
                continue

            card.opacity = 0.0
            card.scale = ft.Scale(0.93)
            page.update()
            await asyncio.sleep(0.8)

            idx = (idx + 1) % len(modes_data)
            update_card_view(modes_data[idx])

            card.opacity = 1.0
            card.scale = ft.Scale(1.0)
            page.update()

    async def cycle_once():
        nonlocal idx
        if not modes_data: 
            return
        card.opacity = 0.0
        page.update()
        await asyncio.sleep(0.35)

        idx = (idx + 1) % len(modes_data)
        update_card_view(modes_data[idx])

        card.opacity = 1.0
        page.update()

    def on_click(e):
        page.run_task(cycle_once)

    card.on_click = on_click
    page.run_task(auto_cycle)
    return card

def dashboard_page(page: ft.Page, auth: dict):
    page.title = "Admin Dashboard"
    page.bgcolor = DARK_RED
    page.padding = 0
    page.theme = ft.Theme(color_scheme_seed=DARK_RED)

    start_low_stock_notifier(auth)

    def show_snack(msg, color=DARK_RED):
        page.snack_bar = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=color)
        page.snack_bar.open = True
        page.update()

    def go_inventory(e):
        from pages.inventory import inventory_page
        page.controls.clear()
        page.add(inventory_page(page, auth))
        page.update()

    def go_logout(e):
        try:
            from admin import build_login_view
            auth.clear()
            page.controls.clear()
            page.add(build_login_view(page, auth))
            page.update()
        except Exception:
            auth.clear()
            page.controls.clear()
            page.add(ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=ft.Text("Logged out", size=18, color=WHITE)))
            page.update()

    def go_analytics(e):
        from pages.analytics import analytics_page
        page.controls.clear()
        page.add(analytics_page(page, auth))

    def go_history(e):
        from pages.history import history_page
        page.controls.clear()
        page.add(history_page(page, auth))


    def open_expenses(e):
        from pages.expenses import expenses_page
        page.controls.clear()
        page.add(expenses_page(page, auth))

    def open_employees(e):
        from pages.employees import employees_page
        page.controls.clear()
        page.add(employees_page(page, auth))

    def open_attendance(e):
        from pages.a_attendance import build_admin_attendance_page
        page.controls.clear()
        page.add(build_admin_attendance_page(page, auth))

    header = ft.Container(
        content=ft.Row([
            ft.Text("DASHBOARD", color=TEXT_WHITE, size=22, weight=ft.FontWeight.BOLD),
            ft.Row([
                ft.Text("U-Fuel", color=TEXT_WHITE, size=18, weight=ft.FontWeight.BOLD),
                ft.Container(width=42, height=42, bgcolor=TEXT_WHITE, border_radius=20, clip_behavior=ft.ClipBehavior.HARD_EDGE, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN, border_radius=20)),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=18, horizontal=24),
    )

    stats_row = ft.Row([
        animated_fuel_stat_card(page, auth),
        animated_daily_sales_card(page, auth),
    ], spacing=16)

    quick_actions_list = ft.Column([
        action_button("View Analytics", on_click=go_analytics),
        action_button("View Inventory", on_click=go_inventory),
        action_button("Transaction History", on_click=go_history),
        action_button("Expenses", on_click=open_expenses),
        action_button("Manage Employees", on_click=open_employees),
        action_button("View Attendance", on_click=open_attendance),
    ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

    quick_actions_col = ft.Column([
        ft.Text("Quick Actions", color=TEXT_DARK, size=14, weight=ft.FontWeight.BOLD),
        ft.Container(height=4),
        quick_actions_list
    ], spacing=0, expand=True)

    quick_actions = ft.Container(
        content=quick_actions_col, 
        bgcolor=LIGHT_CARD, 
        border_radius=10, 
        padding=18, 
        expand=True,
    )

    low_stock_title = ft.Text("Low Stock Alert", color=TEXT_DARK, size=14, weight=ft.FontWeight.BOLD)
    low_stock_header = ft.Row([low_stock_title], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
    low_stock_list = ft.Column([
        ft.Container(
            content=ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, color=DARK_GREEN, size=16), ft.Text("Checking stock...", color=TEXT_DARK, size=12, italic=True)], spacing=8),
            bgcolor=LIGHT_CARD, border_radius=6, padding=ft.Padding.symmetric(vertical=10, horizontal=14),
        ),
    ], spacing=5, scroll=ft.ScrollMode.AUTO, expand=True)
    low_stock_footer = ft.Container(
        visible=False, padding=ft.Padding.only(top=8),
        content=ft.Container(content=ft.Text("View Inventory →", size=11, color=DARK_RED, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER), border=ft.Border.all(1, DARK_RED), border_radius=6, padding=8, ink=True, on_click=go_inventory),
    )
    low_stock_col = ft.Column([low_stock_header, ft.Container(height=8), low_stock_list, low_stock_footer], spacing=0, expand=True)

    def render_low_stock(data: dict):
        items = data.get("items", [])
        total = data.get("total_count", 0)
        if total == 0:
            low_stock_header.controls = [low_stock_title]
            low_stock_list.controls = [
                ft.Container(
                    content=ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, color=DARK_GREEN, size=16), ft.Text("There is no low stock at the moment.", color=DARK_GREEN, size=12, italic=True)], spacing=8),
                    bgcolor=GREEN_ALERT, border_radius=6, padding=ft.Padding.symmetric(vertical=10, horizontal=14),
                ),
            ]
            low_stock_footer.visible = False
        else:
            alert_widgets = []
            for it in items:
                name = it.get("product_name","")
                ptype = it.get("product_type","")
                stock = it.get("current_stock",0)
                thresh = it.get("threshold",0)
                urgency = it.get("urgency","warning")
                unit = it.get("unit","")
                if urgency == "critical":
                    bg, ic, ic_color = LIGHT_RED, ft.Icons.ERROR, "#C62828"
                else:
                    bg, ic, ic_color = LIGHT_ORANGE, ft.Icons.WARNING, "#EF6C00"
                alert_widgets.append(
                    ft.Container(
                        bgcolor=bg, border_radius=6, padding=ft.Padding.symmetric(vertical=10, horizontal=14),
                        content=ft.Row([
                            ft.Icon(ic, color=ic_color, size=16),
                            ft.Column([
                                ft.Text(f"{name} ({ptype})", size=11, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                                ft.Text(f"{stock:.0f}{unit} left • Threshold {thresh:.0f}{unit} • {urgency.upper()}", size=10, color=TEXT_DARK)
                            ], spacing=2, expand=True)
                        ], spacing=8)
                    )
                )
            low_stock_header.controls = [low_stock_title, ft.Container(content=ft.Text(f"{total}", size=11, color=WHITE, weight=ft.FontWeight.BOLD), bgcolor=DARK_RED, border_radius=10, padding=ft.Padding.symmetric(horizontal=8, vertical=2))]
            low_stock_list.controls = alert_widgets
            low_stock_footer.visible = True

        try: page.update()
        except: pass

    def load_low_stock():
        def bg():
            data = get_low_stock(auth, include_warning=True)
            render_low_stock(data)
        threading.Thread(target=bg, daemon=True).start()

    low_stock = ft.Container(content=low_stock_col, bgcolor=LIGHT_CARD, border_radius=10, padding=18, expand=True)

    middle_row = ft.Row([quick_actions, low_stock], spacing=16, vertical_alignment=ft.CrossAxisAlignment.STRETCH, expand=True)

    body = ft.Container(
        bgcolor=BODY_BG, 
        expand=True, 
        padding=ft.Padding.only(left=20, right=20, top=20, bottom=24),
        content=ft.Column(controls=[stats_row, middle_row], spacing=16, expand=True),
    )

    footer = ft.Container(
        content=ft.Row([
            ft.Container(content=ft.Row([ft.Icon(ft.Icons.LOGOUT, color=TEXT_WHITE, size=16), ft.Text("LOGOUT", color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=6), bgcolor="#6B6B6B", border_radius=6, padding=ft.Padding.symmetric(vertical=8, horizontal=14), ink=True, on_click=go_logout),
            ft.Text("GAStoKITA", color=TEXT_WHITE, size=12, weight=ft.FontWeight.W_500),
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, color=TEXT_WHITE, size=18), ft.Text(auth.get("name","ADMIN"), color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=4),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    load_low_stock()

    return ft.Column([header, body, footer], spacing=0, expand=True)