import flet as ft
import time, traceback
from datetime import datetime
from decimal import Decimal, ROUND_FLOOR
from pages.api_client import (
    API_URL, get_fuels, get_oils, restock_fuel, update_fuel_price,
    dipstick_convert, sync_dipstick, get_dipstick_logs, create_oil_product, restock_oil,
    update_oil, update_fuel_threshold, get_daily_liters_summary, upload_oil_image
)

DARK_RED = "#8B0000"
LIGHT_BG = "#F0F0F0"
WHITE = "#FFFFFF"
BLACK = "#000000"
GREEN = "#15803D"
ORANGE = "#D97706"

def open_dialog_compat(page: ft.Page, dialog: ft.AlertDialog):
    page.show_dialog(dialog)

def close_dialog_compat(page: ft.Page, dialog=None):
    page.pop_dialog()

def space_left(capacity, current) -> float:
    free = Decimal(str(round(float(capacity or 0), 6))) - Decimal(str(round(float(current or 0), 6)))
    if free <= 0:
        return 0.0
    return float(free.quantize(Decimal("0.01"), rounding=ROUND_FLOOR))

def format_12h(ts) -> str:
    if not ts:
        return "-"
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y %I:%M %p")
    except Exception:
        return str(ts)

def inventory_page(page: ft.Page, auth: dict):
    page.title = "Inventory"
    page.bgcolor = LIGHT_BG
    page.padding = 0

    page.services[:] = [s for s in page.services if not isinstance(s, ft.FilePicker)]
    file_picker = ft.FilePicker()
    page.services.append(file_picker)

    selected = {"tab": "fuel"}
    content_area = ft.Column([], spacing=16, scroll=ft.ScrollMode.ADAPTIVE, expand=True)
    loading_ring = ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=ft.Column(controls=[ft.ProgressRing(color=DARK_RED), ft.Text("Loading...", color=BLACK)], horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER))

    def show_snack(msg, color=DARK_RED):
        try:
            page.show_snack_bar(ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=color))
        except:
            page.snack_bar = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=color)
            page.snack_bar.open = True
            page.update()
        print(f"[SNACK] {msg}")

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
            page.add(ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=ft.Text("Logged out. Restart app.", size=18)))
            page.update()

    def status_badge(stock, threshold):
        if stock <= threshold * 0.5: bg, txt = "#DC2626", "Critical"
        elif stock <= threshold: bg, txt = ORANGE, "Low Stock"
        else: bg, txt = GREEN, "In Stock"
        return ft.Container(content=ft.Text(txt, size=11, color=WHITE, weight=ft.FontWeight.BOLD), bgcolor=bg, border_radius=20, padding=ft.Padding.symmetric(horizontal=12, vertical=4))

    def load_fuels():
        cached_fuels = auth.get("fuels_cache")
        if cached_fuels and selected["tab"] == "fuel":
            content_area.controls = [fuel_card(f) for f in cached_fuels]
            try: page.update()
            except: pass
        elif not cached_fuels and selected["tab"] == "fuel":
            content_area.controls = [loading_ring]
            try: page.update()
            except: pass

        def bg():
            time.sleep(0.1)
            try:
                fuels = get_fuels(auth)
                auth["fuels_cache"] = fuels  
                if selected["tab"] == "fuel":
                    content_area.controls = [fuel_card(f) for f in fuels]
                    page.update()
            except Exception as ex:
                print("load_fuels error:", traceback.format_exc())
                if not auth.get("fuels_cache") and selected["tab"] == "fuel":
                    content_area.controls = [ft.Text(f"Failed to load fuels: {ex}", color=DARK_RED)]
                    page.update()
        page.run_thread(bg)

    def load_oils():
        cached_oils = auth.get("oils_cache")
        if cached_oils and selected["tab"] == "oil":
            content_area.controls = [oil_table(cached_oils)]
            try: page.update()
            except: pass
        elif not cached_oils and selected["tab"] == "oil":
            content_area.controls = [loading_ring]
            try: page.update()
            except: pass

        def bg():
            time.sleep(0.1)
            try:
                oils = get_oils(auth)
                auth["oils_cache"] = oils  
                if selected["tab"] == "oil":
                    content_area.controls = [oil_table(oils)]
                    page.update()
            except Exception as ex:
                print("load_oils error:", traceback.format_exc())
                if not auth.get("oils_cache") and selected["tab"] == "oil":
                    content_area.controls = [ft.Text(f"Failed to load oils: {ex}", color=DARK_RED)]
                    page.update()
        page.run_thread(bg)

    def open_dipstick_history(e=None, initial_fuel_id: int | None = None):
        fuels = auth.get("fuels_cache") or []
        filter_options = [ft.dropdown.Option(key="all", text="All Fuels")] + [
            ft.dropdown.Option(key=str(f["id"]), text=f["name"]) for f in fuels
        ]
        fuel_filter = ft.Dropdown(
            label="Filter by Fuel",
            width=180,
            options=filter_options,
            value=str(initial_fuel_id) if initial_fuel_id is not None else "all",
        )
        rows_col = ft.Column(
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
            height=360,
            controls=[
                ft.Container(
                    padding=24,
                    alignment=ft.Alignment.CENTER,
                    content=ft.ProgressRing(color=DARK_RED),
                )
            ],
        )

        def render_logs(logs: list):
            if not logs:
                rows_col.controls = [
                    ft.Container(
                        padding=30,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text("No dipstick sync records found.", size=13, color="#6B7280"),
                    )
                ]
                return

            built = []
            for idx, item in enumerate(logs):
                diff = float(item.get("difference", 0) or 0)
                diff_color = GREEN if diff > 0 else "#DC2626" if diff < 0 else BLACK
                diff_txt = f"{diff:+,.2f} L"
                built.append(
                    ft.Container(
                        bgcolor="#FAFAFA" if idx % 2 == 0 else WHITE,
                        border=ft.Border.only(bottom=ft.BorderSide(1, "#F3F4F6")),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                        content=ft.Row(
                            spacing=8,
                            controls=[
                                ft.Container(width=145, content=ft.Text(format_12h(item.get("synced_at")), size=11, color=BLACK)),
                                ft.Container(width=85, content=ft.Text(str(item.get("fuel_name", "-")), size=12, weight=ft.FontWeight.BOLD, color=BLACK)),
                                ft.Container(width=65, content=ft.Text(f"{item.get('input_cm', 0)} cm", size=12, color=BLACK)),
                                ft.Container(width=95, content=ft.Text(f"{float(item.get('old_liters', 0)):,.2f} L", size=12, color="#4B5563")),
                                ft.Container(width=95, content=ft.Text(f"{float(item.get('new_liters', 0)):,.2f} L", size=12, weight=ft.FontWeight.W_600, color=BLACK)),
                                ft.Container(width=95, content=ft.Text(diff_txt, size=12, weight=ft.FontWeight.BOLD, color=diff_color)),
                                ft.Container(width=90, content=ft.Text(str(item.get("synced_by") or "system"), size=11, color="#6B7280")),
                            ],
                        ),
                    )
                )
            rows_col.controls = built

        def fetch_logs(_=None):
            rows_col.controls = [
                ft.Container(
                    padding=24,
                    alignment=ft.Alignment.CENTER,
                    content=ft.ProgressRing(color=DARK_RED),
                )
            ]
            try:
                rows_col.update()
            except Exception:
                pass

            fid = None if fuel_filter.value == "all" else int(fuel_filter.value)

            def bg():
                try:
                    logs = get_dipstick_logs(auth, fuel_id=fid, limit=100)
                    render_logs(logs)
                except Exception as ex:
                    rows_col.controls = [
                        ft.Container(
                            padding=20,
                            content=ft.Text(f"Failed to load records: {ex}", size=12, color=DARK_RED),
                        )
                    ]
                try:
                    rows_col.update()
                except Exception:
                    pass

            page.run_thread(bg)

        fuel_filter.on_change = fetch_logs

        def h_cell(label: str, w: int):
            return ft.Container(
                width=w,
                content=ft.Text(label, size=11, weight=ft.FontWeight.BOLD, color=BLACK),
            )

        table_header = ft.Container(
            bgcolor="#F9FAFB",
            border=ft.Border.only(bottom=ft.BorderSide(1, "#E5E7EB")),
            padding=ft.Padding.symmetric(horizontal=10, vertical=10),
            content=ft.Row(
                spacing=8,
                controls=[
                    h_cell("Date & Time", 145),
                    h_cell("Fuel", 85),
                    h_cell("Reading", 65),
                    h_cell("System Stock", 95),
                    h_cell("Actual Stock", 95),
                    h_cell("Variance", 95),
                    h_cell("Synced By", 90),
                ],
            ),
        )

        history_dialog = ft.AlertDialog(
            title=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text("Dipstick Sync Records", weight=ft.FontWeight.BOLD),
                    fuel_filter,
                ],
            ),
            content=ft.Container(
                width=730,
                border=ft.Border.all(1, "#E5E7EB"),
                border_radius=8,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                content=ft.Column(spacing=0, tight=True, controls=[table_header, rows_col]),
            ),
            actions=[
                ft.TextButton("Refresh", on_click=fetch_logs),
                ft.FilledButton("Close", bgcolor=DARK_RED, color=WHITE, on_click=lambda ev: close_dialog_compat(page)),
            ],
        )
        open_dialog_compat(page, history_dialog)
        fetch_logs()

    def fuel_card(fuel: dict):
        fid, name, capacity, current = fuel["id"], fuel["name"], fuel["tank_capacity"], fuel["actual_liters"]
        percent, dipstick, threshold, price = fuel["display_percentage"], fuel.get("display_cm", 0), fuel["threshold"], fuel["price"]
        progress = min(1.0, percent / 100.0)

        def open_threshold(e):
            tf = ft.TextField(
                label="Reorder threshold (L)", 
                width=200, 
                value=str(int(threshold)), 
                keyboard_type=ft.KeyboardType.NUMBER, 
                autofocus=True
            )
            err = ft.Text("", size=11, color=DARK_RED)
            
            def do_save(ev):
                try:
                    new_t = float(tf.value or 0)
                    if new_t <= 0:
                        err.value = "Threshold must be > 0"; err.update(); return
                    if new_t >= capacity:
                        err.value = f"Must be less than capacity ({capacity:,}L)"; err.update(); return
                    
                    close_dialog_compat(page)
                    def bg():
                        time.sleep(0.1)
                        try:
                            update_fuel_threshold(auth, fid, new_t)
                            show_snack(f"{name} threshold → {new_t:,.0f}L", GREEN)
                            auth.pop("fuels_cache", None)
                            load_fuels()
                        except Exception as ex:
                            show_snack(str(ex), DARK_RED)
                    page.run_thread(bg)
                except Exception as ex:
                    err.value=str(ex); err.update()

            dialog = ft.AlertDialog(
                title=ft.Text(f"Update {name} Threshold"),
                content=ft.Column(tight=True, controls=[
                    ft.Text(f"Current: {threshold:,.0f}L / {capacity:,}L", size=12),
                    tf, 
                    ft.Text("When stock hits this level, status becomes Low Stock", size=10, italic=True),
                    err
                ]),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)), 
                    ft.FilledButton("Save", bgcolor=DARK_RED, color="white", on_click=do_save)
                ]
            )
            open_dialog_compat(page, dialog)

        def open_restock(e):
            remaining = space_left(capacity, current)
            liters_field = ft.TextField(label="Liters to add", width=280, keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)
            cost_field = ft.TextField(label="Cost", width=280, value="0", keyboard_type=ft.KeyboardType.NUMBER)
            price_field = ft.TextField(label="New selling price ₱ / L", width=280, value=str(price), keyboard_type=ft.KeyboardType.NUMBER)
            err = ft.Text("", size=11, color=DARK_RED)

            def fill_full(ev):
                if remaining <= 0:
                    err.value = "Tank is already full"; err.update(); return
                liters_field.value = f"{remaining:.2f}".rstrip("0").rstrip(".")
                liters_field.update()
                err.value = ""; err.update()

            def do_restock(ev):
                try:
                    liters = float(liters_field.value or 0)
                    cost_val = float(cost_field.value or 0)
                    s_price = float(price_field.value or 0)
                    if liters <= 0:
                        err.value="Enter liters > 0"; err.update(); return
                    if liters > remaining + 1e-9:
                        err.value = f"Only {remaining:,.2f}L of space left in the tank"; err.update(); return
                    if cost_val < 0:
                        err.value="Cost can't be negative"; err.update(); return
                    if s_price <= 0:
                        err.value="Selling price must be > 0"; err.update(); return
                    close_dialog_compat(page)
                    def bg():
                        time.sleep(0.1)
                        try:
                            restock_fuel(auth, fid, liters_added=liters, cost=cost_val, selling_price=s_price)
                            show_snack(f"{name} restocked +{liters}L @ ₱{s_price:.2f}", GREEN)
                            auth.pop("fuels_cache", None)
                            load_fuels()
                        except Exception as ex: show_snack(str(ex), DARK_RED)
                    page.run_thread(bg)
                except Exception as ex:
                    err.value=str(ex); err.update()

            dialog = ft.AlertDialog(
                title=ft.Text(f"Restock {name}"),
                content=ft.Column(tight=True, spacing=10, controls=[
                    ft.Text(f"Current: {current:,.2f}L / {capacity:,}L", size=12),
                    ft.Text(f"Space left: {remaining:,.2f}L", size=12, weight=ft.FontWeight.BOLD, color=DARK_RED),
                    liters_field,
                    ft.OutlinedButton(content=f"FILL TO FULL - {remaining:,.2f}L", icon=ft.Icons.WATER_DROP, on_click=fill_full) if remaining > 0 else ft.Container(),
                    cost_field,
                    price_field,
                    err
                ]),
                actions=[
                        ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)),
                        ft.FilledButton("Restock", bgcolor=DARK_RED, color="white", on_click=do_restock)
                ]
            )
            open_dialog_compat(page, dialog)

        def open_price(e):
            pf = ft.TextField(label="New price", width=200, value=str(price), keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)
            err = ft.Text("", size=11, color=DARK_RED)
            def do_save(ev):
                try:
                    np = float(pf.value)
                    close_dialog_compat(page)
                    def bg():
                        time.sleep(0.1)
                        try:
                            update_fuel_price(auth, fid, np)
                            show_snack(f"{name} → ₱{np:.2f}", GREEN)
                            auth.pop("fuels_cache", None)
                            load_fuels()
                        except Exception as ex: show_snack(str(ex), DARK_RED)
                    page.run_thread(bg)
                except Exception as ex: err.value=str(ex); err.update()
            dialog = ft.AlertDialog(title=ft.Text(f"Update {name} Price"), content=ft.Column(tight=True, controls=[pf, err]), actions=[ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)), ft.FilledButton("Save", bgcolor=DARK_RED, color="white", on_click=do_save)])
            open_dialog_compat(page, dialog)

        capacity = fuel["tank_capacity"]
        raw_batches = fuel.get("batches", [])
        if raw_batches and raw_batches[0].get("id", 0) > raw_batches[-1].get("id", 0):
            batches = list(reversed(raw_batches))
        else:
            batches = raw_batches
        threshold_pct = (threshold / capacity * 100) if capacity else 0
        threshold_align_x = max(-1, min(1, threshold_pct / 50 - 1))
        is_below = current <= threshold
        base_price = fuel.get("price", 0)

        if batches and len(batches) > 0:
            active_price = float(batches[0].get("selling_price", batches[0].get("price", base_price)))
        else:
            active_price = float(base_price)
        bar_segments = []
        FIFO_COLORS = ["#8B0000", "#A82A2A", "#C94A4A", "#E07A7A"]

        def batch_liters(b):
            return float(b.get("remaining_liters", b.get("current_liters", b.get("liters_remaining", b.get("liters", b.get("quantity", 0))))))

        empty_liters = max(0, capacity - current)
        has_empty = empty_liters >= 1
        visible_idx = [i for i, b in enumerate(batches) if batch_liters(b) > 0]
        first_idx = visible_idx[0] if visible_idx else None
        last_idx = visible_idx[-1] if visible_idx else None

        if batches:
            for i, b in enumerate(batches):
                liters = float(b.get("remaining_liters", b.get("current_liters", b.get("liters_remaining", b.get("liters", b.get("quantity", 0))))))
                if liters <= 0:
                    continue
                batch_price = float(b.get("selling_price", b.get("price", price)))
                
                bar_segments.append(
                    ft.Container(
                        expand=int(liters) if liters >= 1 else 1,
                        height=18,
                        bgcolor=FIFO_COLORS[i % len(FIFO_COLORS)],
                        tooltip=f"Batch {i+1} - {liters:,.0f}L @ ₱{price:.2f}",
                        alignment=ft.Alignment.CENTER,
                        border_radius=ft.BorderRadius.only(
                            top_left=10 if i == first_idx else 0, bottom_left=10 if i == first_idx else 0,
                            top_right=10 if (i == last_idx and not has_empty) else 0,
                            bottom_right=10 if (i == last_idx and not has_empty) else 0,
                        ),
                        content=ft.Text(
                            f"₱{batch_price:.2f}",
                            size=9, color=WHITE, weight=ft.FontWeight.BOLD
                        ) if capacity and (liters / capacity) > 0.1 else None
                    )
                )
            if has_empty:
                bar_segments.append(
                    ft.Container(
                        expand=int(empty_liters) if empty_liters >= 1 else 1,
                        height=18,
                        bgcolor="#E5E7EB",
                        border_radius=ft.BorderRadius.only(top_right=10, bottom_right=10)
                    )
                )
        else:
            bar_segments = [
                ft.Container(expand=int(percent), height=18, bgcolor=DARK_RED, border_radius=6),
                ft.Container(expand=int(100 - percent), height=18, bgcolor="#E5E7EB", border_radius=6) if percent < 100 else ft.Container()
            ]
            
        legend_items = []
        if batches and len(batches) > 1:
            for i, b in enumerate(batches[:4]):
                l_val = float(b.get("remaining_liters", b.get("current_liters", b.get("liters_remaining", b.get("liters", b.get("quantity", 0))))))
                p_val = float(b.get("selling_price", b.get("price", 0)))
                legend_items.append(
                    ft.Row([
                        ft.Container(width=8, height=8, bgcolor=FIFO_COLORS[i % len(FIFO_COLORS)], border_radius=4),
                        ft.Text(f"{l_val:,.0f}L @ ₱{p_val:.2f}", size=10, color=BLACK)
                    ], spacing=4, tight=True)
                )

        progress_with_threshold = ft.Column(spacing=6, controls=[
            ft.Row([
                ft.Text("Current Level", size=12, color=BLACK, weight=ft.FontWeight.W_600),
                ft.Row([
                    ft.Text(f"{current:,.0f} L ({percent:.0f}%)", size=12, weight=ft.FontWeight.BOLD),
                    ft.Text(f"• {len(batches)} batches", size=10, color="#6B7280") if batches else ft.Container()
                ], spacing=6)
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),

            ft.Stack(
                height=26,
                controls=[
                    ft.Container(top=4, left=0, right=0, content=ft.Row(spacing=1, controls=bar_segments)),
                    ft.Container(
                        alignment=ft.Alignment(threshold_align_x, 0),
                        content=ft.Container(
                            ink=True, on_click=open_threshold,
                            tooltip=f"Threshold {threshold:,.0f}L - tap to edit",
                            content=ft.Column(spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                                ft.Text("▼", size=10, color=ORANGE if is_below else BLACK, weight=ft.FontWeight.BOLD),
                                ft.Container(width=3, height=20, bgcolor=ORANGE if is_below else BLACK, border_radius=2)
                            ])
                        )
                    )
                ]
            ),
            
            ft.Row([
                ft.Text("0L", size=9, color="#9CA3AF"),
                ft.Text(f"Threshold {threshold_pct:.0f}%", size=9, color=ORANGE if is_below else "#6B7280", weight=ft.FontWeight.BOLD),
                ft.Text(f"{capacity:,}L", size=9, color="#9CA3AF"),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),

            ft.Row(legend_items, spacing=16, wrap=True) if legend_items else ft.Container(),
        ])

        return ft.Container(
            bgcolor=WHITE, border_radius=10, padding=20, shadow=ft.BoxShadow(blur_radius=6, color="#00000012", offset=ft.Offset(0, 2)),
            content=ft.Column([
                ft.Row([
                    ft.Column([
                        ft.Text(name, size=16, weight=ft.FontWeight.BOLD, color=BLACK),
                        ft.Text(f"Capacity: {capacity:,.1f} L", size=12, color=BLACK)
                    ], spacing=2),
                    ft.Container(
                        content=ft.Text("RESTOCK", size=11, color=DARK_RED, weight=ft.FontWeight.BOLD),
                        border=ft.Border.all(1, DARK_RED), border_radius=6,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                        ink=True, on_click=open_restock
                    )
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Container(height=12),
                ft.Row([
                    ft.Container(
                        expand=True,
                        content=ft.Column([
                            progress_with_threshold,
                            ft.Container(height=8),
                            ft.Row([
                                ft.Container(
                                    expand=True, bgcolor="#F9FAFB", border_radius=6, padding=12,
                                    ink=True, tooltip="Tap to view dipstick sync records",
                                    on_click=lambda e, fuel_id=fid: open_dipstick_history(initial_fuel_id=fuel_id),
                                    content=ft.Column([
                                        ft.Row([
                                            ft.Text("Dipstick", size=11, color=BLACK, weight=ft.FontWeight.W_600),
                                            ft.Icon(ft.Icons.HISTORY, size=12, color=DARK_RED)
                                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                                        ft.Text(f"{dipstick} cm", size=16, weight=ft.FontWeight.BOLD, color=BLACK),
                                        ft.Text("Tap for sync logs", size=9, color=DARK_RED, italic=True)
                                    ], spacing=4)
                                ),
                                ft.Container(
                                    expand=True, bgcolor="#FFFBF5", border=ft.Border.all(1, "#F3E8D3"),
                                    border_radius=6, padding=12, ink=True, tooltip="Tap to edit threshold",
                                    on_click=open_threshold,
                                    content=ft.Column([
                                        ft.Row([
                                            ft.Text("Threshold", size=11, color=BLACK, weight=ft.FontWeight.W_600),
                                            ft.Icon(ft.Icons.EDIT_OUTLINED, size=12, color=DARK_RED)
                                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                                        ft.Text(f"{threshold:,.0f} L", size=16, weight=ft.FontWeight.BOLD, color=BLACK),
                                        ft.Text("Tap to edit", size=9, color=DARK_RED, italic=True)
                                    ], spacing=4)
                                )
                            ], spacing=12)
                        ], spacing=8)
                    ),
                    ft.Container(
                        width=200, bgcolor="#FFFBF5", border=ft.Border.all(1, "#F3E8D3"),
                        border_radius=8, padding=16, ink=True, on_click=open_price,
                        content=ft.Column([
                            ft.Row([ft.Icon(ft.Icons.LOCAL_OFFER_OUTLINED, size=16, color=DARK_RED), ft.Text("Current Price", size=11, weight=ft.FontWeight.BOLD, color=BLACK)], spacing=6),
                            ft.Row([ft.Text(f"₱{active_price:.2f}", size=24, weight=ft.FontWeight.BOLD, color=DARK_RED), ft.Text("/ L", size=12, color=BLACK)], spacing=4),
                            ft.Text("Tap to edit", size=10, color=BLACK, italic=True)
                        ], spacing=2)
                    )
                ], spacing=20)
            ], spacing=0)
        )
    
    def open_global_restock_oil_dialog(e):
        oils = auth.get("oils_cache", [])
        if not oils:
            show_snack("Inventory database loading. Please wait.", DARK_RED)
            return

        oil_options = [
            ft.dropdown.Option(key=str(o["id"]), text=f"{o.get('brand','')} {o.get('name','')}") 
            for o in oils
        ]
        
        oil_dropdown = ft.Dropdown(
            label="Select Oil Product", 
            options=oil_options, 
            width=200, 
            value=oil_options[0].key if oil_options else None
        )
        qf = ft.TextField(label="Qty to add", width=200, keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)
        cf = ft.TextField(label="Total cost", width=200, value="0", keyboard_type=ft.KeyboardType.NUMBER)
        err = ft.Text("", size=11, color=DARK_RED)

        def do_r(ev):
            try:
                if not oil_dropdown.value:
                    err.value = "Select an oil product"; err.update(); return
                q = int(float(qf.value or 0))
                if q <= 0: err.value = "Enter qty"; err.update(); return
                
                selected_id = int(oil_dropdown.value)
                matched_oil = next((x for x in oils if x["id"] == selected_id), {})
                
                close_dialog_compat(page)
                def bg():
                    time.sleep(0.1)
                    try:
                        restock_oil(auth, selected_id, q, float(cf.value or 0))
                        show_snack(f"Restocked {matched_oil.get('brand','')} {matched_oil.get('name','')}", GREEN)
                        auth.pop("oils_cache", None)
                        load_oils()
                    except Exception as ex: show_snack(str(ex), DARK_RED)
                page.run_thread(bg)
            except Exception as ex: err.value = str(ex); err.update()

        dialog = ft.AlertDialog(
            title=ft.Text("Restock Oil Product"), 
            content=ft.Column(tight=True, controls=[oil_dropdown, qf, cf, err]), 
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)), 
                ft.FilledButton("Restock", bgcolor=DARK_RED, color="white", on_click=do_r)
            ]
        )
        open_dialog_compat(page, dialog)

    def open_edit_oil_dialog(o: dict):
        oil_id = o.get("id")
        bf = ft.TextField(label="Brand", width=200, value=o.get('brand',''))
        nf = ft.TextField(label="Oil Name", width=200, value=o.get('name',''))
        vf = ft.TextField(label="Variant", width=200, value=o.get('variant',''))
        sf = ft.TextField(label="Stock", width=200, value=str(o.get('stock',0)), keyboard_type=ft.KeyboardType.NUMBER)
        pf = ft.TextField(label="Price", width=200, value=str(o.get('price',0)), keyboard_type=ft.KeyboardType.NUMBER)
        tf = ft.TextField(label="Reorder Point", width=200, value=str(o.get('low_stock_threshold',5)), keyboard_type=ft.KeyboardType.NUMBER)
        err = ft.Text("", size=11, color=DARK_RED)

        selected_file = {"bytes": None, "name": None}
        img_status = ft.Text("Image: Set" if o.get("image_url") else "No image uploaded", size=11, color="grey")

        async def pick_image(_):
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.IMAGE,
                with_data=True,
            )
            if not files:
                return
            f = files[0]
            try:
                if f.path:
                    with open(f.path, "rb") as fh:
                        selected_file["bytes"] = fh.read()
                else:
                    selected_file["bytes"] = f.bytes
                selected_file["name"] = f.name
                img_status.value = f"Selected: {f.name}"
                img_status.color = GREEN
            except Exception as ex:
                img_status.value = f"Could not read image: {ex}"
                img_status.color = DARK_RED
            img_status.update()

        upload_btn = ft.OutlinedButton(
            "Choose Product Image",
            icon=ft.Icons.IMAGE_OUTLINED,
            on_click=pick_image,
        )

        def do_save(ev):
            try:
                if not bf.value or not nf.value: 
                    err.value = "Brand and name required"
                    err.update()
                    return

                payload = {
                    "brand": bf.value,
                    "name": nf.value,
                    "variant": vf.value,
                    "stock": int(float(sf.value or 0)),
                    "price": float(pf.value or 0),
                    "low_stock_threshold": int(float(tf.value or 5))
                }
                
                close_dialog_compat(page)
                
                def bg():
                    time.sleep(0.1)
                    try:
                        update_oil(auth, oil_id, payload)
                        
                        if selected_file["bytes"]:
                            upload_oil_image(auth, oil_id, selected_file["bytes"], selected_file["name"])
                            
                        show_snack(f"Updated {bf.value} {nf.value}", GREEN)
                        auth.pop("oils_cache", None)
                        load_oils()                  
                    except Exception as ex: 
                        show_snack(f"Update failed: {str(ex)}", DARK_RED)
                page.run_thread(bg)
            except Exception as ex: 
                err.value = str(ex)
                err.update()

        dialog = ft.AlertDialog(
            title=ft.Text("Edit Product Settings"), 
            content=ft.Column(tight=True, controls=[bf, nf, vf, sf, pf, tf, upload_btn, img_status, err]), 
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)), 
                ft.FilledButton("Save Changes", bgcolor=DARK_RED, color="white", on_click=do_save)
            ]
        )
        open_dialog_compat(page, dialog)

    def oil_table(oils: list):
        IMG_SIZE = 72
        IMG_COL_W = IMG_SIZE + 20
        def h_cell(t,w): return ft.Container(width=w, padding=10, content=ft.Text(t, size=12, weight=ft.FontWeight.BOLD, color=BLACK))
        def d_cell(t,w): return ft.Container(width=w, padding=10, content=ft.Text(str(t), size=13, color=BLACK))
    
        header_row = ft.Container(
            bgcolor="#F9FAFB", border=ft.Border.only(bottom=ft.BorderSide(1, "#E5E7EB")), 
            content=ft.Row([
                h_cell("Image", IMG_COL_W), 
                h_cell("Oil Name", 180), 
                h_cell("Brand", 100), 
                h_cell("Stock", 100), 
                h_cell("Threshold", 90), 
                h_cell("Price", 80), 
                h_cell("Status", 110)
            ], spacing=0)
        )
    
        rows = []
        for i, oil in enumerate(oils):
            img_url = oil.get("image_url")
            if img_url and img_url.startswith("/"):
                img_url = f"{API_URL.rstrip('/')}{img_url}"

            img_control = (
                ft.Image(
                    src=img_url, 
                    width=IMG_SIZE, 
                    height=IMG_SIZE, 
                    fit=ft.BoxFit.COVER, 
                    border_radius=8
                ) 
                if img_url else 
                ft.Icon(ft.Icons.WATER_DROP_OUTLINED, size=40, color="grey")
            )
            img_cell = ft.Container(width=IMG_COL_W, padding=8, alignment=ft.Alignment.CENTER, content=img_control)

            rows.append(ft.Container(
                bgcolor="#FAFAFA" if i%2==0 else WHITE, 
                border=ft.Border.only(bottom=ft.BorderSide(1, "#F3F4F6")), 
                ink=True, 
                on_click=lambda e, o=oil: open_edit_oil_dialog(o),
                content=ft.Row([
                    img_cell, 
                    d_cell(oil.get('name',''), 180), 
                    d_cell(oil.get('brand',''), 100), 
                    d_cell(f"{oil.get('stock',0)} pcs", 100), 
                    d_cell(f"{oil.get('low_stock_threshold',5)}", 90), 
                    d_cell(f"₱{oil.get('price',0):.2f}", 80), 
                    ft.Container(width=110, padding=10, content=status_badge(oil.get('stock',0), oil.get('low_stock_threshold',5)))
                ], spacing=0)
            ))
        return ft.Container(bgcolor=WHITE, border_radius=10, clip_behavior=ft.ClipBehavior.HARD_EDGE, shadow=ft.BoxShadow(blur_radius=6, color="#00000012", offset=ft.Offset(0,2)), content=ft.Column([header_row, *rows], spacing=0))

    def go_dashboard(e):
        from pages.admin_dashboard import dashboard_page
        page.controls.clear()
        page.add(dashboard_page(page, auth))
        page.update()

    def open_dipstick(e):
        cmf = ft.TextField(label="Dipstick cm", width=200, keyboard_type=ft.KeyboardType.NUMBER, autofocus=True)
        drop = ft.Dropdown(label="Fuel Type", width=200, options=[ft.dropdown.Option("Regular"), ft.dropdown.Option("Premium"), ft.dropdown.Option("Diesel")], value="Regular")
        res = ft.Text("", size=12)
        err = ft.Text("", size=11, color=DARK_RED)

        def convert(ev):
            try:
                cm = int(float(cmf.value or 0))
                r = dipstick_convert(auth, cm, drop.value)
                res.value = f"{cm}cm = {r['liters']}L ({r['percentage']:.1f}%)"
                res.update()
                err.value = ""
                err.update()
            except Exception as ex:
                err.value = str(ex)
                err.update()

        def sync(ev):
            try:
                cm = int(float(cmf.value or 0))
                fuels = auth.get("fuels_cache") or get_fuels(auth)
                fuel = next((x for x in fuels if x["name"] == drop.value), None)
                if not fuel:
                    err.value = "Fuel not found"
                    err.update()
                    return

                sync_result = sync_dipstick(auth, fuel["id"], cm)
                diff = float(sync_result.get("difference", 0) or 0)

                close_dialog_compat(page)
                show_snack(f"{drop.value} synced to {cm}cm ({diff:+,.2f} L)", GREEN)
                auth.pop("fuels_cache", None)
                load_fuels()
            except Exception as ex:
                err.value = str(ex)
                err.update()

        dialog = ft.AlertDialog(
            title=ft.Text("Dipstick Converter"),
            content=ft.Column(tight=True, controls=[drop, cmf, res, err]),
            actions=[
                ft.TextButton("Close", on_click=lambda e: close_dialog_compat(page)),
                ft.FilledButton("Convert", bgcolor=DARK_RED, color=WHITE, on_click=convert),
                ft.FilledButton("Sync", bgcolor=GREEN, color=WHITE, on_click=sync),
            ],
        )
        open_dialog_compat(page, dialog)

    def open_add_oil(e):
        bf = ft.TextField(label="Brand", width=200, autofocus=True)
        nf = ft.TextField(label="Oil Name", width=200)
        vf = ft.TextField(label="Variant", width=200)
        sf = ft.TextField(label="Stock", width=200, value="0", keyboard_type=ft.KeyboardType.NUMBER)
        pf = ft.TextField(label="Price", width=200, value="0", keyboard_type=ft.KeyboardType.NUMBER)
        cf = ft.TextField(label="Cost", width=200, value="0", keyboard_type=ft.KeyboardType.NUMBER)
        tf = ft.TextField(label="Reorder Point", width=200, value="5", keyboard_type=ft.KeyboardType.NUMBER)
        err = ft.Text("", size=11, color=DARK_RED)

        selected_file = {"bytes": None, "name": None}
        img_status = ft.Text("No image selected", size=11, color="grey")

        async def pick_image(_):
            files = await file_picker.pick_files(
                allow_multiple=False,
                file_type=ft.FilePickerFileType.IMAGE,
                with_data=True,
            )
            if not files:
                return
            f = files[0]
            try:
                if f.path:
                    with open(f.path, "rb") as fh:
                        selected_file["bytes"] = fh.read()
                else:
                    selected_file["bytes"] = f.bytes
                selected_file["name"] = f.name
                img_status.value = f"Selected: {f.name}"
                img_status.color = GREEN
            except Exception as ex:
                img_status.value = f"Could not read image: {ex}"
                img_status.color = DARK_RED
            img_status.update()

        upload_btn = ft.OutlinedButton(
            "Choose Product Image",
            icon=ft.Icons.IMAGE_OUTLINED,
            on_click=pick_image,
        )

        def do_add(ev):
            try:
                if not bf.value or not nf.value: 
                    err.value = "Brand and name required"
                    err.update()
                    return
                close_dialog_compat(page)
                def bg():
                    time.sleep(0.1)
                    try:
                        created = create_oil_product(
                            auth, 
                            bf.value, 
                            nf.value, 
                            int(float(sf.value or 0)), 
                            float(pf.value or 0), 
                            float(cf.value or 0), 
                            vf.value, 
                            int(float(tf.value or 5))
                        )

                        img_failed = None
                        if selected_file["bytes"]:
                            try:
                                new_id = None
                                if isinstance(created, dict):
                                    new_id = created.get("id") or (created.get("data") or {}).get("id")
                                if new_id is None:
                                    fresh = get_oils(auth)
                                    match = [x for x in fresh
                                             if x.get("brand") == bf.value and x.get("name") == nf.value
                                             and (x.get("variant") or "") == (vf.value or "")]
                                    if match:
                                        new_id = max(m["id"] for m in match)
                                if new_id is None:
                                    raise Exception("could not find the new product")
                                upload_oil_image(auth, new_id, selected_file["bytes"], selected_file["name"])
                            except Exception as ex:
                                img_failed = str(ex)

                        if img_failed:
                            show_snack(f"Added {bf.value} {nf.value}, but image upload failed: {img_failed}", DARK_RED)
                        else:
                            show_snack(f"Added {bf.value} {nf.value}", GREEN)
                        auth.pop("oils_cache", None)
                        load_oils()
                    except Exception as ex: 
                        show_snack(str(ex), DARK_RED)
                page.run_thread(bg)
            except Exception as ex: 
                err.value = str(ex)
                err.update()

        dialog = ft.AlertDialog(
            title=ft.Text("Add Oil Product"), 
            content=ft.Column(tight=True, controls=[bf, nf, vf, sf, pf, cf, tf, upload_btn, img_status, err]), 
            actions=[
                ft.TextButton("Cancel", on_click=lambda e: close_dialog_compat(page)), 
                ft.FilledButton("Add", bgcolor=DARK_RED, color="white", on_click=do_add)
            ]
        )
        open_dialog_compat(page, dialog)

    dipstick_history_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(ft.Icons.HISTORY, size=16, color=DARK_RED), ft.Text("SYNC RECORDS", color=DARK_RED, size=12, weight=ft.FontWeight.BOLD)], spacing=6, tight=True),
        style=ft.ButtonStyle(side=ft.BorderSide(1, DARK_RED)),
        on_click=open_dipstick_history,
    )
    dipstick_btn = ft.Button(content=ft.Row([ft.Icon(ft.Icons.STRAIGHTEN, size=16, color=WHITE), ft.Text("DIPSTICK CONVERTER", color=WHITE, size=12, weight=ft.FontWeight.BOLD)], spacing=6, tight=True), bgcolor=DARK_RED, on_click=open_dipstick)
    add_oil_btn = ft.Button(content=ft.Row([ft.Icon(ft.Icons.ADD, size=16, color=WHITE), ft.Text("ADD OIL", color=WHITE, size=12, weight=ft.FontWeight.BOLD)], spacing=6, tight=True), bgcolor=DARK_RED, on_click=open_add_oil, visible=False)
    
    restock_oil_btn = ft.Button(
        content=ft.Row([ft.Icon(ft.Icons.INVENTORY_2_OUTLINED, size=16, color=WHITE), ft.Text("RESTOCK OIL", color=WHITE, size=12, weight=ft.FontWeight.BOLD)], spacing=6, tight=True),
        bgcolor=DARK_RED, 
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6), padding=ft.Padding.symmetric(horizontal=16, vertical=10)), 
        visible=False,
        on_click=open_global_restock_oil_dialog
    )
    
    title_row = ft.Row(controls=[ft.Container(expand=True), dipstick_history_btn, dipstick_btn, add_oil_btn, restock_oil_btn], alignment=ft.MainAxisAlignment.END, spacing=10)

    FUEL_CARD_COLORS = {
        "regular": (GREEN, GREEN, "#DCEFE3"),
        "premium": (DARK_RED, DARK_RED, "#F3DADA"),
        "diesel":  ("#F5C243", "#A16207", "#FCF1D0"),
    }
    FUEL_CARD_FALLBACKS = [("#1565C0", "#1565C0", "#DCE8F7"), (ORANGE, ORANGE, "#FBE8CF")]

    def make_fuel_sold_card(fuel_name, liters, palette):
        accent, text_color, tint = palette
        return ft.Container(
            content=ft.Row(controls=[
                ft.Container(width=5, bgcolor=accent),
                ft.Container(
                    expand=True, padding=ft.Padding.symmetric(horizontal=14, vertical=12),
                    content=ft.Row(controls=[
                        ft.Container(width=34, height=34, border_radius=17, bgcolor=tint, alignment=ft.Alignment.CENTER,
                                     content=ft.Icon(ft.Icons.LOCAL_GAS_STATION, size=18, color=text_color)),
                        ft.Column(controls=[
                            ft.Text(f"{fuel_name} Sold Today", size=11, color="#666666"),
                            ft.Text(f"{liters:,.2f} L", size=18, weight=ft.FontWeight.BOLD, color=text_color),
                        ], spacing=2, tight=True),
                    ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ),
            ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH),
            bgcolor=WHITE, border_radius=8, height=76, expand=True,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2))
        )

    fuel_summary_row = ft.Row(controls=[], spacing=12)
    fuel_summary_wrap = ft.Container(content=fuel_summary_row, padding=ft.Padding.only(bottom=12))

    def load_daily_summary():
        def bg():
            try:
                data = get_daily_liters_summary(auth)
                cards = []
                for i, fb in enumerate(data.get("fuel_breakdown", [])):
                    name = fb.get("fuel_name", "Fuel")
                    palette = next((c for k, c in FUEL_CARD_COLORS.items() if k in name.lower()), FUEL_CARD_FALLBACKS[i % len(FUEL_CARD_FALLBACKS)])
                    cards.append(make_fuel_sold_card(name, float(fb.get("liters_sold", 0) or 0), palette))
                if cards:
                    fuel_summary_row.controls = cards
            except Exception as ex:
                print("load_daily_summary error:", ex)
            try: page.update()
            except: pass
        page.run_thread(bg)

    tab_fuel = ft.Container(padding=ft.Padding.symmetric(vertical=10, horizontal=16), ink=True)
    tab_oil = ft.Container(padding=ft.Padding.symmetric(vertical=10, horizontal=16), ink=True)
    tabs_row = ft.Row([tab_fuel, tab_oil], spacing=12)

    def refresh_tabs(update_page=True):
        is_fuel = selected["tab"] == "fuel"
        fuel_summary_wrap.visible = is_fuel
        dipstick_btn.visible = is_fuel
        dipstick_history_btn.visible = is_fuel
        add_oil_btn.visible = not is_fuel
        restock_oil_btn.visible = not is_fuel  
        
        tab_fuel.content = ft.Row([ft.Icon(ft.Icons.LOCAL_GAS_STATION, size=18, color=DARK_RED if is_fuel else BLACK), ft.Text("FUEL INVENTORY", size=12, weight=ft.FontWeight.BOLD, color=DARK_RED if is_fuel else BLACK)], spacing=6, alignment=ft.MainAxisAlignment.CENTER)
        tab_fuel.border = ft.Border.only(bottom=ft.BorderSide(2, DARK_RED if is_fuel else ft.Colors.TRANSPARENT))
        tab_oil.content = ft.Row([ft.Icon(ft.Icons.SHOPPING_CART, size=18, color=DARK_RED if not is_fuel else BLACK), ft.Text("OIL INVENTORY", size=12, weight=ft.FontWeight.BOLD, color=DARK_RED if not is_fuel else BLACK)], spacing=6, alignment=ft.MainAxisAlignment.CENTER)
        tab_oil.border = ft.Border.only(bottom=ft.BorderSide(2, DARK_RED if not is_fuel else ft.Colors.TRANSPARENT))

        if is_fuel:
            load_daily_summary()
            load_fuels()  
        else:
            load_oils()  
                
        if update_page:
            try: page.update()
            except: pass

    tab_fuel.on_click = lambda e: (selected.update(tab="fuel"), refresh_tabs(update_page=True))
    tab_oil.on_click = lambda e: (selected.update(tab="oil"), refresh_tabs(update_page=True))

    refresh_tabs(update_page=False)

    header = ft.Container(
        content=ft.Row([
            ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color=WHITE, on_click=go_dashboard),
            ft.Text("Inventory", color=WHITE, size=22, weight=ft.FontWeight.BOLD),
            ft.Row([
                ft.Text("U-Fuel", color=WHITE, size=18, weight=ft.FontWeight.BOLD),
                ft.Container(width=42, height=42, bgcolor=WHITE, border_radius=20, clip_behavior=ft.ClipBehavior.HARD_EDGE, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN, border_radius=20)),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=18, horizontal=24),
    )

    footer = ft.Container(
        content=ft.Row([
            ft.Container(content=ft.Row([ft.Icon(ft.Icons.LOGOUT, color=WHITE, size=16), ft.Text("LOGOUT", color=WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=6), bgcolor="#6B6B6B", border_radius=6, padding=ft.Padding.symmetric(vertical=8, horizontal=14), ink=True, on_click=go_logout),
            ft.Text("GAStoKITA", color=WHITE, size=12, weight=ft.FontWeight.BOLD),
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, color=WHITE, size=18), ft.Text(auth.get("name","ADMIN"), color=WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=4),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    body = ft.Container(expand=True, padding=24, content=ft.Column([title_row, ft.Container(height=12), tabs_row, ft.Container(height=12), fuel_summary_wrap, content_area], spacing=0, expand=True))

    return ft.Column(spacing=0, expand=True, controls=[header, body, footer])