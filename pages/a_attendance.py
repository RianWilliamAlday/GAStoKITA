import flet as ft
import time
from datetime import datetime, date, timedelta
from pages.api_client import (
    get_admin_attendance_overview,
    clock_out_attendant,
)

STALE_SHIFT_HOURS = 16

def _is_stale(r: dict) -> bool:
    try:
        return (datetime.now() - datetime.fromisoformat(str(r["clock_in"]))).total_seconds() > STALE_SHIFT_HOURS * 3600
    except Exception:
        return False

RED = "#A61E22"
DARK_RED = "#8B0000"
NAVY_COLOR = "#0F3057"
GREEN_COLOR = "#118C4F"
LIGHT_GRAY = "#F5F5F5"
TEXT_WHITE = "#FFFFFF"

def parse_user_datetime(time_str: str) -> str:
    if not time_str or not time_str.strip():
        return None

    clean = time_str.strip()
    
    formats = [
        "%Y-%m-%d %I:%M:%S %p",
        "%Y-%m-%d %I:%M %p",
        "%Y-%m-%d %I:%M:%S%p",
        "%Y-%m-%d %I:%M%p",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(clean, fmt)
            return dt.isoformat()
        except ValueError:
            continue

    raise ValueError("Invalid format. Use YYYY-MM-DD HH:MM:SS AM/PM (e.g., 2026-10-25 06:52:00 AM)")

def format_role_badge_label(raw_type: str) -> str:
    if not raw_type:
        return "Cashier"

    val = str(raw_type).strip().lower()

    if "attendant" in val:
        return "Attendant"
    elif "admin" in val:
        return "Admin"
    elif "manager" in val:
        return "Manager"
    elif "employee" in val or "cashier" in val or "user" in val:
        return "Cashier"

    return raw_type.capitalize()

def combine_datetime(raw_date, raw_clock):
    raw_date = (raw_date or "").strip()
    raw_clock = (raw_clock or "").strip()
    if not raw_date and not raw_clock:
        return None
    if not raw_clock:
        raise ValueError("Please enter a time.")
    try:
        return parse_user_datetime(f"{raw_date or date.today().isoformat()} {raw_clock}")
    except ValueError:
        raise ValueError("Invalid date or time. Use YYYY-MM-DD and HH:MM:SS AM/PM (e.g., 2026-10-26 06:52:00 AM)")

def build_admin_attendance_page(page: ft.Page, auth: dict = None):
    auth = auth or {}
    page.title = "Employee Attendance"
    page.bgcolor = LIGHT_GRAY
    page.padding = 0

    logs_cache = []
    filter_mode = {"type": "all"}

    ALL_EMP, ST_ALL, ST_ACTIVE, ST_DONE = "All Employees", "All", "Active Shift", "Logged Out"
    def parse_date(s):
        try:
            return date.fromisoformat(s.strip()) if s and s.strip() else None
        except ValueError:
            return None

    def apply_filters(logs, with_type=True):
        sd, ed = parse_date(from_date.value), parse_date(to_date.value)
        out = []
        for r in logs:
            if with_type:
                if filter_mode["type"] == "attendant" and r["type"] != "Attendant":
                    continue
                if filter_mode["type"] == "user" and "User" not in r["type"]:
                    continue
            if name_filter.value != ALL_EMP and r.get("name") != name_filter.value:
                continue
            active = r.get("is_active", False)
            if status_filter.value == ST_ACTIVE and not active:
                continue
            if status_filter.value == ST_DONE and active:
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

    def refresh_name_options(logs):
        names = sorted({r.get("name") for r in logs if r.get("name")})
        current = name_filter.value
        name_filter.options = [ft.dropdownm2.Option(key=ALL_EMP, text=ALL_EMP)] + [ft.dropdownm2.Option(key=n, text=n) for n in names]
        if current not in [ALL_EMP] + names:
            name_filter.value = ALL_EMP
        try:
            name_filter.update()
        except Exception:
            pass

    def on_filter_change(e=None):
        render_rows()

    def handle_from_date_change(e):
        if from_datepicker.value:
            val = from_datepicker.value
            from_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_filter.value = "All"
            render_rows()

    def handle_to_date_change(e):
        if to_datepicker.value:
            val = to_datepicker.value
            to_date.value = val.strftime("%Y-%m-%d") if isinstance(val, (datetime, date)) else str(val)[:10]
            period_filter.value = "All"
            render_rows()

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
        period_filter.value = "All"
        render_rows()

    def clear_to_date(e):
        to_date.value = ""
        to_datepicker.value = None
        period_filter.value = "All"
        render_rows()

    def handle_period_change(e):
        today = date.today()
        v = period_filter.value
        if v == "Daily":
            from_date.value = to_date.value = today.strftime("%Y-%m-%d")
        elif v == "Weekly":
            from_date.value = (today - timedelta(days=6)).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif v == "Monthly":
            from_date.value = today.replace(day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        elif v == "Yearly":
            from_date.value = today.replace(month=1, day=1).strftime("%Y-%m-%d")
            to_date.value = today.strftime("%Y-%m-%d")
        else:
            from_date.value = to_date.value = ""
            from_datepicker.value = None
            to_datepicker.value = None
        render_rows()

    def reset_filters(e):
        name_filter.value = ALL_EMP
        status_filter.value = ST_ALL
        period_filter.value = "All"
        from_date.value = to_date.value = ""
        from_datepicker.value = None
        to_datepicker.value = None
        render_rows()

    def dd_style():
        return dict(filled=True, fill_color="white", border_radius=6, border_color="#CCCCCC",
                    focused_border_color=DARK_RED, text_size=13)

    name_filter = ft.DropdownM2(
        label="Employee", value=ALL_EMP, width=200,
        options=[ft.dropdownm2.Option(key=ALL_EMP, text=ALL_EMP)],
        on_change=on_filter_change, **dd_style()
    )
    status_filter = ft.DropdownM2(
        label="Status", value=ST_ALL, width=150,
        options=[ft.dropdownm2.Option(key=k, text=k) for k in (ST_ALL, ST_ACTIVE, ST_DONE)],
        on_change=on_filter_change, **dd_style()
    )
    period_filter = ft.DropdownM2(
        label="Period", value="All", width=140,
        options=[ft.dropdownm2.Option(key=k, text=k) for k in ("All", "Daily", "Weekly", "Monthly", "Yearly")],
        on_change=handle_period_change, **dd_style()
    )

    def date_icons(on_clear, on_open, tip):
        return ft.Row(controls=[
            ft.IconButton(icon=ft.Icons.CLEAR, icon_size=15, icon_color="#888888", width=30, height=30,
                          on_click=on_clear, tooltip=f"Clear {tip}"),
            ft.IconButton(icon=ft.Icons.CALENDAR_MONTH, icon_size=18, icon_color=DARK_RED, width=34, height=34,
                          on_click=on_open, tooltip=f"Select {tip}"),
        ], tight=True, spacing=0)

    def date_field(label, on_clear, on_open):
        return ft.TextField(
            label=label, hint_text="Select date", read_only=True, filled=True, fill_color="white",
            border_radius=6, border_color="#CCCCCC", focused_border_color=DARK_RED, width=190,
            text_size=13, content_padding=ft.Padding.only(left=12, right=4, top=12, bottom=12),
            suffix_icon=date_icons(on_clear, on_open, label), on_click=on_open
        )

    from_date = date_field("From Date", clear_from_date, open_from_picker)
    to_date = date_field("To Date", clear_to_date, open_to_picker)
    reset_btn = ft.TextButton("Reset", icon=ft.Icons.RESTART_ALT, on_click=reset_filters)

    filters_section = ft.Container(
        content=ft.Column(controls=[
            ft.Text("Filters", size=14, weight=ft.FontWeight.BOLD, color="#222222"),
            ft.Container(height=8),
            ft.Row(controls=[name_filter, status_filter, period_filter, from_date, to_date, reset_btn], spacing=12, run_spacing=12, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=0, tight=True),
        bgcolor="white", border_radius=8,
        padding=ft.Padding.symmetric(horizontal=20, vertical=16),
        shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
    )

    def show_snack(msg: str, bgcolor: str = GREEN_COLOR):
        snack = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=bgcolor, open=True)
        page.overlay.append(snack)
        try:
            page.update()
        except Exception:
            pass

    att_active_text = ft.Text("0", size=20, weight=ft.FontWeight.BOLD, color=GREEN_COLOR)
    usr_active_text = ft.Text("0", size=20, weight=ft.FontWeight.BOLD, color=NAVY_COLOR)
    combined_active_text = ft.Text("0", size=20, weight=ft.FontWeight.BOLD, color=DARK_RED)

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

    def make_stat_card(label, text_control, icon, icon_color):
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row([ft.Text(label, size=12, color="#555555"), ft.Icon(icon, size=18, color=icon_color)], spacing=6),
                    text_control
                ], spacing=6, tight=True
            ),
            bgcolor="white", border_radius=8,
            padding=ft.Padding.symmetric(horizontal=18, vertical=14),
            width=210, shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        )

    cols = ["Role", "Name / Account", "Clock In", "Clock Out", "Duration", "Status", "Notes", "Action"]
    col_widths = [120, 170, 150, 150, 90, 110, None, 120]

    def header_cell(text, width):
        return ft.Container(
            content=ft.Text(text, size=12, color="#555555", weight=ft.FontWeight.W_600),
            width=width, expand=(width is None), padding=ft.Padding.symmetric(horizontal=8, vertical=10)
        )

    def data_cell(text, width, bold=False, color="#111111"):
        return ft.Container(
            content=ft.Text(text, size=12, color=color, weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL, overflow=ft.TextOverflow.ELLIPSIS),
            width=width, expand=(width is None), padding=ft.Padding.symmetric(horizontal=8, vertical=12)
        )

    table_header = ft.Container(
        content=ft.Row(controls=[header_cell(col, col_widths[i]) for i, col in enumerate(cols)], spacing=0),
        border=ft.Border.only(bottom=ft.BorderSide(1, "#E0E0E0")),
        bgcolor="#FAFAFA"
    )

    table_container = ft.Column(controls=[table_header], spacing=0)

    clockout_name_field = ft.TextField(
        label="Employee / Account", read_only=True, filled=True, fill_color="#F0F0F0", border_radius=6, width=380
    )
    clockout_date_field = ft.TextField(
        label="Date", hint_text="YYYY-MM-DD",
        filled=True, fill_color="white", border_radius=6, border_color="#CCCCCC",
        focused_border_color=DARK_RED, width=185, text_style=ft.TextStyle(size=13)
    )
    clockout_time_field = ft.TextField(
        label="Time", hint_text="HH:MM:SS AM/PM",
        filled=True, fill_color="white", border_radius=6, border_color="#CCCCCC",
        focused_border_color=DARK_RED, width=185, text_style=ft.TextStyle(size=13)
    )
    clockout_datetime_row = ft.Row([clockout_date_field, clockout_time_field], spacing=10)
    clockout_notes_field = ft.TextField(
        label="Clock-out / Admin Notes", hint_text="e.g. Shift ended by Admin",
        filled=True, fill_color="white", border_radius=6, border_color="#CCCCCC",
        focused_border_color=DARK_RED, width=380, multiline=True, min_lines=2, max_lines=3,
        text_style=ft.TextStyle(size=13)
    )

    active_clockout_target = {"id": None, "type": "", "name": "", "attendance_id": None}

    def open_clockout_dialog_for(target_id: int, target_type: str, target_name: str, attendance_id=None, clock_in_iso=None):
        active_clockout_target["id"] = target_id
        active_clockout_target["type"] = target_type
        active_clockout_target["name"] = target_name
        active_clockout_target["attendance_id"] = attendance_id
        
        clean_label = format_role_badge_label(target_type)
        clockout_name_field.value = f"{target_name} ({clean_label})"
        now = datetime.now()
        clockout_date_field.value = now.strftime("%Y-%m-%d")
        clockout_time_field.value = now.strftime("%I:%M:%S %p")
        clockout_notes_field.value = "Clocked out by Admin"
        if "Attendant" in target_type and clock_in_iso and _is_stale({"clock_in": clock_in_iso}):
            try:
                clockout_date_field.value = datetime.fromisoformat(str(clock_in_iso)).strftime("%Y-%m-%d")
            except Exception:
                clockout_date_field.value = ""
            clockout_time_field.value = ""
            clockout_notes_field.value = "Clocked out by Admin (forgotten clock-out)"
            show_snack("This shift was never clocked out. Enter the real clock-out time.", bgcolor=RED)
        clockout_dialog.open = True
        try:
            page.update()
        except Exception:
            pass

    def close_clockout_dialog(e=None):
        clockout_dialog.open = False
        try:
            page.update()
        except Exception:
            pass

    def submit_admin_clock_out(e):
        target_id = active_clockout_target["id"]
        target_type = active_clockout_target["type"]
        notes = clockout_notes_field.value.strip() if clockout_notes_field.value else None

        try:
            formatted_iso_time = combine_datetime(clockout_date_field.value, clockout_time_field.value)
        except ValueError as val_err:
            show_snack(str(val_err), bgcolor=RED)
            return

        try:
            if "Attendant" in target_type:
                res = clock_out_attendant(auth, attendance_id=active_clockout_target["attendance_id"], clock_out_time=formatted_iso_time, notes=notes)
            else:
                from pages.api_client import clock_out_user
                res = clock_out_user(auth, user_id=target_id, attendance_id=active_clockout_target["attendance_id"],
                    clock_out_time=formatted_iso_time, notes=notes)

            show_snack(res.get("message", "Clock-out successful!"), bgcolor=GREEN_COLOR)
            close_clockout_dialog()
            load_data()
        except Exception as ex:
            show_snack(f"Clock-out failed: {ex}", bgcolor=RED)

    clockout_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Admin Clock Out", weight=ft.FontWeight.BOLD, color=DARK_RED),
        content=ft.Column([clockout_name_field, clockout_datetime_row, clockout_notes_field], spacing=12, tight=True),
        actions=[
            ft.TextButton("Cancel", on_click=close_clockout_dialog),
            ft.Button("Clock Out Employee", bgcolor=RED, color="white", on_click=submit_admin_clock_out)
        ]
    )

    page.overlay.append(clockout_dialog)

    def render_rows():
        style_type_tabs()
        filtered = apply_filters(logs_cache)

        counted = apply_filters(logs_cache, with_type=False)
        att_active_text.value = str(sum(1 for l in counted if l["type"] == "Attendant" and l.get("is_active")))
        usr_active_text.value = str(sum(1 for l in counted if "User" in l["type"] and l.get("is_active")))
        combined_active_text.value = str(sum(1 for l in counted if l.get("is_active")))

        rows = []
        for i, r in enumerate(filtered):
            try:
                in_dt = datetime.fromisoformat(str(r["clock_in"])).strftime("%b %d, %I:%M:%S %p")
            except Exception:
                in_dt = str(r.get("clock_in") or "--")

            try:
                out_dt = datetime.fromisoformat(str(r["clock_out"])).strftime("%b %d, %I:%M:%S %p") if r.get("clock_out") else "--"
            except Exception:
                out_dt = str(r["clock_out"]) if r.get("clock_out") else "--"

            is_active = r.get("is_active", False)
            stale = is_active and "Attendant" in r.get("type", "") and r.get("clock_out") is None and _is_stale(r)
            badge_bg = "#E65100" if stale else (GREEN_COLOR if is_active else "#666666")
            badge_text = "Not Closed" if stale else ("Active Shift" if is_active else "Logged Out")

            status_badge = ft.Container(
                content=ft.Text(badge_text, size=11, color="white", weight=ft.FontWeight.BOLD),
                bgcolor=badge_bg, border_radius=12,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4)
            )

            clean_role_label = format_role_badge_label(r["type"])
            type_color = NAVY_COLOR if clean_role_label in ("Cashier", "Admin", "Manager") else DARK_RED
            
            type_badge = ft.Container(
                content=ft.Text(clean_role_label, size=11, color="white", weight=ft.FontWeight.BOLD),
                bgcolor=type_color, border_radius=6,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4)
            )

            dur = float(r.get("hours_worked") or 0.0)
            dur_str = f"{dur:.2f} hrs" if not is_active else "--"

            if is_active:
                target_id = r.get("user_id") if "User" in r.get("type", "") else r.get("attendant_id") or r.get("id")
                action_btn = ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.LOGOUT, size=12, color="white"),
                        ft.Text("Clock Out", size=11, color="white", weight=ft.FontWeight.BOLD)
                    ], spacing=3, tight=True, alignment=ft.MainAxisAlignment.CENTER),
                    bgcolor=RED, border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6), ink=True,
                    on_click=lambda e, tid=target_id, ttype=r["type"], tname=r.get("name",""), aid=r.get("id"), cin=r.get("clock_in"): open_clockout_dialog_for(tid, ttype, tname, aid, cin)
                )
            else:
                action_btn = ft.Text("Completed", size=12, color="#888888", weight=ft.FontWeight.W_500)

            row = ft.Container(
                content=ft.Row(controls=[
                    ft.Container(content=type_badge, width=col_widths[0], padding=ft.Padding.symmetric(horizontal=8, vertical=8)),
                    data_cell(r.get("name", "Unknown"), col_widths[1], bold=True),
                    data_cell(in_dt, col_widths[2]),
                    data_cell(out_dt, col_widths[3]),
                    data_cell(dur_str, col_widths[4]),
                    ft.Container(content=status_badge, width=col_widths[5], padding=ft.Padding.symmetric(horizontal=8, vertical=8)),
                    data_cell(r.get("notes") or "-", col_widths[6], color="#555555"),
                    ft.Container(content=action_btn, width=col_widths[7], padding=ft.Padding.symmetric(horizontal=4, vertical=8)),
                ], spacing=0),
                bgcolor="#FAFAFA" if i % 2 == 0 else "white",
                border=ft.Border.only(bottom=ft.BorderSide(1, "#F0F0F0")),
            )
            rows.append(row)

        if not rows:
            rows = [ft.Container(padding=20, content=ft.Text("No attendance records found.", size=13, color="#888888"))]

        table_container.controls = [table_header] + rows
        try:
            page.update()
        except Exception:
            pass

    type_tab_labels = [("all", "All Logs"), ("attendant", "Pump Attendants"), ("user", "Cashiers")]
    type_tab_buttons = {}

    def style_type_tabs():
        for key, btn in type_tab_buttons.items():
            selected = filter_mode["type"] == key
            btn.bgcolor = DARK_RED if selected else "white"
            btn.border = ft.Border.all(1, DARK_RED if selected else "#CCCCCC")
            btn.content.color = "white" if selected else "#444444"

    def select_type_tab(key):
        filter_mode["type"] = key
        render_rows()

    for _key, _label in type_tab_labels:
        type_tab_buttons[_key] = ft.Container(
            content=ft.Text(_label, size=12, weight=ft.FontWeight.W_600),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border_radius=20, ink=True,
            on_click=lambda e, k=_key: select_type_tab(k),
        )
    style_type_tabs()

    type_tabs_row = ft.Container(
        content=ft.Row(controls=list(type_tab_buttons.values()), spacing=8, wrap=True),
        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
        border=ft.Border.only(bottom=ft.BorderSide(1, "#E0E0E0")),
    )

    cached_logs = auth.get("admin_attendance_cache")
    if cached_logs:
        logs_cache = cached_logs
        refresh_name_options(logs_cache)
        render_rows()
    else:
        table_container.controls = [
            table_header,
            ft.Container(
                content=ft.ProgressRing(color=DARK_RED, width=32, height=32),
                alignment=ft.Alignment.CENTER, padding=30
            )
        ]

    def load_data():
        def bg_fetch():
            time.sleep(0.1)
            nonlocal logs_cache
            try:
                overview = get_admin_attendance_overview(auth)
                logs_cache = overview.get("combined_logs", [])
                auth["admin_attendance_cache"] = logs_cache
                refresh_name_options(logs_cache)
                render_rows()
            except Exception as ex:
                print(f"[admin_attendance] load error: {ex}")
                if not auth.get("admin_attendance_cache"):
                    render_rows()

        page.run_thread(bg_fetch)

    header = ft.Container(
        content=ft.Row([
            ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color=TEXT_WHITE, on_click=go_dashboard),
            ft.Text("Employee Attendance", color=TEXT_WHITE, size=22, weight=ft.FontWeight.BOLD),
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
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, color=TEXT_WHITE, size=18), ft.Text(auth.get("name","ADMIN"), color=TEXT_WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=4),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER), bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    summary_row = ft.Row(controls=[
        make_stat_card("Active Attendants", att_active_text, ft.Icons.LOCAL_GAS_STATION, GREEN_COLOR),
        make_stat_card("Active Cashiers/Users", usr_active_text, ft.Icons.ACCOUNT_CIRCLE, NAVY_COLOR),
        make_stat_card("Total Active On-Duty", combined_active_text, ft.Icons.GROUP, DARK_RED),
    ], spacing=16, run_spacing=16, wrap=True)

    table_section = ft.Container(
        content=ft.Column([type_tabs_row, table_container], spacing=0),
        bgcolor="white", border_radius=8, shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )

    content = ft.Container(
        content=ft.Column(
            [summary_row, ft.Container(height=16), filters_section, ft.Container(height=16), table_section, ft.Container(height=8)],
            spacing=0, scroll=ft.ScrollMode.AUTO, expand=True
        ),
        padding=24, expand=True
    )

    load_data()

    return ft.Column([header, content, footer], spacing=0, expand=True)