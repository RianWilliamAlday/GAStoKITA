import flet as ft
import time
from datetime import datetime, date, timedelta
from pages.sidebar import Sidebar
from pages.c_api_client import (
    get_attendance_logs,
    get_attendance_summary,
)

RED = "#8B0000"
DARK_RED = "#8B0000"
NAVY_COLOR = "#0F3057"
GREEN_COLOR = "#118C4F"
LIGHT_GRAY = "#F5F5F5"

STALE_SHIFT_HOURS = 16

def is_stale_shift(r: dict) -> bool:
    if r.get("clock_out") is not None:
        return False
    try:
        started = datetime.fromisoformat(str(r["clock_in"]))
    except Exception:
        return False
    return (datetime.now() - started).total_seconds() > STALE_SHIFT_HOURS * 3600

def shift_source(r: dict) -> str:
    return "QR" if "QR clock-in" in (r.get("notes") or "") else "Manual"

def build_attendance_page(page: ft.Page, auth: dict = None):
    auth = auth or {}
    page.title = "Employee Attendance"
    page.bgcolor = LIGHT_GRAY
    page.padding = 0

    sidebar = Sidebar(page, auth, active="attendance")

    cache = auth.get("attendance_cache", {})
    records_list = cache.get("logs", [])
    summary_cache = cache.get("summary", {})

    def show_snack(msg: str, bgcolor: str = GREEN_COLOR):
        snack = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=bgcolor, open=True)
        page.overlay.append(snack)
        page.update()

    def is_mounted(control):
        try:
            return control.page is not None
        except Exception:
            return False

    def safe_refresh(*controls):
        for c in controls:
            if is_mounted(c):
                try:
                    c.update()
                except Exception:
                    pass

    active_now_text = ft.Text(str(summary_cache.get("currently_active_count", 0)), size=22, weight=ft.FontWeight.BOLD, color=GREEN_COLOR)
    today_count_text = ft.Text(str(summary_cache.get("total_present", 0)), size=22, weight=ft.FontWeight.BOLD, color=NAVY_COLOR)
    total_hours_text = ft.Text(f"{float(summary_cache.get('total_hours_logged', 0.0)):.1f} hrs", size=22, weight=ft.FontWeight.BOLD, color=DARK_RED)

    def make_stat_card(label, text_control, icon, icon_color):
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row([ft.Text(label, size=12, color="#555555"), ft.Icon(icon, size=18, color=icon_color)], spacing=6),
                    text_control
                ],
                spacing=6, tight=True
            ),
            bgcolor="white",
            border_radius=8,
            padding=ft.Padding.symmetric(horizontal=18, vertical=14),
            width=200,
            shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        )

    cols = ["Attendant", "Clock In", "Clock Out", "Duration", "Status", "Source", "Notes"]
    col_widths = [160, 160, 160, 90, 110, 80, 320]

    def header_cell(text, width):
        return ft.Container(
            content=ft.Text(text, size=12, color="#555555", weight=ft.FontWeight.W_600),
            width=width, padding=ft.Padding.symmetric(horizontal=8, vertical=10)
        )

    def data_cell(text, width, bold=False, color="#111111"):
        return ft.Container(
            content=ft.Text(text, size=12, color=color, weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL, overflow=ft.TextOverflow.ELLIPSIS),
            width=width, padding=ft.Padding.symmetric(horizontal=8, vertical=10)
        )

    table_header = ft.Container(
        content=ft.Row(controls=[header_cell(col, col_widths[i]) for i, col in enumerate(cols)], spacing=0),
        border=ft.Border.only(bottom=ft.BorderSide(1, "#E0E0E0")),
        bgcolor="#FAFAFA"
    )

    def build_attendance_rows(logs):
        rows = []
        for i, r in enumerate(logs):
            try:
                in_dt = datetime.fromisoformat(str(r["clock_in"])).strftime("%b %d, %Y, %I:%M:%S %p")
            except Exception:
                in_dt = str(r.get("clock_in") or "--")

            try:
                out_dt = datetime.fromisoformat(str(r["clock_out"])).strftime("%b %d, %Y, %I:%M:%S %p") if r.get("clock_out") else "--"
            except Exception:
                out_dt = str(r["clock_out"]) if r.get("clock_out") else "--"

            is_active = r.get("is_active_shift", r.get("clock_out") is None)
            stale = is_active and is_stale_shift(r)
            badge_bg = "#E65100" if stale else (GREEN_COLOR if is_active else "#666666")
            badge_text = "Not Closed" if stale else ("On Duty" if is_active else "Finished")

            src = shift_source(r)
            source_chip = ft.Container(
                content=ft.Text(src, size=11, color="white", weight=ft.FontWeight.BOLD),
                bgcolor=NAVY_COLOR if src == "QR" else "#888888", border_radius=6,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4)
            )

            status_badge = ft.Container(
                content=ft.Text(badge_text, size=11, color="white", weight=ft.FontWeight.BOLD),
                bgcolor=badge_bg, border_radius=12,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4)
            )

            dur = float(r.get("hours_worked") or 0.0)
            dur_str = f"{dur:.2f} hrs" if not is_active else "--"

            row = ft.Container(
                content=ft.Row(controls=[
                    data_cell(r.get("attendant_name", "Unknown"), col_widths[0], bold=True),
                    data_cell(in_dt, col_widths[1]),
                    data_cell(out_dt, col_widths[2]),
                    data_cell(dur_str, col_widths[3]),
                    ft.Container(content=status_badge, width=col_widths[4], padding=ft.Padding.symmetric(horizontal=8, vertical=8)),
                    ft.Container(content=source_chip, width=col_widths[5], padding=ft.Padding.symmetric(horizontal=8, vertical=8)),
                    data_cell(r.get("notes") or "-", col_widths[6], color="#555555"),
                ], spacing=0),
                bgcolor="#FAFAFA" if i % 2 == 0 else "white",
                border=ft.Border.only(bottom=ft.BorderSide(1, "#F0F0F0")),
            )
            rows.append(row)

        if not rows:
            rows = [ft.Container(padding=20, content=ft.Text("No attendance logs found.", size=13, color="#888888"))]
        return rows

    initial_rows = [table_header]
    if records_list:
        initial_rows.extend(build_attendance_rows(records_list))
    else:
        initial_rows.append(ft.Container(padding=20, content=ft.Row([ft.ProgressRing(width=16, height=16, color=DARK_RED), ft.Text("Loading attendance logs...", size=13, color="#777777")], spacing=10)))

    table_container = ft.Column(controls=initial_rows, spacing=0)

    all_logs = {"data": records_list}

    def parse_date(s):
        try:
            return date.fromisoformat(s.strip()) if s and s.strip() else None
        except ValueError:
            return None

    def is_log_active(r):
        return r.get("is_active_shift", r.get("clock_out") is None)

    def apply_filters(logs):
        sd, ed = parse_date(from_date.value), parse_date(to_date.value)
        out = []
        for r in logs:
            if attendant_filter.value != "all" and r.get("attendant_name") != attendant_filter.value:
                continue
            active = is_log_active(r)
            if status_filter.value == "active" and not active:
                continue
            if status_filter.value == "finished" and active:
                continue
            try:
                d = datetime.fromisoformat(str(r["clock_in"])).date()
            except Exception:
                d = None
            if (sd or ed) and d is None:
                continue
            if sd and d < sd:
                continue
            if ed and d > ed:
                continue
            out.append(r)
        return out

    def render_filtered():
        filtered = apply_filters(all_logs["data"])
        active_now_text.value = str(sum(1 for r in filtered if is_log_active(r) and not is_stale_shift(r)))
        today_count_text.value = str(len(filtered))
        hours = sum(float(r.get("hours_worked") or 0.0) for r in filtered if r.get("clock_out") is not None)
        total_hours_text.value = f"{hours:.1f} hrs"
        table_container.controls = [table_header] + build_attendance_rows(filtered)
        safe_refresh(active_now_text, today_count_text, total_hours_text, table_container)

    def refresh_attendant_options(logs):
        names = sorted({r.get("attendant_name") for r in logs if r.get("attendant_name")})
        current = attendant_filter.value
        attendant_filter.options = [ft.dropdownm2.Option("all", "All Attendants")] + [ft.dropdownm2.Option(n, n) for n in names]
        if current not in ["all"] + names:
            attendant_filter.value = "all"
        safe_refresh(attendant_filter)

    def on_filter_change(e=None):
        render_filtered()

    def handle_from_date_change(e):
        if from_datepicker.value:
            val = from_datepicker.value
            from_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_filter.value = "all"
            safe_refresh(period_filter, from_date)
            render_filtered()

    def handle_to_date_change(e):
        if to_datepicker.value:
            val = to_datepicker.value
            to_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_filter.value = "all"
            safe_refresh(period_filter, to_date)
            render_filtered()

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
        period_filter.value = "all"
        safe_refresh(period_filter, from_date)
        render_filtered()

    def clear_to_date(e):
        to_date.value = ""
        to_datepicker.value = None
        period_filter.value = "all"
        safe_refresh(period_filter, to_date)
        render_filtered()

    def handle_period_change(e):
        today = date.today()
        v = period_filter.value
        if v == "daily":
            from_date.value = to_date.value = today.strftime("%Y-%m-%d")
        elif v == "weekly":
            from_date.value = (today - timedelta(days=6)).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif v == "monthly":
            from_date.value = today.replace(day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif v == "yearly":
            from_date.value = today.replace(month=1, day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        else:
            from_date.value = to_date.value = ""
            from_datepicker.value = None
            to_datepicker.value = None
        safe_refresh(from_date, to_date)
        render_filtered()

    def reset_filters(e):
        attendant_filter.value = "all"
        status_filter.value = "all"
        period_filter.value = "all"
        from_date.value = to_date.value = ""
        from_datepicker.value = None
        to_datepicker.value = None
        safe_refresh(attendant_filter, status_filter, period_filter, from_date, to_date)
        render_filtered()

    attendant_filter = ft.DropdownM2(
        label="Attendant", value="all", filled=True, fill_color="white", border_radius=6,
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=180,
        options=[ft.dropdownm2.Option("all", "All Attendants")], on_change=on_filter_change
    )
    status_filter = ft.DropdownM2(
        label="Status", value="all", filled=True, fill_color="white", border_radius=6,
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=130,
        options=[
            ft.dropdownm2.Option("all", "All"),
            ft.dropdownm2.Option("active", "On Duty"),
            ft.dropdownm2.Option("finished", "Finished"),
        ],
        on_change=on_filter_change
    )
    period_filter = ft.DropdownM2(
        label="Period", value="all", filled=True, fill_color="white", border_radius=6,
        border_color="#CCCCCC", focused_border_color=DARK_RED, width=130,
        options=[
            ft.dropdownm2.Option("all", "All"),
            ft.dropdownm2.Option("daily", "Daily"),
            ft.dropdownm2.Option("weekly", "Weekly"),
            ft.dropdownm2.Option("monthly", "Monthly"),
            ft.dropdownm2.Option("yearly", "Yearly"),
        ],
        on_change=handle_period_change
    )
    from_date = ft.TextField(
        label="From Date", hint_text="Select date", read_only=True, filled=True, fill_color="white",
        border_radius=6, border_color="#CCCCCC", focused_border_color=DARK_RED, width=170,
        text_style=ft.TextStyle(size=13),
        suffix=ft.Row(controls=[
            ft.IconButton(icon=ft.Icons.CLEAR, icon_size=16, icon_color="#888888", on_click=clear_from_date, tooltip="Clear From Date"),
            ft.IconButton(icon=ft.Icons.CALENDAR_MONTH, icon_size=18, icon_color=DARK_RED, on_click=open_from_picker, tooltip="Select From Date"),
        ], tight=True, spacing=0),
        on_click=open_from_picker
    )
    to_date = ft.TextField(
        label="To Date", hint_text="Select date", read_only=True, filled=True, fill_color="white",
        border_radius=6, border_color="#CCCCCC", focused_border_color=DARK_RED, width=170,
        text_style=ft.TextStyle(size=13),
        suffix=ft.Row(controls=[
            ft.IconButton(icon=ft.Icons.CLEAR, icon_size=16, icon_color="#888888", on_click=clear_to_date, tooltip="Clear To Date"),
            ft.IconButton(icon=ft.Icons.CALENDAR_MONTH, icon_size=18, icon_color=DARK_RED, on_click=open_to_picker, tooltip="Select To Date"),
        ], tight=True, spacing=0),
        on_click=open_to_picker
    )
    reset_btn = ft.TextButton("Reset", icon=ft.Icons.RESTART_ALT, on_click=reset_filters)

    refresh_attendant_options(records_list)

    filters_section = ft.Container(
        content=ft.Column(controls=[
            ft.Text("Filters", size=14, weight=ft.FontWeight.BOLD, color="#222222"),
            ft.Container(height=8),
            ft.Row(controls=[attendant_filter, status_filter, period_filter, from_date, to_date, reset_btn], spacing=12, wrap=True),
        ], spacing=0, tight=True),
        bgcolor="white", border_radius=8,
        padding=ft.Padding.symmetric(horizontal=20, vertical=16),
        shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
    )

    def load_data(silent=True):
        def bg_fetch():
            time.sleep(0.1)
            try:
                logs = get_attendance_logs(auth) or []
                summary = get_attendance_summary(auth) or {}

                auth["attendance_cache"] = {"logs": logs, "summary": summary}

                all_logs["data"] = logs
                refresh_attendant_options(logs)
                render_filtered()
            except Exception as ex:
                print(f"[API ERROR] load_data: {ex}")
                if not auth.get("attendance_cache"):
                    table_container.controls = [
                        table_header,
                        ft.Container(padding=20, content=ft.Text(f"Failed to load logs: {ex}", size=13, color=RED))
                    ]
                    safe_refresh(table_container)

        page.run_thread(bg_fetch)

    summary_row = ft.Row(controls=[
        make_stat_card("Active Now", active_now_text, ft.Icons.PERSON_PIN, GREEN_COLOR),
        make_stat_card("Shifts Shown", today_count_text, ft.Icons.CALENDAR_TODAY, NAVY_COLOR),
        make_stat_card("Total Hours", total_hours_text, ft.Icons.TIMER, DARK_RED),
    ], spacing=16)

    table_section = ft.Container(
        content=table_container, bgcolor="white", border_radius=8,
        shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )

    content = ft.Container(
        content=ft.Column(
            controls=[
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.QR_CODE_2, size=20, color=NAVY_COLOR),
                        ft.Text("Attendants clock themselves in and out by scanning the station QR code. "
                                "This page is a record only. A shift marked Not Closed is closed by the admin.",
                                size=12, color="#444444", expand=True),
                    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    bgcolor="#E8F0FA", border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                ),
                ft.Container(height=12),
                summary_row,
                ft.Container(height=16),
                filters_section,
                ft.Container(height=16),
                table_section
            ],
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
        ),
        padding=ft.Padding.all(24), expand=True
    )

    header = ft.Container(
        bgcolor=RED, height=100, padding=20,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(spacing=10, controls=[
                    sidebar.menu_button(),
                    ft.Text("Attendance", size=28, weight=ft.FontWeight.BOLD, color="white")
                ]),
                ft.Row(spacing=15, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                    ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"),
                    ft.Container(width=70, height=70, bgcolor="white", border_radius=12,
                        content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN))
                ])
            ]))

    footer = ft.Container(
        height=80,
        bgcolor=RED,
        padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    load_data(silent=True)

    return sidebar.wrap(ft.Column(controls=[header, content, footer], spacing=0, expand=True))