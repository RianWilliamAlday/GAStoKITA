import flet as ft
from pages.sidebar import Sidebar
from pages.c_api_client import get_attendant_names, auto_login_clock_in, get_attendance_summary, DEFAULT_ATTENDANTS
from pages.notifications import start_low_stock_notifier
from pages.select_multi import resolve_image_url

RED = "#8B0000"
LIGHT_GRAY = "#E9E9E9"

def get_clocked_in_attendant_cards(auth: dict) -> list:
    all_names = get_attendant_names(auth) or DEFAULT_ATTENDANTS
    try:
        summary = get_attendance_summary(auth) or {}
        clocked_in = {}
        for a in summary.get("active_attendants", []):
            key = str(a.get("attendant_name", "")).strip().lower()
            clocked_in[key] = a.get("image_url")
    except Exception as ex:
        print(f"[select_pa] attendance lookup failed, showing all attendants: {ex}")
        return [{"name": n, "image_url": None} for n in all_names]
    return [
        {"name": n, "image_url": clocked_in[str(n).strip().lower()]}
        for n in all_names if str(n).strip().lower() in clocked_in
    ]

def pa_selection(page: ft.Page, auth: dict):
    page.title = "Select Pump Attendant"
    page.bgcolor = LIGHT_GRAY
    page.padding = 0

    sidebar = Sidebar(page, auth, active="pos")
    start_low_stock_notifier(auth)

    if not auth.get("access_token") and not auth.get("token"):
        print("[WARN] No token in auth, user might not be logged in")

    def select_attendant(name: str):
        from pages.select_multi import build_multi_page
        auth["selected_attendant"] = name
        print(f"Selected {name} by: {auth.get('name') or auth.get('user')}")
        page.controls.clear()
        page.add(build_multi_page(page, auth))
        page.update()

    header = ft.Container(
        bgcolor=RED, height=100, padding=20,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(spacing=10, controls=[
                    sidebar.menu_button(),
                    ft.Text("Cashier", size=28, weight=ft.FontWeight.BOLD, color="white")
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

    def attendant_photo(image_url):
        icon = ft.Icon(ft.Icons.PERSON, size=80, color=RED)
        img_url = resolve_image_url(image_url)
        if not img_url:
            return icon
        return ft.Image(
            src=img_url, fit=ft.BoxFit.COVER, expand=True,
            error_content=icon,
        )

    def card(att: dict, handler):
        title = att["name"]
        is_selected = auth.get("selected_attendant") == title
        return ft.Container(
            width=240, height=240, bgcolor=RED,
            border_radius=25, padding=15,
            border=ft.Border.all(2, "white") if is_selected else None,
            on_click=handler, ink=True,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(expand=True, bgcolor="white", border_radius=18,
                        alignment=ft.Alignment(0,0),
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        content=attendant_photo(att.get("image_url"))),
                    ft.Text(title, size=22, weight=ft.FontWeight.BOLD, color="white", text_align=ft.TextAlign.CENTER),
                ]))

    def make_handler(name):
        return lambda e: select_attendant(name)

    def empty_state():
        return ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Icon(ft.Icons.PERSON_OFF, size=64, color="#999999"),
                ft.Text("No attendants are clocked in", size=22, weight=ft.FontWeight.BOLD, color="#333333"),
            ])

    cards_wrap = ft.Row(
        wrap=True,
        spacing=50,
        run_spacing=30,
        alignment=ft.MainAxisAlignment.CENTER,
        controls=[]
    )

    def render_cards():
        attendants = get_clocked_in_attendant_cards(auth)
        names = [a["name"] for a in attendants]
        if auth.get("selected_attendant") not in names:
            auth.pop("selected_attendant", None)
        if attendants:
            cards_wrap.controls = [card(a, make_handler(a["name"])) for a in attendants]
        else:
            cards_wrap.controls = [empty_state()]

    render_cards()

    body = ft.Container(
        expand=True, bgcolor="white", alignment=ft.Alignment(0,0),
        content=ft.Column(
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
            controls=[
                ft.Container(height=20),
                ft.Container(content=cards_wrap, padding=20, alignment=ft.Alignment(0, 0)),
            ]
        ))

    def _auto_clock_in():
        if auto_login_clock_in(auth, notes="System Login Auto Clock-In"):
            auth["auto_clock_in_done"] = True

    if not auth.get("auto_clock_in_done") and not auth.get("clocked_out_manually"):
        page.run_thread(_auto_clock_in)

    return sidebar.wrap(ft.Column(spacing=0, expand=True, controls=[header, body, footer]))