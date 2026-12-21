import flet as ft
import os, re, time
from datetime import datetime, date, timedelta
from concurrent.futures import ThreadPoolExecutor
import flet_charts as fch
from pages.api_client import (
    get_peak_hours, get_heatmap, get_fuel_profit_margins,
    get_unified_profit_margins,
    get_revenue_summary, get_attendant_rankings,
    get_attendant_performance, get_sales_trend,
    generate_business_report, save_business_report_pdf,
    list_business_reports
)
try:
    from pages.api_client import get_top_oils
except ImportError:
    get_top_oils = None

DARK_RED      = "#8B0000"
TEXT_WHITE    = "#FFFFFF"
COLOR_REGULAR = "#0CA940"
COLOR_PREMIUM = "#E3242B"
COLOR_DIESEL  = "#F5C243"
CARD_BORDER   = "#E6E6E6"


def _h12(h):
    h = int(h) % 24
    return (h % 12 or 12), ("AM" if h < 12 else "PM")

def hour_label(h):
    n, ap = _h12(h)
    return f"{n}{ap}"

def time_text(h, minute=0):
    n, ap = _h12(h)
    return f"{n}:{int(minute):02d} {ap}"

def convert_window(text):
    def sub(m):
        n, ap = _h12(int(m.group(1)))
        mi = int(m.group(2))
        return f"{n} {ap}" if mi == 0 else f"{n}:{mi:02d} {ap}"
    return re.sub(r"\b(\d{1,2}):(\d{2})\b", sub, str(text))

def analytics_page(page: ft.Page, auth: dict):
    page.title = "Analytics & Performance Dashboard"
    page.bgcolor = "#F4F5F7"
    page.padding = 0
    page.theme = ft.Theme(color_scheme_seed=DARK_RED)
    selected_attendant = {"name": None}
    active_report = {"data": None}

    def show_snack(text, bgcolor="#323232"):
        sb = ft.SnackBar(
            content=ft.Text(text, color=TEXT_WHITE, size=12),
            bgcolor=bgcolor,
            duration=4500,
        )
        try:
            page.overlay.append(sb)
            sb.open = True
            page.update()
        except Exception as ex:
            print(f"[analytics] snackbar error: {ex}")

    def card_box(content, padding=18, expand=False, visible=True):
        return ft.Container(
            content=content,
            bgcolor="white",
            border_radius=10,
            border=ft.Border.all(1, CARD_BORDER),
            padding=padding,
            shadow=ft.BoxShadow(blur_radius=6, color="#0000000D", offset=ft.Offset(0, 2)),
            expand=expand,
            visible=visible,
        )

    def safe_ui_refresh(*controls):
        for c in controls:
            try:
                c.update()
            except Exception:
                pass

    days_dropdown = ft.DropdownM2(
        label="Period", value="30", filled=True, fill_color="#FAFAFA",
        border_radius=8, border_color="#D0D0D0", focused_border_color=DARK_RED,
        width=145, height=44, text_size=13, content_padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        options=[
            ft.dropdownm2.Option("7", "Last 7 days"),
            ft.dropdownm2.Option("30", "Last 30 days"),
            ft.dropdownm2.Option("90", "Last 90 days"),
            ft.dropdownm2.Option("365", "Last Year"),
        ]
    )
    product_dropdown = ft.DropdownM2(
        label="Product", value="all", filled=True, fill_color="#FAFAFA",
        border_radius=8, border_color="#D0D0D0", focused_border_color=DARK_RED,
        width=135, height=44, text_size=13, content_padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        options=[
            ft.dropdownm2.Option("all", "All Products"),
            ft.dropdownm2.Option("fuel", "Fuel Only"),
            ft.dropdownm2.Option("oil", "Oil Only"),
        ]
    )

    attendant_sort_dropdown = ft.DropdownM2(
        label="Sort By", value="revenue", filled=True, fill_color="#FAFAFA",
        border_radius=8, border_color="#D0D0D0", focused_border_color=DARK_RED,
        width=175, height=44, text_size=13, content_padding=ft.Padding.symmetric(horizontal=10, vertical=4),
        options=[
            ft.dropdownm2.Option("revenue", "Revenue"),
            ft.dropdownm2.Option("liters", "Liters Sold"),
            ft.dropdownm2.Option("transactions", "Transactions"),
            ft.dropdownm2.Option("oil_pcs", "Oil Pieces"),
            ft.dropdownm2.Option("avg_ticket", "Avg Ticket Size"),
        ]
    )

    rev_text    = ft.Text("₱0", size=21, weight=ft.FontWeight.BOLD, color="#1B1B1B")
    profit_text = ft.Text("₱0", size=21, weight=ft.FontWeight.BOLD, color="#2E7D32")
    margin_text = ft.Text("0%", size=21, weight=ft.FontWeight.BOLD, color="#1565C0")
    peak_text   = ft.Text("N/A", size=20, weight=ft.FontWeight.BOLD, color="#4A148C")

    def make_kpi_card(label, value_ctrl, icon, accent_color, expand=True):
        badge_content = (
            ft.Text(icon, size=18, weight=ft.FontWeight.BOLD, color=accent_color)
            if isinstance(icon, str)
            else ft.Icon(icon, size=20, color=accent_color)
        )
        return ft.Container(
            content=ft.Row([
                ft.Container(
                    width=38, height=38, border_radius=8,
                    bgcolor=ft.Colors.with_opacity(0.10, accent_color),
                    alignment=ft.Alignment.CENTER,
                    content=badge_content,
                ),
                ft.Column([
                    ft.Text(label, size=11, color="#666666", weight=ft.FontWeight.W_500),
                    value_ctrl,
                ], spacing=2, tight=True, expand=True),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor="white",
            border_radius=10,
            border=ft.Border.all(1, CARD_BORDER),
            padding=ft.Padding.symmetric(horizontal=16, vertical=14),
            expand=expand,
            shadow=ft.BoxShadow(blur_radius=6, color="#0000000D", offset=ft.Offset(0, 2)),
        )

    def make_mini_stat(label, value_ctrl, icon, accent_color, width=165):
        badge_content = (
            ft.Text(icon, size=13, weight=ft.FontWeight.BOLD, color=accent_color)
            if isinstance(icon, str)
            else ft.Icon(icon, size=14, color=accent_color)
        )
        return ft.Container(
            content=ft.Column([
                ft.Row([
                    badge_content,
                    ft.Text(label, size=11, color="#666666"),
                ], spacing=5),
                value_ctrl,
            ], spacing=4, tight=True),
            bgcolor="#FAFAFA",
            border=ft.Border.all(1, "#EAEAEA"),
            border_radius=8,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            width=width,
        )

    summary_row = ft.Row(controls=[
        make_kpi_card("Total Revenue", rev_text, "₱", "#2E7D32"),
        make_kpi_card("Gross Profit", profit_text, ft.Icons.TRENDING_UP, "#1565C0"),
        make_kpi_card("Profit Margin", margin_text, ft.Icons.PIE_CHART, DARK_RED),
        make_kpi_card("Peak Window", peak_text, ft.Icons.ACCESS_TIME, "#4A148C"),
    ], spacing=12)

    def make_inline_insight(text_str: str, icon=ft.Icons.AUTO_AWESOME, accent=DARK_RED, bg="#FFF8F8", border="#F3D6D6"):
        if not text_str:
            return None
        return ft.Container(
            content=ft.Row([
                ft.Icon(icon, size=15, color=accent),
                ft.Text(text_str, size=11.5, color="#333333", expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=bg,
            border=ft.Border.all(1, border),
            border_radius=8,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        )

    def _pick_relevant_line(items: list, keywords: tuple) -> str:
        for item in items or []:
            low = str(item).lower()
            if any(k in low for k in keywords):
                return str(item).strip()
        return ""

    report_status_text = ft.Text("", size=11, color="#666666", visible=False)
    export_pdf_btn = ft.Button(
        content="Export Report PDF",
        icon=ft.Icons.PICTURE_AS_PDF,
        bgcolor=DARK_RED,
        color=TEXT_WHITE,
        disabled=True,
        height=40,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
    )

    def export_current_report(e):
        rep = active_report["data"]
        if rep and rep.get("id"):
            open_saved_pdf(rep["id"])

    export_pdf_btn.on_click = export_current_report

    # ---- Past Reports Drawer ----
    history_state = {"open": False}
    history_list = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, height=60)
    history_status = ft.Text("", size=11, color="#555")

    def nice_dt(s):
        try:
            return datetime.fromisoformat(str(s)).strftime("%b %d, %Y %I:%M %p")
        except Exception:
            return str(s)

    def set_history_status(text, color="#555"):
        history_status.value = text
        history_status.color = color
        try:
            history_status.update()
        except Exception:
            pass

    def open_saved_pdf(report_id):
        def bg():
            set_history_status(f"Preparing PDF for report #{report_id}...")
            try:
                path = save_business_report_pdf(auth, report_id)
                set_history_status(f"Saved: {path}", "#2E7D32")
                show_snack(f"Saved: {path}", "#2E7D32")
                try:
                    if hasattr(os, "startfile"):
                        os.startfile(path)
                except Exception:
                    pass
            except Exception as ex:
                set_history_status(f"PDF failed: {ex}", "red")
                show_snack(f"PDF failed: {ex}", "#C62828")
        page.run_thread(bg)

    def render_report_history(rows):
        if not rows:
            history_list.controls = [ft.Text("No reports yet.", size=12, color="#777")]
        else:
            ctrls = []
            for r in rows:
                flag = {
                    "completed_no_ai": "  •  AI insights unavailable",
                    "completed_no_data": "  •  No sales in period"
                }.get(r.get("report_status"), "")
                ctrls.append(ft.Container(
                    content=ft.Row([
                        ft.Column([
                            ft.Text(f"#{r['id']}  {r['report_name']}", size=12, weight=ft.FontWeight.W_600, color="#222"),
                            ft.Text(
                                f"Generated {nice_dt(r['generated_at'])}  •  ₱{(r.get('total_revenue') or 0):,.2f}  •  "
                                f"{r.get('total_transactions') or 0} txns{flag}",
                                size=11, color="#666"
                            ),
                        ], spacing=2, expand=True),
                        ft.Row([
                            ft.TextButton(
                                "Open PDF", icon=ft.Icons.PICTURE_AS_PDF,
                                style=ft.ButtonStyle(color=DARK_RED),
                                on_click=lambda e, rid=r["id"]: open_saved_pdf(rid)
                            ),
                        ], spacing=4),
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    bgcolor="#FAFAFA", border=ft.Border.all(1, "#EAEAEA"), border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=4)
                ))
            history_list.controls = ctrls
        history_list.height = min(max(len(history_list.controls), 1) * 58, 220)
        try:
            history_list.update()
        except Exception:
            pass

    def load_report_history():
        def bg():
            try:
                render_report_history(list_business_reports(auth))
            except Exception as ex:
                history_list.controls = [ft.Text(f"Could not load past reports: {ex}", size=12, color="red")]
                try:
                    history_list.update()
                except Exception:
                    pass
        page.run_thread(bg)

    def toggle_history(e):
        history_state["open"] = not history_state["open"]
        history_panel.visible = history_state["open"]
        try:
            history_panel.update()
        except Exception:
            pass
        if history_state["open"]:
            set_history_status("")
            load_report_history()

    history_panel = card_box(
        visible=False,
        padding=14,
        content=ft.Column([
            ft.Row([
                ft.Row([
                    ft.Icon(ft.Icons.FOLDER_OPEN, size=18, color=DARK_RED),
                    ft.Text("Saved Business Reports", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                ], spacing=6),
                ft.Container(content=history_status, expand=True, padding=ft.Padding.only(left=12)),
                ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip="Close", on_click=toggle_history),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            history_list,
        ], spacing=8)
    )

    past_btn = ft.Container(
        content=ft.Row([
            ft.Icon(ft.Icons.HISTORY, color=DARK_RED, size=16),
            ft.Text("PAST REPORTS", color=DARK_RED, size=12, weight=ft.FontWeight.BOLD)
        ], spacing=6, tight=True, alignment=ft.MainAxisAlignment.CENTER),
        border=ft.Border.all(1.5, DARK_RED), border_radius=8, bgcolor="white",
        padding=ft.Padding.symmetric(vertical=8, horizontal=14), ink=True,
        tooltip="Open previously generated reports", on_click=toggle_history
    )

    control_toolbar = card_box(
        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        content=ft.Row([
            days_dropdown,
            product_dropdown,
            past_btn,
            export_pdf_btn,
            report_status_text,
        ], spacing=10, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    )

    def loading_placeholder(title):
        return ft.Column(controls=[
            ft.Text(title, size=14, weight=ft.FontWeight.BOLD, color="#222"),
            ft.Container(
                padding=24, alignment=ft.Alignment.CENTER, expand=True,
                content=ft.Row([
                    ft.ProgressRing(width=18, height=18, stroke_width=2.5, color=DARK_RED),
                    ft.Text("Loading data...", size=12, color="#777")
                ], spacing=10, alignment=ft.MainAxisAlignment.CENTER)
            )
        ], spacing=8, expand=True)

    sales_trend_container = card_box(content=loading_placeholder("Sales Trend"), padding=16, expand=True)
    fuel_pie_container    = card_box(content=loading_placeholder("Fuel Consumption Share"), padding=16, expand=True)
    oil_bar_container     = card_box(content=loading_placeholder("Top Selling Oils (Qty)"), padding=16, expand=True)
    periods_container     = card_box(content=loading_placeholder("Margin by Period (7 vs 30 vs 90 days)"), padding=16, expand=True)
    heatmap_container     = card_box(content=loading_placeholder("Demand Heatmap (Day vs Hour)"), padding=16, expand=True)

    ranking_table = ft.DataTable(
        heading_row_color="#FAFAFA",
        heading_row_height=42,
        data_row_min_height=44,
        data_row_max_height=48,
        divider_thickness=0.8,
        horizontal_lines=ft.BorderSide(0.8, "#F0F0F0"),
        expand=True,
        columns=[
            ft.DataColumn(ft.Container(ft.Text("Rank", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Attendant", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Total Revenue", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Transactions", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Liters Sold", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Oil Qty", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Avg Ticket", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
            ft.DataColumn(ft.Container(ft.Text("Action", weight=ft.FontWeight.BOLD, size=12, color="#444"), alignment=ft.Alignment.CENTER, expand=True)),
        ],
        rows=[]
    )

    leaderboard_insight_slot = ft.Container(visible=False)

    leaderboard_container = card_box(
        padding=20,
        content=ft.Column(
            controls=[
                ft.Row([
                    ft.Text("Attendant Sales Leaderboard", size=15, weight=ft.FontWeight.BOLD, color="#222"),
                    attendant_sort_dropdown,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Divider(color="#EEEEEE", height=16),
                ft.Row(
                    controls=[ranking_table],
                    expand=True,
                ),
                leaderboard_insight_slot,
            ],
            spacing=8,
        )
    )

    detailed_perf_container = card_box(
        padding=18,
        visible=False,
        content=ft.Text("Select an attendant from the leaderboard above to view deep performance analytics.", color="#777", size=12)
    )

    def build_fuel_pie(fuel_data, card_h=385, report=None):
        if not fuel_data:
            return ft.Text("No fuel sales", size=12, color="#777")

        total_r = max(110, min(195, (card_h - 80) / 2))
        hole_r, ring_r = int(total_r * 0.36), int(total_r * 0.64)

        total = sum([f.get("liters_sold", 0) for f in fuel_data]) or 1

        fuel_color_map = {
            "regular": COLOR_REGULAR,
            "unleaded": COLOR_REGULAR,
            "premium": COLOR_PREMIUM,
            "diesel": COLOR_DIESEL,
        }

        sections = []
        legend = []

        for f in fuel_data:
            fuel_name = f.get('fuel_name', '')
            liters = f.get("liters_sold", 0)
            pct = liters / total * 100
            matched_color = DARK_RED
            for key, val in fuel_color_map.items():
                if key in fuel_name.lower():
                    matched_color = val
                    break

            sections.append(fch.PieChartSection(
                value=float(liters),
                title=f"{pct:.0f}%" if pct > 5 else "",
                color=matched_color,
                radius=ring_r
            ))

            legend.append(ft.Row([
                ft.Container(width=10, height=10, bgcolor=matched_color, border_radius=3),
                ft.Text(f"{fuel_name}: {pct:.1f}% ({liters:,.0f}L)", size=11, color="#333")
            ], spacing=5, tight=True))

        pie_chart = fch.PieChart(sections=sections, center_space_radius=hole_r, sections_space=2)

        def fit_to_box(e):
            try:
                w = float(getattr(e, "width", 0) or 0)
                h = float(getattr(e, "height", 0) or 0)
                if w <= 0 or h <= 0:
                    return
                r = max(70, min(w, h) / 2 - 4)
                for sec in sections:
                    sec.radius = r * 0.64
                pie_chart.center_space_radius = r * 0.36
                pie_chart.update()
            except Exception:
                pass

        pie_box = ft.Container(content=pie_chart, expand=True, alignment=ft.Alignment.CENTER)
        try:
            pie_box.on_size_change = fit_to_box
        except Exception:
            pass

        fuel_note = ""
        m_fuel = ((report or {}).get("metrics") or {}).get("fuel") or {}
        if m_fuel.get("best_selling_fuel"):
            fuel_note = f"Top revenue fuel: {m_fuel['best_selling_fuel']}"
            if m_fuel.get("highest_margin_fuel"):
                fuel_note += f"  •  Highest margin: {m_fuel['highest_margin_fuel']}"
        ai = (report or {}).get("ai_insights") or {}
        if ai.get("available"):
            ai_fuel = _pick_relevant_line(
                (ai.get("positive_observations") or []) + (ai.get("notable_trends") or []),
                ("diesel", "regular", "unleaded", "premium", "liter", "fuel"),
            )
            if ai_fuel:
                fuel_note = f"{fuel_note} — {ai_fuel}" if fuel_note else ai_fuel

        insight_box = make_inline_insight(
            fuel_note, icon=ft.Icons.LOCAL_GAS_STATION, accent="#1565C0", bg="#F4F8FD", border="#D6E4F7"
        )

        return ft.Column([
            pie_box,
            ft.Row(
                controls=legend,
                spacing=14,
                wrap=True,
                alignment=ft.MainAxisAlignment.CENTER,
                run_spacing=6,
            ),
            *([insight_box] if insight_box else []),
        ], expand=True, spacing=6)

    def build_oil_bar(top_oils, report=None):
        if isinstance(top_oils, dict):
            top_oils = (
                top_oils.get("top_oils")
                or top_oils.get("oils")
                or top_oils.get("items")
                or top_oils.get("data")
                or []
            )
        if not top_oils:
            return ft.Container(
                content=ft.Text("No lubricant sales found for this period.", size=12, color="#888"),
                padding=20,
                alignment=ft.Alignment.CENTER,
                expand=True,
            )

        def oil_qty(o):
            return float(o.get("quantity_sold") or o.get("total_quantity") or o.get("qty") or 0)

        vals = [oil_qty(o) for o in top_oils]
        max_q = max(max(vals) if vals else 1, 1) * 1.15

        bar_groups = []
        x_labels = []
        y_labels = [
            fch.ChartAxisLabel(
                value=max_q * j / 4,
                label=ft.Text(f"{max_q * j / 4:.0f}", size=10, color="#666"),
            )
            for j in range(5)
        ]

        for idx, o in enumerate(top_oils):
            oil_name = f"{o.get('brand', '')} {o.get('name') or o.get('oil_name') or ''}".strip()
            qty_val = oil_qty(o)
            rod = fch.BarChartRod(
                from_y=0,
                to_y=qty_val,
                width=24,
                color="#2E7D32",
                border_radius=ft.BorderRadius.only(top_left=4, top_right=4),
            )
            try:
                rod.tooltip = f"{oil_name}: {qty_val:.0f} pcs"
            except Exception:
                pass
            bar_groups.append(fch.BarChartGroup(x=idx, rods=[rod]))
            x_labels.append(
                fch.ChartAxisLabel(
                    value=idx,
                    label=ft.Container(
                        padding=ft.Padding.only(top=6),
                        content=ft.Text(
                            oil_name[:14],
                            size=10,
                            color="#444",
                            weight=ft.FontWeight.W_500,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ),
                )
            )

        chart = fch.BarChart(
            groups=bar_groups,
            border=ft.Border.all(1, "#EEEEEE"),
            left_axis=fch.ChartAxis(labels=y_labels, label_size=40),
            bottom_axis=fch.ChartAxis(labels=x_labels, label_size=34),
            horizontal_grid_lines=fch.ChartGridLines(interval=max_q / 4, color="#F0F0F0", width=1),
            max_y=max_q,
            min_y=0,
            expand=True,
        )
        oil_note = ""
        m_oil = ((report or {}).get("metrics") or {}).get("oil") or {}
        if m_oil.get("available"):
            parts = []
            if m_oil.get("highest_margin_product"):
                parts.append(f"Highest margin oil: {m_oil['highest_margin_product']}")
            if m_oil.get("products_without_cost", 0) > 0:
                parts.append(f"{m_oil['products_without_cost']} item(s) missing unit cost in Inventory")
            oil_note = "  •  ".join(parts)
        ai = (report or {}).get("ai_insights") or {}
        if ai.get("available"):
            ai_oil = _pick_relevant_line(
                (ai.get("positive_observations") or []) + (ai.get("areas_of_concern") or []),
                ("oil", "lubricant", "cost set", "unit cost"),
            )
            if ai_oil:
                oil_note = f"{oil_note} — {ai_oil}" if oil_note else ai_oil

        insight_box = make_inline_insight(
            oil_note, icon=ft.Icons.OPACITY, accent="#2E7D32", bg="#F3FAF4", border="#D2EBD5"
        )

        return ft.Column([
            ft.Container(content=chart, padding=ft.Padding.only(top=10, right=8), expand=True),
            *([insight_box] if insight_box else []),
        ], expand=True, spacing=6)

    PERIOD_DAYS = (7, 30, 90)

    def build_period_compare(periods, prod="all", report=None):
        GREEN, BAD = "#2E7D32", "#C62828"
        period_colors = {7: "#64B5F6", 30: "#1976D2", 90: "#0D2F6B"}

        def summary_margin(d, key):
            summ = (periods.get(d) or {}).get("summary") or {}
            return summ.get(key)

        def margin_line(d, key):
            m = summary_margin(d, key)
            txt = f"{d}d: {m:.1f}%" if m is not None else f"{d}d: n/a"
            color = "#888" if m is None else (GREEN if m >= 0 else BAD)
            return ft.Text(txt, size=11, weight=ft.FontWeight.W_600, color=color)

        def cat_card(label, key, icon, icon_color):
            value = ft.Row([margin_line(d, key) for d in PERIOD_DAYS], spacing=10, tight=True)
            return ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(icon, size=14, color=icon_color),
                        ft.Text(label, size=11, color="#555", weight=ft.FontWeight.W_600)
                    ], spacing=5, tight=True),
                    value,
                ], spacing=4, tight=True),
                bgcolor="#FAFAFA",
                border=ft.Border.all(1, "#EAEAEA"),
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                width=245,
            )

        cards = ft.Row(
            controls=[
                cat_card("Fuel Margin", "fuel_margin_percent", ft.Icons.LOCAL_GAS_STATION, "#1565C0"),
                cat_card("Oil Margin", "oil_margin_percent", ft.Icons.OPACITY, "#6A1B9A"),
                cat_card("Overall Margin", "total_margin_percent", ft.Icons.PIE_CHART, DARK_RED),
            ],
            spacing=12,
            scroll=ft.ScrollMode.ADAPTIVE,
        )

        def product_key(kind, i):
            if kind == "fuel":
                return i.get("fuel_id") or i.get("fuel_name"), str(i.get("fuel_name", ""))
            return i.get("oil_id") or f"{i.get('brand', '')} {i.get('name', '')}", f"{i.get('brand', '')} {i.get('name', '')}".strip()

        def make_chart():
            kinds = [prod] if prod in ("fuel", "oil") else ["fuel", "oil"]
            names, lookup = {}, {d: {} for d in PERIOD_DAYS}
            for kind in kinds:
                for d in sorted(PERIOD_DAYS, reverse=True):
                    for i in (periods.get(d) or {}).get(kind) or []:
                        k, nm = product_key(kind, i)
                        names.setdefault((kind, k), nm)
                        lookup[d][(kind, k)] = float(i.get("margin_percent", 0) or 0)
            keys = list(names.keys())
            if not keys:
                return ft.Container(content=ft.Text("No sales in these periods.", size=12, color="#888"), padding=20)

            all_vals = [v for d in PERIOD_DAYS for v in lookup[d].values()] or [0]
            top = max(max(all_vals), 1) * 1.3
            bottom = min(0, min(all_vals)) * 1.25
            span = (top - bottom) or 1
            n = len(keys)
            w = 38

            groups = []
            for idx, k in enumerate(keys):
                rods = []
                for d in PERIOD_DAYS:
                    v = lookup[d].get(k)
                    rod = fch.BarChartRod(
                        from_y=0, to_y=v if v is not None else 0, width=w,
                        color=period_colors[d], border_radius=ft.BorderRadius.only(top_left=3, top_right=3)
                    )
                    try:
                        rod.tooltip = f"{d} days: {v:.1f}%" if v is not None else f"{d} days: no sales"
                    except Exception:
                        pass
                    rods.append(rod)
                group = fch.BarChartGroup(x=idx, rods=rods)
                try:
                    group.bars_space = 5
                except Exception:
                    pass
                groups.append(group)

            x_labels = [
                fch.ChartAxisLabel(value=idx, label=ft.Text(names[k][:18], size=10, color="#444", weight=ft.FontWeight.W_500, text_align=ft.TextAlign.CENTER))
                for idx, k in enumerate(keys)
            ]
            y_labels = [
                fch.ChartAxisLabel(value=bottom + span * j / 4, label=ft.Text(f"{bottom + span * j / 4:.0f}%", size=9, color="#777"))
                for j in range(5)
            ]
            chart = fch.BarChart(
                groups=groups,
                border=ft.Border.all(1, "#EEEEEE"),
                left_axis=fch.ChartAxis(labels=y_labels, label_size=44),
                bottom_axis=fch.ChartAxis(labels=x_labels, label_size=32),
                horizontal_grid_lines=fch.ChartGridLines(interval=span / 4, color="#EEEEEE", width=1),
                min_y=bottom, max_y=top,
                expand=True,
            )
            tip_room = ft.Padding(left=0, top=28, right=0, bottom=0)
            if n <= 5:
                return ft.Container(content=chart, height=340, padding=tip_room)
            return ft.Row(
                controls=[ft.Container(content=chart, width=54 + n * 165, height=340, padding=tip_room)],
                scroll=ft.ScrollMode.AUTO,
            )

        legend = ft.Row(
            controls=[
                ft.Row([ft.Container(width=10, height=10, bgcolor=c, border_radius=2), ft.Text(f"Last {d} days", size=11, color="#444")], spacing=5, tight=True)
                for d, c in period_colors.items()
            ],
            spacing=20,
        )

        margin_note = ""
        ai = (report or {}).get("ai_insights") or {}
        if ai.get("available"):
            recs = ai.get("business_recommendations") or []
            margin_note = _pick_relevant_line(recs, ("margin", "pricing", "mix", "profit")) or (recs[0] if recs else "")
        insight_box = make_inline_insight(
            margin_note, icon=ft.Icons.LIGHTBULB_OUTLINE, accent="#1565C0", bg="#F4F8FD", border="#D6E4F7"
        )

        return ft.Column(controls=[
            cards,
            make_chart(),
            legend,
            *([insight_box] if insight_box else []),
        ], spacing=12)

    def build_sales_trend(trend, prod="all", report=None):
        series = trend.get("series", []) if isinstance(trend, dict) else (trend or [])
        interval = trend.get("interval", "day") if isinstance(trend, dict) else "day"
        if not series:
            return ft.Container(content=ft.Text("No sales recorded for this period.", size=12, color="#777"), padding=20)

        key = prod if prod in ("fuel", "oil") else "total"
        color = {"total": DARK_RED, "fuel": "#1565C0", "oil": "#6A1B9A"}[key]

        n = len(series)
        vals = [float(p.get(key, 0) or 0) for p in series]
        grand = sum(vals)
        best_idx = vals.index(max(vals))

        cards = [
            make_mini_stat(f"Avg per {interval}", ft.Text(f"₱{grand / n:,.0f}", size=13, weight=ft.FontWeight.BOLD, color="#1565C0"), ft.Icons.SHOW_CHART, "#1565C0", width=155),
            make_mini_stat(f"Best {interval}", ft.Text(f"₱{vals[best_idx]:,.0f} ({series[best_idx].get('label', '')})", size=12, weight=ft.FontWeight.BOLD, color="#2E7D32"), ft.Icons.EMOJI_EVENTS, "#2E7D32", width=175),
        ]
        if key == "total":
            fuel_sum = sum(float(p.get("fuel", 0) or 0) for p in series)
            oil_sum = sum(float(p.get("oil", 0) or 0) for p in series)
            both = fuel_sum + oil_sum
            share = f"{fuel_sum / both * 100:.0f}% / {oil_sum / both * 100:.0f}%" if both else "0% / 0%"
            cards.append(make_mini_stat("Fuel / Oil Share", ft.Text(share, size=13, weight=ft.FontWeight.BOLD, color="#4A148C"), ft.Icons.DONUT_SMALL, "#4A148C", width=155))
        stat_cards = ft.Row(controls=cards, spacing=10, wrap=True)

        def money(v):
            return f"₱{v / 1000:.1f}k" if abs(v) >= 1000 else f"₱{v:.0f}"

        top = (max(vals) or 1) * 1.15
        line = fch.LineChartData(
            points=[fch.LineChartDataPoint(i, v) for i, v in enumerate(vals)],
            color=color, stroke_width=3, curved=False,
        )
        if n <= 31:
            try:
                line.point = True
            except Exception:
                pass
        try:
            line.below_line_bgcolor = ft.Colors.with_opacity(0.10, color)
        except Exception:
            pass

        step = max(1, n // 6)
        x_labels = [
            fch.ChartAxisLabel(value=i, label=ft.Text(series[i].get("label", ""), size=9, color="#777"))
            for i in range(0, n, step)
        ]
        y_labels = [
            fch.ChartAxisLabel(value=top * k / 4, label=ft.Text(money(top * k / 4), size=9, color="#777"))
            for k in range(5)
        ]
        chart = fch.LineChart(
            data_series=[line],
            border=ft.Border.all(1, "#EEEEEE"),
            left_axis=fch.ChartAxis(labels=y_labels, label_size=52),
            bottom_axis=fch.ChartAxis(labels=x_labels, label_size=26),
            horizontal_grid_lines=fch.ChartGridLines(interval=top / 4, color="#EEEEEE", width=1),
            min_x=0, max_x=max(n - 1, 1),
            min_y=0, max_y=top,
            expand=True,
        )

        insight_box = None
        ai = (report or {}).get("ai_insights") or {}
        if ai.get("available"):
            summary_note = ai.get("overall_assessment") or ""
            trends = ai.get("notable_trends") or []
            if trends:
                summary_note = f"{summary_note} {trends[0]}".strip()
            insight_box = make_inline_insight(summary_note, icon=ft.Icons.AUTO_AWESOME, accent=DARK_RED)

        return ft.Column(controls=[
            stat_cards,
            ft.Container(content=chart, height=250),
            *([insight_box] if insight_box else []),
        ], spacing=10)

    def build_heatmap_insight(heatmap_data, day_labels, report=None):
        cells = {}
        for d in heatmap_data or []:
            if d:
                cells[(d.get("day"), d.get("hour"))] = d.get("count", 0) or 0
        if sum(cells.values()) <= 0:
            return None

        labels = day_labels or ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

        def day_name(i):
            return labels[i] if isinstance(i, int) and 0 <= i < len(labels) else str(i)

        day_totals = {i: 0 for i in range(len(labels))}
        for (d, _h), c in cells.items():
            day_totals[d] = day_totals.get(d, 0) + c
        (best_day, best_hour), best_cnt = max(cells.items(), key=lambda kv: kv[1])
        busiest = max(day_totals, key=day_totals.get)
        quietest = min(day_totals, key=day_totals.get)

        def tx(n):
            return f"{n} transaction" + ("" if n == 1 else "s")

        text = (
            f"Busiest slot: {day_name(best_day)} {time_text(best_hour)} ({tx(best_cnt)})  •  "
            f"Busiest day: {day_name(busiest)} ({tx(day_totals[busiest])})  •  "
            f"Quietest day: {day_name(quietest)} ({tx(day_totals[quietest])})"
        )

        ai = (report or {}).get("ai_insights") or {}
        if ai.get("available"):
            op_recs = ai.get("operational_recommendations") or []
            demand_rec = _pick_relevant_line(op_recs, ("peak", "hour", "window", "day", "shift", "coverage", "staff")) or (op_recs[0] if op_recs else "")
            if demand_rec:
                text = f"{text}\nAI Shift Insight: {convert_window(demand_rec)}"

        return ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.INSIGHTS, size=16, color=DARK_RED),
                ft.Text(text, size=12, color="#333", expand=True),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor="#FFF8F8", border=ft.Border.all(1, "#F3D6D6"), border_radius=8,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
        )

    def build_heatmap_grid(heatmap_data, day_labels):
        if not heatmap_data:
            return ft.Container(content=ft.Text("Insufficient cluster metrics for data map grid.", size=12, color="#777"), padding=20)

        lookup = {(d.get("day"), d.get("hour")): d.get("count", 0) for d in heatmap_data if d}
        max_c = max(lookup.values()) if lookup else 1
        if max_c == 0:
            max_c = 1

        def color_for(v):
            if v == 0:
                return "#F2F2F2"
            ratio = v / max_c
            if ratio > 0.75:
                return DARK_RED
            if ratio > 0.5:
                return "#C62828"
            if ratio > 0.25:
                return "#EF9A9A"
            return "#FFCDD2"

        GAP, LABEL_W = 3, 46

        header = ft.Row(
            controls=[ft.Container(width=LABEL_W)] + [
                ft.Container(expand=True, content=ft.Text(hour_label(h), size=9, color="#777", text_align=ft.TextAlign.CENTER))
                for h in range(24)
            ],
            spacing=GAP,
        )
        rows = [header]

        clean_days = day_labels or ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for day_idx, label in enumerate(clean_days):
            cells = [ft.Container(
                width=LABEL_W, alignment=ft.Alignment.CENTER_LEFT,
                content=ft.Text(label, size=12, weight=ft.FontWeight.BOLD, color="#333")
            )]
            for hour in range(24):
                cnt = lookup.get((day_idx, hour), 0)
                cells.append(
                    ft.Container(
                        expand=True, bgcolor=color_for(cnt), border_radius=4,
                        tooltip=f"{label} {time_text(hour)} - {cnt} transactions",
                    )
                )
            rows.append(ft.Row(controls=cells, spacing=GAP, expand=True, vertical_alignment=ft.CrossAxisAlignment.STRETCH))

        legend = ft.Row(controls=[
            ft.Text("Low", size=11, color="#777"),
            ft.Container(width=16, height=16, bgcolor="#FFCDD2", border_radius=3),
            ft.Container(width=16, height=16, bgcolor="#EF9A9A", border_radius=3),
            ft.Container(width=16, height=16, bgcolor="#C62828", border_radius=3),
            ft.Container(width=16, height=16, bgcolor=DARK_RED, border_radius=3),
            ft.Text("High", size=11, color="#777"),
        ], spacing=6)

        return ft.Container(
            height=300,
            content=ft.Column(controls=rows + [ft.Container(height=4), legend], spacing=GAP, expand=True),
        )

    def view_individual_performance(name):
        selected_attendant["name"] = name
        detailed_perf_container.visible = True
        detailed_perf_container.content = ft.Row([
            ft.ProgressRing(width=18, height=18, stroke_width=2.5, color=DARK_RED),
            ft.Text(f"Fetching profile metrics for {name}...", size=12, color="#555")
        ], spacing=10)
        page.update()

        try:
            days = int(days_dropdown.value)
            perf = get_attendant_performance(auth, attendant_name=name, days=days)
            summary = perf.get("summary", {})
            f_mix = perf.get("fuel_mix", [])
            fuel_mix_text = ", ".join([f"{f['fuel_name']}: {f['liters']}L" for f in f_mix]) if f_mix else "No fuel mix logs"

            detailed_perf_container.content = ft.Column(controls=[
                ft.Row([
                    ft.Row([
                        ft.Icon(ft.Icons.PERSON_PIN, color=DARK_RED, size=20),
                        ft.Text(f"Attendant Profile: {perf.get('attendant_name')}", size=14, weight=ft.FontWeight.BOLD, color=DARK_RED),
                    ], spacing=6),
                    ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip="Close profile", on_click=lambda _: hide_perf_view())
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text(perf.get("insight", ""), italic=True, size=12, color="#555"),
                ft.Container(height=4),
                ft.Row(controls=[
                    make_mini_stat("Attendant Revenue", ft.Text(f"₱{summary.get('total_revenue', 0):,.2f}", size=14, color=DARK_RED, weight=ft.FontWeight.BOLD), "₱", DARK_RED),
                    make_mini_stat("Total Txns", ft.Text(str(summary.get('total_transactions', 0)), size=14, weight=ft.FontWeight.BOLD), ft.Icons.RECEIPT_LONG, "#666"),
                    make_mini_stat("Fuel Volume", ft.Text(f"{summary.get('fuel', {}).get('liters', 0):,.1f} L", size=14, color="#1565C0", weight=ft.FontWeight.BOLD), ft.Icons.LOCAL_GAS_STATION, "#1565C0"),
                    make_mini_stat("Oil Sold", ft.Text(f"{summary.get('oil', {}).get('quantity', 0)} pcs", size=14, color="#2E7D32", weight=ft.FontWeight.BOLD), ft.Icons.OPACITY, "#2E7D32"),
                ], wrap=True, spacing=10),
                ft.Container(height=4),
                ft.Text(f"Fuel Product Mix: {fuel_mix_text}", size=11, color="#444", weight=ft.FontWeight.W_500)
            ], spacing=6)
        except Exception as e:
            detailed_perf_container.content = ft.Text(f"Error loading attendant profile: {e}", color="red")
        page.update()

    def hide_perf_view():
        detailed_perf_container.visible = False
        selected_attendant["name"] = None
        page.update()

    RANK_COLS = [
        ("Rank", "rank"), ("Attendant", "name"), ("Total Revenue", "revenue"), ("Transactions", "txn"),
        ("Liters Sold", "liters"), ("Oil Qty", "oil"), ("Avg Ticket", "avg"), ("Action", "action"),
    ]

    def visible_rank_cols(prod):
        hidden = {"oil": {"liters"}, "fuel": {"oil"}}.get(prod, set())
        return [c for c in RANK_COLS if c[1] not in hidden]

    def set_rank_columns(prod):
        ranking_table.columns = [
            ft.DataColumn(
                ft.Container(
                    ft.Text(label, weight=ft.FontWeight.BOLD, size=12, color="#444"),
                    alignment=ft.Alignment.CENTER,
                    expand=True,
                )
            )
            for label, _ in visible_rank_cols(prod)
        ]

    def sync_sort_options(prod):
        hide = {"oil": {"liters"}, "fuel": {"oil_pcs"}}.get(prod, set())
        opts = [
            ("revenue", "Revenue"), ("liters", "Liters Sold"), ("transactions", "Transactions"),
            ("oil_pcs", "Oil Pieces"), ("avg_ticket", "Avg Ticket Size")
        ]
        attendant_sort_dropdown.options = [ft.dropdownm2.Option(k, t) for k, t in opts if k not in hide]
        if attendant_sort_dropdown.value in hide:
            attendant_sort_dropdown.value = "revenue"
        try:
            attendant_sort_dropdown.update()
        except Exception:
            pass

    def build_rank_rows(rankings, prod="all"):
        keys = [key for _, key in visible_rank_cols(prod)]
        rows = []
        for idx, r in enumerate(rankings):
            name_str = r.get("attendant_name", "")
            medal = r.get("medal") or ""
            raw_cells = {
                "rank": ft.Text(f"{r.get('rank')} {medal}".strip(), size=12),
                "name": ft.Text(name_str, weight=ft.FontWeight.BOLD, size=12, color="#222"),
                "revenue": ft.Text(f"₱{r.get('total_revenue', 0):,.2f}", size=12),
                "txn": ft.Text(str(r.get('transaction_count', 0)), size=12),
                "liters": ft.Text(f"{r.get('total_liters', 0):,.1f} L", size=12),
                "oil": ft.Text(str(r.get('total_oil_pcs', 0)), size=12),
                "avg": ft.Text(f"₱{r.get('avg_ticket', 0):,.2f}", size=12),
                "action": ft.TextButton(
                    "Inspect",
                    style=ft.ButtonStyle(color=DARK_RED),
                    on_click=lambda e, name=name_str: view_individual_performance(name)
                ),
            }
            rows.append(ft.DataRow(
                color="#FCFCFC" if idx % 2 == 1 else "white",
                cells=[
                    ft.DataCell(ft.Container(raw_cells[k], alignment=ft.Alignment.CENTER, expand=True))
                    for k in keys
                ]
            ))
        return rows

    # ---- Data Application & Loading ----
    def apply_cached_data(data, days, prod):
        try:
            report = data.get("report")
            active_report["data"] = report

            if report and report.get("id") and save_business_report_pdf:
                export_pdf_btn.disabled = False
                gen_at = str(report.get("generated_at", ""))[:16].replace("T", " ")
                report_status_text.value = f"Report #{report['id']} ({gen_at})"
                report_status_text.visible = True
            else:
                export_pdf_btn.disabled = True
                report_status_text.visible = False

            rev = data.get("rev")
            if rev and "combined" in rev:
                rev_text.value = f"₱{rev['combined'].get('revenue', 0):,.0f}"

            uni = data.get("uni")
            if uni and "summary" in uni:
                profit_text.value = f"₱{uni['summary'].get('total_profit', 0):,.0f}"
                margin_text.value = f"{uni['summary'].get('total_margin_percent', 0):.1f}%"

            peak = data.get("peak")
            if peak:
                peak_text.value = convert_window(peak.get("peak_window_3h", "N/A"))

            fuel_m = data.get("fuel_m")
            if fuel_m:
                pie = build_fuel_pie(fuel_m, 385, report=report)
                fuel_pie_container.content = ft.Column(controls=[
                    ft.Text("Fuel Consumption Share", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                    ft.Container(content=pie, expand=True),
                ], spacing=8, expand=True)

            if "top_oils_error" in data:
                oil_bar_container.content = ft.Column(controls=[
                    ft.Text(f"Top Selling Oils - Last {days}d", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                    ft.Container(
                        content=ft.Text(f"Could not load oil sales: {data['top_oils_error']}", size=12, color="red"),
                        padding=20, alignment=ft.Alignment.CENTER, expand=True,
                    ),
                ], spacing=8, expand=True)
            elif "top_oils" in data:
                oil_bar_container.content = ft.Column(controls=[
                    ft.Text(f"Top Selling Oils - Last {days}d", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                    ft.Container(content=build_oil_bar(data.get("top_oils"), report=report), expand=True),
                ], spacing=8, expand=True)

            periods = data.get("periods")
            if periods:
                try:
                    periods_container.content = ft.Column(controls=[
                        ft.Text(f"Profit Margins ({prod.upper()}) - 7 vs 30 vs 90 Days", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                        build_period_compare(periods, prod, report=report),
                    ], spacing=8)
                except Exception as pe:
                    periods_container.content = ft.Text(f"Period comparison unavailable: {pe}", size=12, color="red")

            trend = data.get("trend")
            if trend:
                try:
                    sales_trend_container.content = ft.Column(controls=[
                        ft.Text(f"Sales Trend ({prod.upper()}) - Last {days} Days", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                        build_sales_trend(trend, prod, report=report),
                    ], spacing=8, expand=True)
                except Exception as te:
                    sales_trend_container.content = ft.Text(f"Sales trend unavailable: {te}", size=12, color="red")

            heat = data.get("heat")
            if heat:
                grid = build_heatmap_grid(heat.get("data", []), heat.get("day_labels", []))
                insight = build_heatmap_insight(heat.get("data", []), heat.get("day_labels", []), report=report)
                heatmap_container.content = ft.Column(controls=[
                    ft.Text(f"Demand Heatmap ({heat.get('product_type', '').upper()})", size=14, weight=ft.FontWeight.BOLD, color="#222"),
                    grid,
                    *([insight] if insight else []),
                ], spacing=8)

            rank_data = data.get("rank_data")
            if rank_data:
                set_rank_columns(prod)
                ranking_table.rows = build_rank_rows(rank_data.get("rankings", []), prod)

            # Inline Attendant Insight from report
            att_note = ""
            m_att = ((report or {}).get("metrics") or {}).get("attendants") or {}
            if m_att.get("available") and m_att.get("attendants"):
                top_a = m_att["attendants"][0]
                att_note = (
                    f"{m_att['active_attendants']} active attendant(s)  •  "
                    f"Leader: {top_a['attendant_name']} ({top_a['revenue_share_percent']:.1f}% of station sales)"
                )
            ai = (report or {}).get("ai_insights") or {}
            if ai.get("available"):
                ai_att = _pick_relevant_line(
                    (ai.get("positive_observations") or [])
                    + (ai.get("notable_trends") or [])
                    + (ai.get("operational_recommendations") or []),
                    ("attendant", "staff", "workload", "performer"),
                )
                if ai_att:
                    att_note = f"{att_note} — {ai_att}" if att_note else ai_att
            att_box = make_inline_insight(att_note, icon=ft.Icons.PEOPLE_ALT, accent=DARK_RED)
            if att_box:
                leaderboard_insight_slot.content = att_box
                leaderboard_insight_slot.visible = True
            else:
                leaderboard_insight_slot.visible = False

            safe_ui_refresh(
                rev_text, profit_text, margin_text, peak_text,
                fuel_pie_container, oil_bar_container, periods_container,
                sales_trend_container, heatmap_container, ranking_table,
                report_status_text, export_pdf_btn, leaderboard_insight_slot
            )
        except Exception as ex:
            print(f"[analytics] apply_cached_data error: {ex}")

    def load_data():
        try:
            days = int(days_dropdown.value)
        except Exception:
            days = 30
        prod = product_dropdown.value
        sync_sort_options(prod)
        today_str = date.today().isoformat()
        cache_key = f"{today_str}_{days}_{prod}_{attendant_sort_dropdown.value}"
        report_cache_key = f"{today_str}_report_{days}"
        report_cache = auth.setdefault("report_daily_cache", {})
        report_pending = auth.setdefault("report_pending", {})
        analytics_cache = auth.setdefault("analytics_cache", {})
        cached_result = analytics_cache.get(cache_key)

        if cached_result:
            apply_cached_data(cached_result, days, prod)

        def bg():
            time.sleep(0.1)
            attendant_sort = attendant_sort_dropdown.value

            cached_report = report_cache.get(report_cache_key)

            with ThreadPoolExecutor(max_workers=11) as ex:
                f_rev = ex.submit(get_revenue_summary, auth, days=days)
                f_uni = ex.submit(get_unified_profit_margins, auth, days=days)
                f_peak = ex.submit(get_peak_hours, auth, days=days, product_type=prod)
                f_fuel = ex.submit(get_fuel_profit_margins, auth, days=days)
                f_oils = ex.submit(get_top_oils, auth, days=days, limit=5) if get_top_oils else None
                f_trend = ex.submit(get_sales_trend, auth, days=days) if get_sales_trend else None
                f_periods = {d: (f_uni if d == days else ex.submit(get_unified_profit_margins, auth, days=d)) for d in (7, 30, 90)}
                f_heat = ex.submit(get_heatmap, auth, days=days, product_type=prod)
                f_rank = ex.submit(
                    get_attendant_rankings, auth, days=days, product_type=prod,
                    sort_by=attendant_sort, limit=15, include_breakdown=False
                )

                # Reuse an in-progress request so quick filter changes don't save duplicate reports
                f_report = None if cached_report else report_pending.get(report_cache_key)
                if not cached_report and f_report is None:
                    end = date.today()
                    start = end - timedelta(days=days - 1)
                    period_type = {7: "weekly", 30: "monthly"}.get(days, "custom")
                    f_report = ex.submit(
                        generate_business_report, auth, period_type, start.isoformat(), end.isoformat(),
                        rolling_days=days if period_type == "custom" else None,
                    )
                    report_pending[report_cache_key] = f_report

                fresh_data = {}
                for key_name, fut in [("rev", f_rev), ("uni", f_uni), ("peak", f_peak), ("fuel_m", f_fuel), ("heat", f_heat), ("rank_data", f_rank)]:
                    try:
                        fresh_data[key_name] = fut.result()
                    except Exception as e:
                        print(f"[analytics] {key_name}: {e}")

                if f_oils:
                    try:
                        fresh_data["top_oils"] = f_oils.result()
                    except Exception as e:
                        print(f"[analytics] top oils: {e}")
                        fresh_data["top_oils_error"] = str(e)
                elif "oil" in (fresh_data.get("uni") or {}):
                    fresh_data["top_oils"] = sorted(
                        fresh_data["uni"].get("oil") or [],
                        key=lambda o: float(o.get("quantity_sold") or o.get("total_quantity") or o.get("qty") or 0),
                        reverse=True,
                    )[:5]
                else:
                    fresh_data["top_oils"] = []

                period_data = {}
                for d, fut in f_periods.items():
                    try:
                        period_data[d] = fut.result()
                    except Exception as e:
                        print(f"[analytics] margins {d}d: {e}")
                if period_data:
                    fresh_data["periods"] = period_data

                if f_trend:
                    try:
                        fresh_data["trend"] = f_trend.result()
                    except Exception as e:
                        print(f"[analytics] sales trend: {e}")
                        fresh_data["trend_error"] = str(e)
                else:
                    fresh_data["trend_error"] = "get_sales_trend is missing from pages/api_client.py"

                if cached_report:
                    fresh_data["report"] = cached_report

                analytics_cache[cache_key] = fresh_data
                apply_cached_data(fresh_data, days, prod)
                if selected_attendant["name"]:
                    view_individual_performance(selected_attendant["name"])

                # The AI report can be slow, so the charts above are shown first
                if f_report:
                    report_status_text.value = "Generating report..."
                    report_status_text.visible = True
                    safe_ui_refresh(report_status_text)
                    try:
                        rep = f_report.result()
                        report_cache[report_cache_key] = rep
                        report_pending.pop(report_cache_key, None)
                        if history_state["open"]:
                            load_report_history()
                        fresh_data["report"] = rep
                        if str(days_dropdown.value) == str(days) and product_dropdown.value == prod:
                            apply_cached_data(fresh_data, days, prod)
                    except Exception as e:
                        print(f"[analytics] business report: {e}")
                        report_pending.pop(report_cache_key, None)
                        report_status_text.value = f"Report unavailable: {str(e)[:80]}"
                        safe_ui_refresh(report_status_text)

        page.run_thread(bg)

    def refresh_rankings_only():
        def bg():
            try:
                prod = product_dropdown.value
                rank_data = get_attendant_rankings(
                    auth,
                    days=int(days_dropdown.value),
                    product_type=prod,
                    sort_by=attendant_sort_dropdown.value,
                    limit=15,
                    include_breakdown=False,
                )
                set_rank_columns(prod)
                ranking_table.rows = build_rank_rows(rank_data.get("rankings", []), prod)
                safe_ui_refresh(ranking_table)
            except Exception as e:
                print(f"[analytics] rankings refresh: {e}")
        page.run_thread(bg)

    days_dropdown.on_change = lambda e: load_data()
    product_dropdown.on_change = lambda e: load_data()
    attendant_sort_dropdown.on_change = lambda e: refresh_rankings_only()

    def go_dashboard(e):
        from pages.admin_dashboard import dashboard_page
        page.controls.clear()
        page.add(dashboard_page(page, auth))
        page.update()

    def go_logout(e):
        auth.clear()
        page.controls.clear()
        try:
            from admin import build_login_view
            page.add(build_login_view(page, auth))
        except Exception:
            page.add(ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=ft.Text("Logged out securely.")))
        page.update()

    header = ft.Container(
        content=ft.Row([
            ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color=TEXT_WHITE, on_click=go_dashboard),
            ft.Text("Analytics Dashboard", color=TEXT_WHITE, size=22, weight=ft.FontWeight.BOLD),
            ft.Row([
                ft.Text("U-Fuel", color=TEXT_WHITE, size=18, weight=ft.FontWeight.BOLD),
                ft.Container(width=42, height=42, bgcolor=TEXT_WHITE, border_radius=20, clip_behavior=ft.ClipBehavior.HARD_EDGE, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN, border_radius=20)),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=18, horizontal=24),
    )

    footer = ft.Container(
        content=ft.Row([
            ft.Container(content=ft.Row([ft.Icon(ft.Icons.LOGOUT, color=TEXT_WHITE, size=16), ft.Text("LOGOUT", color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=6), bgcolor="#6B6B6B", border_radius=6, padding=ft.Padding.symmetric(vertical=8, horizontal=14), ink=True, on_click=go_logout),
            ft.Text("GAStoKITA", color=TEXT_WHITE, size=12, weight=ft.FontWeight.W_500),
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, color=TEXT_WHITE, size=18), ft.Text(auth.get("name", "ADMIN"), color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=4),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    mid_charts_row = ft.Row(
        controls=[fuel_pie_container, oil_bar_container],
        spacing=12,
        height=385,
        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
    )

    sec_top       = ft.Column([control_toolbar, history_panel, summary_row], spacing=14, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    sec_board     = ft.Column([leaderboard_container, detailed_perf_container], spacing=12)
    sec_trend     = ft.Column([sales_trend_container])
    sec_mid_pair  = ft.Column([mid_charts_row])
    sec_margins   = ft.Column([periods_container])
    sec_heat      = ft.Column([heatmap_container])

    main_col = ft.Column(
        controls=[
            sec_top,
            sec_board,
            sec_trend,
            sec_mid_pair,
            sec_margins,
            sec_heat,
        ],
        spacing=14,
        scroll=ft.ScrollMode.AUTO,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        expand=True,
    )

    content = ft.Container(
        content=main_col,
        padding=ft.Padding.only(left=22, top=12, right=22, bottom=12),
        expand=True,
    )

    load_data()
    return ft.Column(controls=[header, content, footer], spacing=0, expand=True)