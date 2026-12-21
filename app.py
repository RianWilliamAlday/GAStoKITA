import sys, json, flet as ft
from pathlib import Path
import httpx
from config import get_api_url, set_api_url, normalize_url, PREF_KEY
from pages.select_pa import pa_selection

AUTH = {"token": None, "role": None, "user": None}
BASE_DIR = Path(__file__).parent if not getattr(sys, 'frozen', False) else Path(sys._MEIPASS)
RED = "#8B0000"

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

async def main(page: ft.Page):
    page.title = "GAStoKITA"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    page.window.maximized = True

    try:
        saved_url = await page.shared_preferences.get(PREF_KEY)
        if saved_url:
            set_api_url(saved_url)
    except Exception as e:
        print(f"[SERVER URL] Could not load saved URL: {e}")

    try:
        token = await page.shared_preferences.get("gastokita.auth_token")
        if token:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{get_api_url()}/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                if resp.status_code == 200:
                    AUTH["token"] = token
                    AUTH["user"] = resp.json()
                    AUTH["role"] = resp.json().get("role")
                    page.controls.clear()
                    page.add(pa_selection(page, AUTH))
                    page.update()
                    return
            await page.shared_preferences.remove("gastokita.auth_token")
    except Exception as e:
        print(f"[AUTO-LOGIN] Error: {e}")

    is_signup_mode = False

    title_text = ft.Text("Login", size=24, weight=ft.FontWeight.BOLD, color="white")
    login_btn_text = ft.Text("Login", size=16, weight=ft.FontWeight.BOLD, color="white")
    toggle_text = ft.Text("Don't have an account? Sign Up", weight=ft.FontWeight.BOLD, color="#1877F2", size=13)
    status_text = ft.Text("", color="white", size=14)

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
        visible=False,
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

    async def handle_auth_action(e):
        if login_btn.disabled:
            return
        status_text.value = ""

        email_val = email_field.value.strip() if email_field.value else ""
        pass_val = password_field.value if password_field.value else ""
        name_val = name_field.value.strip() if name_field.value else ""

        if not email_val or not pass_val or (is_signup_mode and not name_val):
            status_text.value = ""
            page.update()
            show_snack(page, "Please complete all required fields")
            return

        endpoint = f"{get_api_url()}/api/auth/register" if is_signup_mode else f"{get_api_url()}/api/auth/employee/login"
        payload = {"email": email_val, "password": pass_val}
        if is_signup_mode:
            payload["name"] = name_val
            payload["role"] = "EMPLOYEE"

        login_btn.disabled = True
        login_btn.content = ft.ProgressRing(width=18, height=18, stroke_width=2, color="white")
        page.update()

        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                resp = await client.post(endpoint, json=payload)
                if resp.status_code != 200:
                    status_text.value = ""
                    page.update()
                    show_snack(page, error_detail(resp))
                    return

                data = resp.json()
                token = data.get("access_token") or data.get("token")
                user_data = data.get("user") or {}

                AUTH["token"] = token
                AUTH["user"] = user_data
                AUTH["role"] = user_data.get("role", "EMPLOYEE")
                await page.shared_preferences.set("gastokita.auth_token", token)
                await page.shared_preferences.set("gastokita.user_json", json.dumps(user_data))

                page.controls.clear()
                page.add(pa_selection(page, AUTH))
                page.update()
            except Exception as ex:
                status_text.value = ""
                page.update()
                show_snack(page, f"Error: {ex}")
            finally:
                login_btn.disabled = False
                login_btn.content = login_btn_text
                page.update()

    def toggle_mode(e):
        nonlocal is_signup_mode
        is_signup_mode = not is_signup_mode
        title_text.value = "Sign Up" if is_signup_mode else "Login"
        login_btn_text.value = "Create Account" if is_signup_mode else "Login"
        toggle_text.value = "Already have an account? Login" if is_signup_mode else "Don't have an account? Sign Up"
        name_field.visible = is_signup_mode
        login_card.height = 380 if is_signup_mode else 340
        status_text.value = ""
        page.update()

    name_field.on_submit = handle_auth_action
    password_field.on_submit = handle_auth_action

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

    header = ft.Container(bgcolor=RED, height=100, padding=20, content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[ft.Text("GAStoKITA", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Row(spacing=15, controls=[ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="white", icon_size=26, tooltip="Server settings", on_click=open_server_settings), ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Container(width=70, height=70, bgcolor="white", border_radius=12, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN))])]))
    footer = ft.Container(height=80, bgcolor=RED)

    login_btn = ft.Container(
        width=330,
        height=48,
        bgcolor=RED,
        border_radius=12,
        ink=True,
        on_click=handle_auth_action,
        alignment=ft.Alignment.CENTER,
        content=login_btn_text,
    )

    login_card = ft.Container(
        width=460, 
        height=340, 
        border_radius=25, 
        padding=25, 
        bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE), 
        border=ft.Border.all(1.2, ft.Colors.with_opacity(0.3, ft.Colors.WHITE)), 
        blur=ft.Blur(5, 5, ft.BlurTileMode.MIRROR), 
        shadow=ft.BoxShadow(blur_radius=20, color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK)), 
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, 
            spacing=14, 
            controls=[
                title_text,
                name_field,
                email_field, 
                password_field, 
                login_btn, 
                ft.GestureDetector(content=toggle_text, on_tap=toggle_mode),
                status_text
            ]
        )
    )
    
    page_content = ft.Column(spacing=0, expand=True, controls=[header, ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=login_card), footer])
    page.controls.clear()
    page.add(ft.Stack(expand=True, fit=ft.StackFit.EXPAND, controls=[ft.Container(expand=True, image=ft.DecorationImage(src="background.jpg", fit=ft.BoxFit.COVER)), ft.Container(expand=True, bgcolor=ft.Colors.with_opacity(0.30, ft.Colors.BLACK)), page_content]))
    page.update()

if __name__ == "__main__":
    ft.run(main, assets_dir=str(BASE_DIR / "assets"))import sys, json, flet as ft
from pathlib import Path
import httpx
from config import get_api_url, set_api_url, normalize_url, PREF_KEY
from pages.select_pa import pa_selection

AUTH = {"token": None, "role": None, "user": None}
BASE_DIR = Path(__file__).parent if not getattr(sys, 'frozen', False) else Path(sys._MEIPASS)
RED = "#8B0000"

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

async def main(page: ft.Page):
    page.title = "GAStoKITA"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    page.window.maximized = True

    try:
        saved_url = await page.shared_preferences.get(PREF_KEY)
        if saved_url:
            set_api_url(saved_url)
    except Exception as e:
        print(f"[SERVER URL] Could not load saved URL: {e}")

    try:
        token = await page.shared_preferences.get("gastokita.auth_token")
        if token:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{get_api_url()}/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                if resp.status_code == 200:
                    AUTH["token"] = token
                    AUTH["user"] = resp.json()
                    AUTH["role"] = resp.json().get("role")
                    page.controls.clear()
                    page.add(pa_selection(page, AUTH))
                    page.update()
                    return
            await page.shared_preferences.remove("gastokita.auth_token")
    except Exception as e:
        print(f"[AUTO-LOGIN] Error: {e}")

    is_signup_mode = False

    title_text = ft.Text("Login", size=24, weight=ft.FontWeight.BOLD, color="white")
    login_btn_text = ft.Text("Login", size=16, weight=ft.FontWeight.BOLD, color="white")
    toggle_text = ft.Text("Don't have an account? Sign Up", weight=ft.FontWeight.BOLD, color="#1877F2", size=13)
    status_text = ft.Text("", color="white", size=14)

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
        visible=False,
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

    async def handle_auth_action(e):
        if login_btn.disabled:
            return
        status_text.value = ""

        email_val = email_field.value.strip() if email_field.value else ""
        pass_val = password_field.value if password_field.value else ""
        name_val = name_field.value.strip() if name_field.value else ""

        if not email_val or not pass_val or (is_signup_mode and not name_val):
            status_text.value = ""
            page.update()
            show_snack(page, "Please complete all required fields")
            return

        endpoint = f"{get_api_url()}/api/auth/register" if is_signup_mode else f"{get_api_url()}/api/auth/employee/login"
        payload = {"email": email_val, "password": pass_val}
        if is_signup_mode:
            payload["name"] = name_val
            payload["role"] = "EMPLOYEE"

        login_btn.disabled = True
        login_btn.content = ft.ProgressRing(width=18, height=18, stroke_width=2, color="white")
        page.update()

        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                resp = await client.post(endpoint, json=payload)
                if resp.status_code != 200:
                    status_text.value = ""
                    page.update()
                    show_snack(page, error_detail(resp))
                    return

                data = resp.json()
                token = data.get("access_token") or data.get("token")
                user_data = data.get("user") or {}

                AUTH["token"] = token
                AUTH["user"] = user_data
                AUTH["role"] = user_data.get("role", "EMPLOYEE")
                await page.shared_preferences.set("gastokita.auth_token", token)
                await page.shared_preferences.set("gastokita.user_json", json.dumps(user_data))

                page.controls.clear()
                page.add(pa_selection(page, AUTH))
                page.update()
            except Exception as ex:
                status_text.value = ""
                page.update()
                show_snack(page, f"Error: {ex}")
            finally:
                login_btn.disabled = False
                login_btn.content = login_btn_text
                page.update()

    def toggle_mode(e):
        nonlocal is_signup_mode
        is_signup_mode = not is_signup_mode
        title_text.value = "Sign Up" if is_signup_mode else "Login"
        login_btn_text.value = "Create Account" if is_signup_mode else "Login"
        toggle_text.value = "Already have an account? Login" if is_signup_mode else "Don't have an account? Sign Up"
        name_field.visible = is_signup_mode
        login_card.height = 380 if is_signup_mode else 340
        status_text.value = ""
        page.update()

    name_field.on_submit = handle_auth_action
    password_field.on_submit = handle_auth_action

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

    header = ft.Container(bgcolor=RED, height=100, padding=20, content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[ft.Text("GAStoKITA", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Row(spacing=15, controls=[ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="white", icon_size=26, tooltip="Server settings", on_click=open_server_settings), ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Container(width=70, height=70, bgcolor="white", border_radius=12, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN))])]))
    footer = ft.Container(height=80, bgcolor=RED)

    login_btn = ft.Container(
        width=330,
        height=48,
        bgcolor=RED,
        border_radius=12,
        ink=True,
        on_click=handle_auth_action,
        alignment=ft.Alignment.CENTER,
        content=login_btn_text,
    )

    login_card = ft.Container(
        width=460, 
        height=340, 
        border_radius=25, 
        padding=25, 
        bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE), 
        border=ft.Border.all(1.2, ft.Colors.with_opacity(0.3, ft.Colors.WHITE)), 
        blur=ft.Blur(5, 5, ft.BlurTileMode.MIRROR), 
        shadow=ft.BoxShadow(blur_radius=20, color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK)), 
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, 
            spacing=14, 
            controls=[
                title_text,
                name_field,
                email_field, 
                password_field, 
                login_btn, 
                ft.GestureDetector(content=toggle_text, on_tap=toggle_mode),
                status_text
            ]
        )
    )
    
    page_content = ft.Column(spacing=0, expand=True, controls=[header, ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=login_card), footer])
    page.controls.clear()
    page.add(ft.Stack(expand=True, fit=ft.StackFit.EXPAND, controls=[ft.Container(expand=True, image=ft.DecorationImage(src="background.jpg", fit=ft.BoxFit.COVER)), ft.Container(expand=True, bgcolor=ft.Colors.with_opacity(0.30, ft.Colors.BLACK)), page_content]))
    page.update()

if __name__ == "__main__":
    ft.run(main, assets_dir=str(BASE_DIR / "assets"))import sys, json, flet as ft
from pathlib import Path
import httpx
from config import get_api_url, set_api_url, normalize_url, PREF_KEY
from pages.select_pa import pa_selection

AUTH = {"token": None, "role": None, "user": None}
BASE_DIR = Path(__file__).parent if not getattr(sys, 'frozen', False) else Path(sys._MEIPASS)
RED = "#8B0000"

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

async def main(page: ft.Page):
    page.title = "GAStoKITA"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 0
    page.window.maximized = True

    try:
        saved_url = await page.shared_preferences.get(PREF_KEY)
        if saved_url:
            set_api_url(saved_url)
    except Exception as e:
        print(f"[SERVER URL] Could not load saved URL: {e}")

    try:
        token = await page.shared_preferences.get("gastokita.auth_token")
        if token:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{get_api_url()}/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                if resp.status_code == 200:
                    AUTH["token"] = token
                    AUTH["user"] = resp.json()
                    AUTH["role"] = resp.json().get("role")
                    page.controls.clear()
                    page.add(pa_selection(page, AUTH))
                    page.update()
                    return
            await page.shared_preferences.remove("gastokita.auth_token")
    except Exception as e:
        print(f"[AUTO-LOGIN] Error: {e}")

    is_signup_mode = False

    title_text = ft.Text("Login", size=24, weight=ft.FontWeight.BOLD, color="white")
    login_btn_text = ft.Text("Login", size=16, weight=ft.FontWeight.BOLD, color="white")
    toggle_text = ft.Text("Don't have an account? Sign Up", weight=ft.FontWeight.BOLD, color="#1877F2", size=13)
    status_text = ft.Text("", color="white", size=14)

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
        visible=False,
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

    async def handle_auth_action(e):
        if login_btn.disabled:
            return
        status_text.value = ""

        email_val = email_field.value.strip() if email_field.value else ""
        pass_val = password_field.value if password_field.value else ""
        name_val = name_field.value.strip() if name_field.value else ""

        if not email_val or not pass_val or (is_signup_mode and not name_val):
            status_text.value = ""
            page.update()
            show_snack(page, "Please complete all required fields")
            return

        endpoint = f"{get_api_url()}/api/auth/register" if is_signup_mode else f"{get_api_url()}/api/auth/employee/login"
        payload = {"email": email_val, "password": pass_val}
        if is_signup_mode:
            payload["name"] = name_val
            payload["role"] = "EMPLOYEE"

        login_btn.disabled = True
        login_btn.content = ft.ProgressRing(width=18, height=18, stroke_width=2, color="white")
        page.update()

        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                resp = await client.post(endpoint, json=payload)
                if resp.status_code != 200:
                    status_text.value = ""
                    page.update()
                    show_snack(page, error_detail(resp))
                    return

                data = resp.json()
                token = data.get("access_token") or data.get("token")
                user_data = data.get("user") or {}

                AUTH["token"] = token
                AUTH["user"] = user_data
                AUTH["role"] = user_data.get("role", "EMPLOYEE")
                await page.shared_preferences.set("gastokita.auth_token", token)
                await page.shared_preferences.set("gastokita.user_json", json.dumps(user_data))

                page.controls.clear()
                page.add(pa_selection(page, AUTH))
                page.update()
            except Exception as ex:
                status_text.value = ""
                page.update()
                show_snack(page, f"Error: {ex}")
            finally:
                login_btn.disabled = False
                login_btn.content = login_btn_text
                page.update()

    def toggle_mode(e):
        nonlocal is_signup_mode
        is_signup_mode = not is_signup_mode
        title_text.value = "Sign Up" if is_signup_mode else "Login"
        login_btn_text.value = "Create Account" if is_signup_mode else "Login"
        toggle_text.value = "Already have an account? Login" if is_signup_mode else "Don't have an account? Sign Up"
        name_field.visible = is_signup_mode
        login_card.height = 380 if is_signup_mode else 340
        status_text.value = ""
        page.update()

    name_field.on_submit = handle_auth_action
    password_field.on_submit = handle_auth_action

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

    header = ft.Container(bgcolor=RED, height=100, padding=20, content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[ft.Text("GAStoKITA", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Row(spacing=15, controls=[ft.IconButton(icon=ft.Icons.SETTINGS, icon_color="white", icon_size=26, tooltip="Server settings", on_click=open_server_settings), ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"), ft.Container(width=70, height=70, bgcolor="white", border_radius=12, content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN))])]))
    footer = ft.Container(height=80, bgcolor=RED)

    login_btn = ft.Container(
        width=330,
        height=48,
        bgcolor=RED,
        border_radius=12,
        ink=True,
        on_click=handle_auth_action,
        alignment=ft.Alignment.CENTER,
        content=login_btn_text,
    )

    login_card = ft.Container(
        width=460, 
        height=340, 
        border_radius=25, 
        padding=25, 
        bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.WHITE), 
        border=ft.Border.all(1.2, ft.Colors.with_opacity(0.3, ft.Colors.WHITE)), 
        blur=ft.Blur(5, 5, ft.BlurTileMode.MIRROR), 
        shadow=ft.BoxShadow(blur_radius=20, color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK)), 
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, 
            spacing=14, 
            controls=[
                title_text,
                name_field,
                email_field, 
                password_field, 
                login_btn, 
                ft.GestureDetector(content=toggle_text, on_tap=toggle_mode),
                status_text
            ]
        )
    )
    
    page_content = ft.Column(spacing=0, expand=True, controls=[header, ft.Container(expand=True, alignment=ft.Alignment.CENTER, content=login_card), footer])
    page.controls.clear()
    page.add(ft.Stack(expand=True, fit=ft.StackFit.EXPAND, controls=[ft.Container(expand=True, image=ft.DecorationImage(src="background.jpg", fit=ft.BoxFit.COVER)), ft.Container(expand=True, bgcolor=ft.Colors.with_opacity(0.30, ft.Colors.BLACK)), page_content]))
    page.update()

if __name__ == "__main__":
    ft.run(main, assets_dir=str(BASE_DIR / "assets"))