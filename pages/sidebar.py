import asyncio
from datetime import datetime, timedelta
import flet as ft
from pages.c_api_client import get_my_clock_status, clock_out_me, auto_logout_clock_out
from pages.notifications import stop_low_stock_notifier

RED = "#8B0000"
GREEN = "#118C4F"
SIDEBAR_W = 300
HIDDEN_LEFT = -(SIDEBAR_W + 30)
SLIDE_MS = 250

MENU_ITEMS = [
    ("pos", ft.Icons.POINT_OF_SALE, "POS"),
    ("history", ft.Icons.HISTORY, "History"),
    ("attendance", ft.Icons.EVENT_AVAILABLE, "Attendance"),
]

_DT_FORMATS = [
    "%Y-%m-%d %I:%M:%S %p",
    "%Y-%m-%d %I:%M %p",
    "%Y-%m-%d %I:%M:%S%p",
    "%Y-%m-%d %I:%M%p",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
]

_SHIFT_DIALOGS = {}   # id(page) -> its shift dialog (sidebar is rebuilt on every page switch)

def parse_clock_datetime(date_str: str, time_str: str) -> datetime:
    date_str = (date_str or "").strip() or datetime.now().strftime("%Y-%m-%d")
    time_str = (time_str or "").strip()
    if not time_str:
        raise ValueError("Please enter a time.")
    raw = f"{date_str} {time_str}"
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    raise ValueError("Invalid date or time. Use YYYY-MM-DD and HH:MM:SS AM/PM (e.g., 2026-11-02 06:45:00 AM).")

def _fmt_since(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso))
    except Exception:
        return str(iso or "--")
    t = dt.strftime("%I:%M %p").lstrip("0")
    return t if dt.date() == datetime.now().date() else f"{dt.strftime('%b %d')}, {t}"

class Sidebar:
    def __init__(self, page: ft.Page, auth: dict, active: str = "pos"):
        self.page = page
        self.auth = auth
        self.active = active
        self._open = False
        self._status = auth.get("clock_status")
        self._status_error = False
        self._dlg = None
        self._st = {}

        anim = ft.Animation(SLIDE_MS, ft.AnimationCurve.EASE_OUT)

        self._build_shift_controls()

        self.scrim = ft.Container(
            visible=False, opacity=0, animate_opacity=anim,
            left=0, top=0, right=0, bottom=0,
            bgcolor="#80000000", on_click=self.close,
        )
        self.panel = ft.Container(
            left=HIDDEN_LEFT, top=0, bottom=0, width=SIDEBAR_W,
            animate_position=anim,
            bgcolor="white",
            shadow=ft.BoxShadow(blur_radius=16, color="#55000000", offset=ft.Offset(4, 0)),
            content=self._build_panel(),
        )

    def menu_button(self, color: str = "white", size: int = 30) -> ft.IconButton:
        return ft.IconButton(icon=ft.Icons.MENU, icon_color=color, icon_size=size, on_click=self.open)

    def wrap(self, main_content: ft.Control) -> ft.Stack:
        return ft.Stack(expand=True, controls=[main_content, self.scrim, self.panel])

    async def open(self, e=None):
        self._open = True
        self.scrim.visible = True
        self.page.update()
        await asyncio.sleep(0.03)
        self.scrim.opacity = 1
        self.panel.left = 0
        self.page.update()
        self.page.run_thread(self.refresh_status)

    async def close(self, e=None):
        self._open = False
        self.scrim.opacity = 0
        self.panel.left = HIDDEN_LEFT
        self.page.update()
        await asyncio.sleep(SLIDE_MS / 1000)
        if not self._open:
            self.scrim.visible = False
            self.page.update()

    def _build_shift_controls(self):
        self.shift_dot = ft.Container(width=12, height=12, border_radius=6, bgcolor="#BBBBBB")
        self.shift_title = ft.Text("Checking shift...", size=15, weight=ft.FontWeight.BOLD, color="#333333")
        self.shift_sub = ft.Text("", size=12, color="#777777")
        self.shift_btn_icon = ft.Icon(ft.Icons.LOGOUT, size=20, color="white")
        self.shift_btn_label = ft.Text("Clock Out", size=14, weight=ft.FontWeight.BOLD, color="white")
        self.shift_btn = ft.Container(
            content=ft.Row(
                [self.shift_btn_icon, self.shift_btn_label],
                alignment=ft.MainAxisAlignment.CENTER, spacing=8,
            ),
            bgcolor=RED, border_radius=10,
            padding=ft.Padding.symmetric(vertical=12),
            ink=True, on_click=self._on_shift_btn, visible=False,
        )
        self._render_status(update=False)

    def _build_shift_card(self):
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=4),
            content=ft.Container(
                bgcolor="#F7F7F7", border_radius=12,
                padding=ft.Padding.all(14),
                content=ft.Column(spacing=10, controls=[
                    ft.Row(
                        vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=10,
                        controls=[
                            self.shift_dot,
                            ft.Column(spacing=0, expand=True, controls=[self.shift_title, self.shift_sub]),
                        ],
                    ),
                    self.shift_btn,
                ]),
            ),
        )

    def _render_status(self, update: bool = True):
        st = self._status
        if self._status_error and not st:
            self.shift_dot.bgcolor = "#BBBBBB"
            self.shift_title.value = "Status unavailable"
            self.shift_sub.value = "Check your connection"
            self.shift_btn_label.value = "Retry"
            self.shift_btn_icon.icon = ft.Icons.REFRESH
            self.shift_btn.bgcolor = "#666666"
            self.shift_btn.visible = True
        elif st is None:
            self.shift_dot.bgcolor = "#BBBBBB"
            self.shift_title.value = "Checking shift..."
            self.shift_sub.value = ""
            self.shift_btn.visible = False
        elif st.get("clocked_in"):
            self.shift_dot.bgcolor = GREEN
            self.shift_title.value = "On duty"
            self.shift_sub.value = f"Since {_fmt_since(st.get('clock_in'))}"
            self.shift_btn_label.value = "Clock Out"
            self.shift_btn_icon.icon = ft.Icons.LOGOUT
            self.shift_btn.bgcolor = RED
            self.shift_btn.visible = True
        else:
            self.shift_dot.bgcolor = "#BBBBBB"
            self.shift_title.value = "Off duty"
            self.shift_sub.value = "You're not clocked in"
            self.shift_btn.visible = False
        if update:
            try:
                self.page.update()
            except Exception:
                pass

    def refresh_status(self):
        try:
            st = get_my_clock_status(self.auth)
            self._status = st
            self.auth["clock_status"] = st
            self._status_error = False
        except Exception as ex:
            print(f"[sidebar] clock status failed: {ex}")
            self._status_error = True
        self._render_status()

    def _on_shift_btn(self, e):
        if self._status_error and not self._status:
            self.page.run_thread(self.refresh_status)
        elif self._status and self._status.get("clocked_in"):
            self._open_shift_dialog()

    def _toast(self, msg: str, error: bool = False):
        snack = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=RED if error else GREEN, open=True)
        self.page.overlay.append(snack)
        self.page.update()

    def _ensure_dialog(self):
        if self._dlg is not None:
            return
        field_style = dict(filled=True, fill_color="white", border_radius=6, border_color="#CCCCCC",
                           focused_border_color=RED, text_style=ft.TextStyle(size=13))
        self._date_f = ft.TextField(label="Date", hint_text="YYYY-MM-DD", width=185, **field_style)
        self._time_f = ft.TextField(label="Time", hint_text="HH:MM:SS AM/PM", width=185, **field_style)
        self._notes_f = ft.TextField(label="Notes (optional)", multiline=True, min_lines=2, max_lines=3, width=380, **field_style)
        self._err = ft.Text("", size=12, color=RED)
        self._info = ft.Text("", size=12, color="#666666")
        self._dlg_title = ft.Text("", weight=ft.FontWeight.BOLD, color=RED)
        body = ft.Column(
            [self._info, ft.Row([self._date_f, self._time_f], spacing=10), self._notes_f, self._err],
            spacing=12, tight=True,
        )
        dlg_kwargs = {}
        self._submit_label = ft.Text("Clock Out", color="white", weight=ft.FontWeight.BOLD)
        self._submit_btn = ft.Button(content=self._submit_label, bgcolor=RED, on_click=self._submit_shift)
        self._dlg = ft.AlertDialog(
            modal=True,
            title=self._dlg_title,
            content=body,
            actions=[ft.TextButton("Cancel", on_click=self._close_dialog), self._submit_btn],
            **dlg_kwargs,
        )
        old = _SHIFT_DIALOGS.get(id(self.page))
        if old is not None:
            try:
                self.page.overlay.remove(old)
            except ValueError:
                pass
        _SHIFT_DIALOGS[id(self.page)] = self._dlg
        self.page.overlay.append(self._dlg)

    def _close_dialog(self, e=None):
        if self._dlg is not None:
            self._dlg.open = False
            self.page.update()

    def _open_shift_dialog(self):
        self._ensure_dialog()
        self._st = dict(self._status or {})
        now = datetime.now()
        self._dlg_title.value = "Clock Out"
        self._info.value = "Set the time you actually finished if it was earlier than now."
        self._date_f.value = now.strftime("%Y-%m-%d")
        self._time_f.value = now.strftime("%I:%M:%S %p")
        self._notes_f.value = ""
        self._err.value = ""
        self._submit_btn.disabled = False
        self._dlg.open = True
        self.page.update()

    def _submit_shift(self, e):
        st = self._st
        try:
            dt = parse_clock_datetime(self._date_f.value, self._time_f.value)
        except ValueError as ex:
            self._err.value = str(ex)
            self.page.update()
            return
        if dt > datetime.now() + timedelta(minutes=1):
            self._err.value = "Time can't be in the future."
            self.page.update()
            return
        try:
            started = datetime.fromisoformat(str(st.get("clock_in")))
            if dt < started:
                self._err.value = f"Clock-out can't be before your clock-in ({_fmt_since(st.get('clock_in'))})."
                self.page.update()
                return
        except Exception:
            pass

        notes = (self._notes_f.value or "").strip() or None
        iso = dt.isoformat()
        self._err.value = ""
        self._submit_btn.disabled = True
        self.page.update()

        def work():
            try:
                res = clock_out_me(self.auth, clock_out_time=iso, notes=notes, attendance_id=st.get("attendance_id"))
                if res.get("clocked_out") is False:
                    raise Exception(res.get("message") or "You're not currently clocked in.")
            except Exception as ex:
                self._err.value = str(ex)
                self._submit_btn.disabled = False
                self.page.update()
                return
            
            self.auth["clocked_out_manually"] = True

            self._close_dialog()
            self._toast(res.get("message") or "Done")
            self.refresh_status()

        self.page.run_thread(work)

    def _menu_item(self, icon, label, on_click, active=False):
        color = RED if active else "#333333"
        return ft.Container(
            content=ft.Row(spacing=16, controls=[
                ft.Icon(icon, size=24, color=color),
                ft.Text(label, size=16, color=color,
                        weight=ft.FontWeight.BOLD if active else ft.FontWeight.W_500),
            ]),
            bgcolor="#FDECEC" if active else None,
            border_radius=10,
            padding=ft.Padding.symmetric(horizontal=18, vertical=16),
            ink=True, on_click=on_click,
        )

    def _build_panel(self):
        header = ft.Container(
            bgcolor=RED, padding=ft.Padding.symmetric(horizontal=20, vertical=22),
            content=ft.Row(spacing=14, controls=[
                ft.Container(
                    content=ft.Image(src="GAStoKITA.png", width=48, height=48, fit=ft.BoxFit.CONTAIN),
                    bgcolor="white", border_radius=10, padding=4, width=56, height=56,
                ),
                ft.Column(spacing=0, controls=[
                    ft.Text("GAStoKITA", size=20, weight=ft.FontWeight.BOLD, color="white"),
                    ft.Text("Cashier", size=12, color="#FFD6D6"),
                ]),
            ]),
        )

        items = []
        for key, icon, label in MENU_ITEMS:
            is_active = key == self.active
            handler = self.close if is_active else (lambda e, k=key: self._open_page(k))
            items.append(self._menu_item(icon, label, handler, active=is_active))

        return ft.Column(spacing=0, controls=[
            header,
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=12),
                content=ft.Column(spacing=4, controls=items),
            ),
            ft.Container(expand=True),
            self._build_shift_card(),
            ft.Divider(height=1, color="#E6E6E6"),
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=12),
                content=self._menu_item(ft.Icons.LOGOUT, "Logout", self._logout),
            ),
        ])

    def _open_page(self, key: str):
        page, auth = self.page, self.auth
        if key == "pos":
            from pages.select_pa import pa_selection as builder
        elif key == "history":
            from pages.c_history import cashier_history as builder
        elif key == "attendance":
            from pages.attendance import build_attendance_page as builder
        else:
            return
        page.controls.clear()
        page.add(builder(page, auth))
        page.update()

    async def _auto_clock_out(self):
        try:
            await asyncio.wait_for(asyncio.to_thread(auto_logout_clock_out, self.auth), timeout=5)
        except Exception as ex:
            print(f"[sidebar] auto clock-out failed: {ex}")

    async def _logout(self, e):
        page, auth = self.page, self.auth
        await self._auto_clock_out()
        stop_low_stock_notifier()
        for key in ("gastokita.auth_token", "gastokita.user_json"):
            try:
                await page.shared_preferences.remove(key)
            except Exception as ex:
                print(f"[sidebar] failed to remove {key}: {ex}")

        auth.clear()
        auth.update({"token": None, "role": None, "user": None})
        page.controls.clear()
        from app import main as app_main
        await app_main(page)
        page.update()