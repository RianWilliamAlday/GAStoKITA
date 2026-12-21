import sys
from pathlib import Path
import flet as ft
import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from config import get_api_url, set_api_url, normalize_url, PREF_KEY

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent

RED = "#A61E22"
LIGHT_GRAY = "#E9E9E9"
DARK_RED = "#8B0000"
WHITE = "#FFFFFF"

def show_snack(page: ft.Page, message, error: bool = True):
    page.show_dialog(ft.SnackBar(
        content=ft.Text(str(message), color="white", size=14, weight=ft.FontWeight.W_500),
        bgcolor="#B3261E" if error else "#2E7D32",
        behavior=ft.SnackBarBehavior.FLOATING,
        show_close_icon=True,
        close_icon_color="white",
        duration=5000,
    ))

def error_detail(resp, default: str = "Authentication failed") -> str:
    try:
        detail = resp.json().get("detail", default)
    except Exception:
        return default
    if isinstance(detail, list):
        detail = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
    return str(detail)

AUTH = {"token": None, "name": None, "access_token": None}


def build_login_view(page: ft.Page, auth: dict):
    is_signup_mode = False

    status_text = ft.Text("", color=RED, size=14)
    title_text = ft.Text("Admin Login", size=28, weight=ft.FontWeight.BOLD, color="white")
    btn_text = ft.Text("Login", size=18, weight=ft.FontWeight.BOLD, color="white")
    toggle_text = ft.Text("Don't have an admin account? Sign Up", weight=ft.FontWeight.BOLD, color="#1877F2", size=13)

    name_field = ft.TextField(
        label="USERNAME",
        label_style=ft.TextStyle(size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE70),
        hint_text="Enter your username",
        hint_style=ft.TextStyle(color=ft.Colors.WHITE38),
        filled=True,
        fill_color=ft.Colors.with_opacity(0.15, ft.Colors.WHITE),
        color=ft.Colors.WHITE,
        border_color=ft.Colors.TRANSPARENT,
        focused_border_color=RED,
        cursor_color=ft.Colors.WHITE,
        border_radius=12,
        width=330,
        height=50,
        text_style=ft.TextStyle(size=14, color=ft.Colors.WHITE),
        visible=False
    )

    email_field = ft.TextField(
        label="EMAIL ADDRESS",
        label_style=ft.TextStyle(size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE70),
        hint_text="Enter your email",
        hint_style=ft.TextStyle(color=ft.Colors.WHITE38),
        keyboard_type=ft.KeyboardType.EMAIL,
        filled=True,
        fill_color=ft.Colors.with_opacity(0.15, ft.Colors.WHITE),
        color=ft.Colors.WHITE,
        border_color=ft.Colors.TRANSPARENT,
        focused_border_color=RED,
        cursor_color=ft.Colors.WHITE,
        border_radius=12,
        width=330,
        height=50,
        text_style=ft.TextStyle(size=14, color=ft.Colors.WHITE),
    )
    
    password_field = ft.TextField(
        label="PASSWORD",
        label_style=ft.TextStyle(size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE70),
        hint_text="Enter your password",
        hint_style=ft.TextStyle(color=ft.Colors.WHITE38),
        password=True,
        can_reveal_password=True,
        filled=True,
        fill_color=ft.Colors.with_opacity(0.15, ft.Colors.WHITE),
        color=ft.Colors.WHITE,
        border_color=ft.Colors.TRANSPARENT,
        focused_border_color=RED,
        cursor_color=ft.Colors.WHITE,
        border_radius=12,
        width=330,
        height=50,
        text_style=ft.TextStyle(size=14, color=ft.Colors.WHITE),
    )

    async def handle_auth_action(e=None):
        if not email_field.value or not password_field.value or (is_signup_mode and not name_field.value):
            show_snack(page, "All fields are required")
            return

        login_btn.disabled = True
        login_btn.content = ft.ProgressRing(width=18, height=18, color="white")
        page.update()

        endpoint = f"{get_api_url()}/api/auth/register" if is_signup_mode else f"{get_api_url()}/api/auth/admin/login"
        payload = {"email": email_field.value, "password": password_field.value}
        if is_signup_mode:
            payload["name"] = name_field.value
            payload["role"] = "ADMIN"

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(endpoint, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                auth["token"] = data.get("access_token")
                auth["access_token"] = data.get("access_token")
                auth["name"] = data.get("name", "Admin")
                from pages.admin_dashboard import dashboard_page
                page.controls.clear()
                page.add(dashboard_page(page, auth))
                page.update()
            else:
                show_snack(page, error_detail(resp))
        except Exception as ex:
            show_snack(page, f"Connection error: {ex}")
        finally:
            login_btn.disabled = False
            login_btn.content = btn_text
            page.update()

    def toggle_mode(e):
        nonlocal is_signup_mode
        is_signup_mode = not is_signup_mode
        title_text.value = "Admin Sign Up" if is_signup_mode else "Admin Login"
        btn_text.value = "Create Admin" if is_signup_mode else "Login"
        toggle_text.value = "Already have an admin account? Login" if is_signup_mode else "Don't have an admin account? Sign Up"
        name_field.visible = is_signup_mode
        login_card.height = 380 if is_signup_mode else 330
        status_text.value = ""
        page.update()

    def open_server_settings(e):
        url_field = ft.TextField(
            label="Server URL",
            value=get_api_url(),
            hint_text="e.g. 192.168.1.50:8000",
            keyboard_type=ft.KeyboardType.URL,
            autofocus=True,
        )
        result_text = ft.Text("", size=12)

        async def save_url(ev):
            new_url = normalize_url(url_field.value)
            if not new_url:
                result_text.value = "Enter a URL."
                result_text.color = "red"
                page.update()
                return
            set_api_url(new_url)
            await page.shared_preferences.set(PREF_KEY, new_url)
            page.pop_dialog()
            show_snack(page, f"Server set to {new_url}", error=False)

        async def test_url(ev):
            new_url = normalize_url(url_field.value)
            result_text.color = "black"
            result_text.value = "Testing..."
            page.update()
            try:
                async with httpx.AsyncClient(timeout=3) as c:
                    await c.get(f"{new_url}/openapi.json")
                result_text.color = "green"
                result_text.value = "Server reachable."
            except Exception as ex:
                result_text.color = "red"
                result_text.value = f"Can't reach server: {type(ex).__name__}"
            page.update()

        page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Server settings"),
                content=ft.Column([url_field, result_text], tight=True, spacing=8, width=360),
                actions=[
                    ft.TextButton("Test", on_click=test_url),
                    ft.TextButton("Save", on_click=save_url),
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                ],
            )
        )

    email_field.on_submit = handle_auth_action
    password_field.on_submit = handle_auth_action
    name_field.on_submit = handle_auth_action

    login_btn = ft.Container(
        width=330, 
        height=48, 
        bgcolor=RED, 
        border_radius=12, 
        ink=True, 
        on_click=handle_auth_action,
        alignment=ft.Alignment.CENTER, 
        content=btn_text
    )

    login_card = ft.Container(
        width=460,
        height=340,
        border_radius=25,
        padding=25,
        bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE),
        border=ft.Border.all(1.2, ft.Colors.with_opacity(0.3, ft.Colors.WHITE)),
        blur=ft.Blur(5, 5, ft.BlurTileMode.MIRROR),
        shadow=ft.BoxShadow(blur_radius=20, color=ft.Colors.with_opacity(0.2, ft.Colors.BLACK)),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, 
            spacing=12, 
            controls=[
                title_text,
                name_field,
                email_field,
                password_field,
                login_btn, 
                ft.GestureDetector(content=toggle_text, on_tap=toggle_mode),
                status_text,
            ]
        ),
    )

    header = ft.Container(
        content=ft.Row([
            ft.Text("GAStoKITA", color=WHITE, size=22, weight=ft.FontWeight.BOLD),
            ft.Row([
                ft.IconButton(icon=ft.Icons.SETTINGS, icon_color=WHITE, tooltip="Server settings", on_click=open_server_settings),
                ft.Text("U-Fuel", color=WHITE, size=18, weight=ft.FontWeight.BOLD),
                ft.Container(width=42, height=42, bgcolor=WHITE, border_radius=20, clip_behavior=ft.ClipBehavior.HARD_EDGE, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN, border_radius=20)),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=18, horizontal=24),
    )

    footer = ft.Container(
        content=ft.Row([ft.Text("GAStoKITA", color=WHITE, size=12)], alignment=ft.MainAxisAlignment.CENTER),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    page_content = ft.Column(spacing=0, expand=True, controls=[
        header,
        ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=login_card),
        footer
    ])

    return ft.Stack(
        expand=True,
        fit=ft.StackFit.EXPAND,
        controls=[
            ft.Container(
                expand=True,
                image=ft.DecorationImage(
                    src="background.jpg",
                    fit=ft.BoxFit.COVER,
                )
            ),
            ft.Container(
                expand=True,
                bgcolor=ft.Colors.with_opacity(0.30, ft.Colors.BLACK)
            ),
            page_content
        ]
    )

async def main(page: ft.Page):
    page.title = "GAStoKITA - Admin"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = LIGHT_GRAY
    page.padding = 0
    page.window.maximized = True

    try:
        saved_url = await page.shared_preferences.get(PREF_KEY)
        if saved_url:
            set_api_url(saved_url)
    except Exception as e:
        print(f"Could not load saved server URL: {e}")

    page.controls.clear()
    page.add(build_login_view(page, AUTH))
    page.update()

if __name__ == "__main__":
    ft.run(main, assets_dir=str(BASE_DIR / "assets"))