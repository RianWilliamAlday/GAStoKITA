import flet as ft
import time, mimetypes, requests
from pages.api_client import (get_cashiers, get_attendants, create_attendant,
        update_attendant, delete_attendant,
        create_cashier_account, deactivate_user, reactivate_user, delete_user,
        get_attendant_logins, set_attendant_login, remove_attendant_login, reset_attendant_device
    )
import re
from pages.api_client import API_URL, _headers

RED = "#8B0000"
DARK_RED = "#8B0000"
LIGHT_GRAY = "#E9E9E9"
WHITE = "#FFFFFF"
TEXT_DARK = "#1A1A1A"
TEXT_WHITE = "#FFFFFF"
BODY_BG = "#F5F5F5"
GREEN_SUCCESS = "#2E7D32"

def resolve_image_url(url):
    if url and url.startswith("/"):
        return f"{API_URL.rstrip('/')}{url}"
    return url

def upload_attendant_image(auth: dict, attendant_id: int, file_bytes: bytes, file_name: str) -> dict:
    mime = mimetypes.guess_type(file_name)[0] or "image/jpeg"
    r = requests.post(
        f"{API_URL}/api/employees/attendants/{attendant_id}/upload-image",
        headers=_headers(auth),
        files={"file": (file_name, file_bytes, mime)},
        timeout=20,
    )
    if r.status_code >= 400:
        try: detail = r.json().get("detail")
        except Exception: detail = r.text
        raise Exception(detail or f"Photo upload failed ({r.status_code})")
    return r.json()

def photo_content(image_url, icon_size=65, icon_color=None, width=None, height=None):
    icon = ft.Icon(ft.Icons.PERSON, size=icon_size, color=icon_color or RED)
    url = resolve_image_url(image_url)
    if not url:
        return icon
    if width and height:
        return ft.Image(src=url, width=width, height=height, fit=ft.BoxFit.COVER, error_content=icon)
    return ft.Image(src=url, fit=ft.BoxFit.COVER, expand=True, error_content=icon)

def card(title, handler, inactive=False, no_login=False, image_url=None):
    is_selected = auth_context.get("selected_attendant") == title
    return ft.Container(
        width=210, height=210, bgcolor="#9E9E9E" if inactive else RED,
        border_radius=20, padding=12,
        border=ft.Border.all(3, "white") if is_selected else None,
        on_click=handler, ink=True,
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    expand=True, bgcolor="white", border_radius=14,
                    alignment=ft.Alignment(0, 0),
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    content=photo_content(image_url, 65, "#757575" if inactive else RED)
                ),
                ft.Container(height=6),
                ft.Text(
                    title, size=16, weight=ft.FontWeight.BOLD, 
                    color="white", text_align=ft.TextAlign.CENTER,
                    overflow=ft.TextOverflow.ELLIPSIS
                ),
                ft.Text("DEACTIVATED", size=10, color="white", weight=ft.FontWeight.BOLD) if inactive else ft.Container(height=0),
                ft.Text("NO CLOCK-IN LOGIN", size=10, color="white", weight=ft.FontWeight.BOLD) if no_login else ft.Container(height=0),
            ]
        )
    )

auth_context = {"name": "ADMIN", "role": "admin"}

def employees_page(page: ft.Page, auth: dict):
    global auth_context
    auth_context = auth

    page.title = "Manage Employees"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = BODY_BG
    page.padding = 0
    page.window.maximized = True

    cashiers_cache = []
    attendants_cache = []
    selected_emp_ref = {"data": None, "role_type": None}

    detail_name = ft.Text("", size=18, weight=ft.FontWeight.BOLD, color=TEXT_DARK)
    detail_role = ft.Text("", size=12, color="#666666")
    detail_id = ft.Text("", size=13, color=TEXT_DARK, weight=ft.FontWeight.W_600)
    detail_contact_label = ft.Text("Contact:", size=11, color="#888888")
    detail_contact = ft.Text("", size=13, color=TEXT_DARK)
    detail_sales = ft.Text("0 txns", size=15, weight=ft.FontWeight.BOLD, color=GREEN_SUCCESS)
    detail_status = ft.Text("", size=12, weight=ft.FontWeight.BOLD, visible=False)

    detail_photo = ft.Container(
        width=110, height=110, bgcolor="#F4F4F5", border_radius=55,
        alignment=ft.Alignment(0, 0), clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=photo_content(None, 55, width=110, height=110),
    )
    photo_btn_text = ft.Text("Change photo", size=12, color=DARK_RED)
    photo_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(ft.Icons.PHOTO_CAMERA, size=14, color=DARK_RED), photo_btn_text], spacing=4, tight=True),
    )
    photo_section = ft.Column(
        controls=[
            ft.Row([detail_photo], alignment=ft.MainAxisAlignment.CENTER),
            ft.Row([photo_btn], alignment=ft.MainAxisAlignment.CENTER),
            ft.Container(height=4),
        ],
        spacing=6, tight=True, visible=False,
    )

    detail_login = ft.Text("", size=13, weight=ft.FontWeight.W_600)
    detail_device = ft.Text("", size=12, color="#666666")
    device_reset_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(ft.Icons.PHONE_ANDROID, size=14, color=DARK_RED), ft.Text("Reset phone", size=12, color=DARK_RED)], spacing=4, tight=True),
        on_click=lambda _: open_reset_device_dialog()
    )
    login_set_text = ft.Text("Set login", size=12, color=DARK_RED)
    login_remove_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(ft.Icons.LOCK_OPEN, size=14, color=DARK_RED), ft.Text("Remove", size=12, color=DARK_RED)], spacing=4, tight=True),
        on_click=lambda _: open_remove_login_dialog()
    )
    login_section = ft.Column(
        controls=[
            ft.Container(height=8),
            ft.Text("QR Clock-in Login:", size=11, color="#888888"),
            detail_login,
            detail_device,
            ft.Row([
                ft.OutlinedButton(
                    content=ft.Row([ft.Icon(ft.Icons.KEY, size=14, color=DARK_RED), login_set_text], spacing=4, tight=True),
                    on_click=lambda _: open_login_dialog()
                ),
                login_remove_btn,
                device_reset_btn,
            ], spacing=8, wrap=True),
        ],
        spacing=4,
        tight=True,
        visible=False
    )

    toggle_icon = ft.Icon(ft.Icons.BLOCK, size=14, color=DARK_RED)
    toggle_text = ft.Text("Deactivate", size=12, color=DARK_RED)
    cashier_actions_row = ft.Row(
        controls=[
            ft.OutlinedButton(
                content=ft.Row([toggle_icon, toggle_text], spacing=4, tight=True),
                on_click=lambda _: toggle_account_active()
            ),
            ft.FilledButton(
                content=ft.Row([ft.Icon(ft.Icons.DELETE_OUTLINE, size=14, color=WHITE), ft.Text("Delete", size=12, color=WHITE)], spacing=4, tight=True),
                bgcolor=DARK_RED,
                on_click=lambda _: open_delete_account_dialog()
            ),
        ],
        spacing=8,
        wrap=True,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        visible=False
    )

    profile_actions_row = ft.Row(
        controls=[
            ft.OutlinedButton(
                content=ft.Row([ft.Icon(ft.Icons.EDIT, size=14, color=DARK_RED), ft.Text("Edit", size=12, color=DARK_RED)]),
                on_click=lambda _: open_edit_dialog()
            ),
            ft.FilledButton(
                content=ft.Row([ft.Icon(ft.Icons.DELETE_OUTLINE, size=14, color=WHITE), ft.Text("Delete", size=12, color=WHITE)]),
                bgcolor=DARK_RED,
                on_click=lambda _: open_delete_dialog()
            )
        ],
        spacing=8,
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        visible=True
    )
    
    def show_snack(msg, color=DARK_RED):
        snack = ft.SnackBar(
            content=ft.Text(msg, color="white"),
            bgcolor=color,
            open=True,
        )
        page.overlay.append(snack)
        page.update()

    cashiers_row = ft.Row(spacing=16, wrap=True, alignment=ft.MainAxisAlignment.START)
    attendants_row = ft.Row(spacing=16, wrap=True, alignment=ft.MainAxisAlignment.START)

    details_panel = ft.Container(
        width=290,
        bgcolor=WHITE,
        border_radius=15,
        padding=20,
        visible=False,
        shadow=ft.BoxShadow(blur_radius=4, color="#00000015", offset=ft.Offset(0, 2)),
        content=ft.Column(
            controls=[
                ft.Row([
                    ft.Text("Employee Profile", size=14, weight=ft.FontWeight.BOLD, color="#666666"),
                    ft.IconButton(
                        icon=ft.Icons.CLOSE, icon_size=18, icon_color="#888888",
                        on_click=lambda _: close_profile_panel()
                    )
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(color="#E0E0E0"),
                photo_section,
                detail_name,
                detail_role,
                detail_status,
                ft.Container(height=8),
                ft.Text("Employee ID:", size=11, color="#888888"),
                detail_id,
                detail_contact_label,
                detail_contact,
                ft.Container(height=8),
                ft.Text("Total Sales Recorded:", size=11, color="#888888"),
                detail_sales,
                login_section,
                ft.Container(height=16),
                profile_actions_row,
                cashier_actions_row
            ],
            spacing=4,
            scroll=ft.ScrollMode.ADAPTIVE,
        )
    )

    def close_profile_panel():
        auth_context["selected_attendant"] = None
        selected_emp_ref["data"] = None
        selected_emp_ref["role_type"] = None
        details_panel.visible = False
        render_grid()

    def select_employee(emp_name, role_type):
        if auth_context.get("selected_attendant") == emp_name:
            close_profile_panel()
            return

        auth_context["selected_attendant"] = emp_name
        
        emp = None
        if role_type == "cashier":
            emp = next((e for e in cashiers_cache if e["name"] == emp_name), None)
        else:
            emp = next((e for e in attendants_cache if e["name"] == emp_name), None)

        selected_emp_ref["data"] = emp
        selected_emp_ref["role_type"] = role_type

        if emp:
            detail_name.value = emp["name"]
            detail_role.value = f"Role: {role_type.upper()}"
            detail_id.value = emp.get("employee_id") or "N/A"
            tx_count = emp.get("total_sales_recorded", 0)
            detail_sales.value = f"{tx_count} Recorded Transactions"

            if role_type == "cashier":
                is_active = emp.get("is_active", emp.get("active", True))
                detail_contact_label.value = "Email:"
                detail_contact_label.visible = True
                detail_contact.visible = True
                detail_contact.value = emp.get("email") or "N/A"
                detail_status.value = "Status: Active" if is_active else "Status: Deactivated"
                detail_status.color = GREEN_SUCCESS if is_active else "#9E9E9E"
                detail_status.visible = True
                toggle_text.value = "Deactivate" if is_active else "Reactivate"
                toggle_icon.name = ft.Icons.BLOCK if is_active else ft.Icons.CHECK_CIRCLE_OUTLINE
                profile_actions_row.visible = False
                cashier_actions_row.visible = True
                login_section.visible = False
                photo_section.visible = False
            else:
                detail_contact_label.value = "Contact:"
                detail_contact_label.visible = True
                detail_contact.visible = True
                detail_contact.value = emp.get("contact") or "N/A"
                detail_status.visible = False
                cashier_actions_row.visible = False
                profile_actions_row.visible = True

                detail_photo.content = photo_content(emp.get("image_url"), 55, width=110, height=110)
                photo_btn_text.value = "Change photo" if emp.get("image_url") else "Add photo"
                photo_section.visible = True

                has_login = bool(emp.get("has_login"))
                detail_login.value = f"@{emp.get('username')}" if has_login else "No login yet"
                detail_login.color = GREEN_SUCCESS if has_login else "#9E9E9E"
                login_set_text.value = "Reset password" if has_login else "Set login"
                login_remove_btn.visible = has_login
                has_device = bool(emp.get("has_device"))
                detail_device.value = ("Phone: registered" if has_device
                                       else "Phone: none yet (registers on first sign-in)")
                device_reset_btn.visible = has_device
                login_section.visible = True

            details_panel.visible = True

        render_grid()

    def render_grid():
        if not cashiers_cache:
            cashiers_row.controls = [ft.Text("No cashier accounts found.", size=12, color="#888888", italic=True)]
        else:
            cashiers_row.controls = [
                card(c["name"], lambda e, n=c["name"]: select_employee(n, "cashier"),
                     inactive=not c.get("is_active", c.get("active", True)))
                for c in cashiers_cache
            ]

        if not attendants_cache:
            attendants_row.controls = [ft.Text("No pump attendants registered.", size=12, color="#888888", italic=True)]
        else:
            attendants_row.controls = [
                card(a["name"], lambda e, n=a["name"]: select_employee(n, "attendant"),
                     no_login=(a.get("has_login") is False),
                     image_url=a.get("image_url"))
                for a in attendants_cache
            ]

        try:
            page.update()
        except Exception:
            pass

    def load_backend_data():
        def bg():
            time.sleep(0.05)
            try:
                all_cashiers = get_cashiers(auth)
                all_attendants = get_attendants(auth, include_inactive=False)

                try:
                    logins = {x["id"]: x for x in get_attendant_logins(auth)}
                except Exception as ex:
                    print(f"[ATTENDANT LOGIN LIST ERROR] {ex}")
                    logins = {}
                for a in all_attendants:
                    info = logins.get(a.get("id"))
                    if info is not None:
                        a["username"] = info.get("username")
                        a["has_login"] = bool(info.get("has_login"))
                        a["has_device"] = bool(info.get("has_device"))

                nonlocal cashiers_cache, attendants_cache
                cashiers_cache = [u for u in all_cashiers if u.get("role", "").lower() != "admin"]
                attendants_cache = all_attendants

                render_grid()
            except Exception as ex:
                show_snack(f"Error loading staff data: {ex}", DARK_RED)

        page.run_thread(bg)

    async def pick_photo(e):
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "attendant":
            return
        try:
            files = await ft.FilePicker().pick_files(
                dialog_title=f"Photo for {emp['name']}",
                file_type=ft.FilePickerFileType.IMAGE,
                allow_multiple=False,
            )
        except Exception as ex:
            show_snack(f"Could not open the file picker: {ex}", DARK_RED)
            return
        if not files:
            return
        picked = files[0]
        if not getattr(picked, "path", None):
            show_snack("Could not read the selected file.", DARK_RED)
            return

        def bg():
            try:
                with open(picked.path, "rb") as fh:
                    data = fh.read()
                result = upload_attendant_image(auth, emp["id"], data, picked.name)
                emp["image_url"] = result.get("image_url")
                if selected_emp_ref["data"] is emp:
                    detail_photo.content = photo_content(emp["image_url"], 55, width=110, height=110)
                    photo_btn_text.value = "Change photo"
                render_grid()
                show_snack(f"Photo updated for {emp['name']}.", GREEN_SUCCESS)
            except Exception as ex:
                show_snack(f"Photo upload failed: {ex}", DARK_RED)

        page.run_thread(bg)

    photo_btn.on_click = pick_photo

    def open_add_dialog():
        name_field = ft.TextField(label="Full Name", width=300, autofocus=True)
        emp_id_field = ft.TextField(label="Employee ID", width=300, hint_text="e.g. EMP-005")
        contact_field = ft.TextField(label="Contact Number", width=300)
        err_txt = ft.Text("", size=11, color=DARK_RED)

        def save_new(e):
            clean_name = name_field.value.strip() if name_field.value else ""
            if not clean_name:
                err_txt.value = "Name is required."
                err_txt.update()
                return

            def bg():
                try:
                    create_attendant(
                        auth,
                        name=clean_name,
                        employee_id=emp_id_field.value or None,
                        contact=contact_field.value or None,
                    )
                    page.pop_dialog()
                    show_snack(f"Added pump attendant: {clean_name}", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    err_txt.value = str(ex)
                    err_txt.update()

            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Add Pump Attendant", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, controls=[name_field, emp_id_field, contact_field, err_txt]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Save", bgcolor=DARK_RED, color=WHITE, on_click=save_new)
            ]
        )
        page.show_dialog(dlg)

    def open_edit_dialog():
        emp = selected_emp_ref["data"]
        role_type = selected_emp_ref["role_type"]
        if not emp or role_type == "cashier": return

        if role_type == "cashier":
            show_snack("Cashier user credentials can be managed in User Settings.", DARK_RED)
            return

        name_field = ft.TextField(label="Full Name", width=300, value=emp["name"])
        emp_id_field = ft.TextField(label="Employee ID", width=300, value=emp.get("employee_id", ""))
        contact_field = ft.TextField(label="Contact Number", width=300, value=emp.get("contact", ""))
        err_txt = ft.Text("", size=11, color=DARK_RED)

        def save_edit(e):
            clean_name = name_field.value.strip() if name_field.value else ""
            if not clean_name:
                err_txt.value = "Name is required."
                err_txt.update()
                return

            def bg():
                try:
                    update_attendant(
                        auth,
                        attendant_id=emp["id"],
                        name=clean_name,
                        employee_id=emp_id_field.value or None,
                        contact=contact_field.value or None,
                    )
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack("Attendant details updated.", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    err_txt.value = str(ex)
                    err_txt.update()

            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text(f"Edit {emp['name']}", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, controls=[name_field, emp_id_field, contact_field, err_txt]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Save Changes", bgcolor=DARK_RED, color=WHITE, on_click=save_edit)
            ]
        )
        page.show_dialog(dlg)

    def open_delete_dialog():
        emp = selected_emp_ref["data"]
        role_type = selected_emp_ref["role_type"]
        if not emp or role_type == "cashier": return

        if role_type == "cashier":
            show_snack("Cashier user accounts cannot be deleted directly from this view.", DARK_RED)
            return

        def confirm_delete(e):
            def bg():
                try:
                    try:
                        delete_attendant(auth, attendant_id=emp["id"], force=False)
                    except Exception:
                        delete_attendant(auth, attendant_id=emp["id"], force=True)
                    
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack(f"Removed attendant {emp['name']}.", DARK_RED)
                    load_backend_data()
                except Exception as ex:
                    show_snack(str(ex), DARK_RED)
            page.update
            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Confirm Deletion"),
            content=ft.Text(f"Are you sure you want to remove attendant {emp['name']}?"),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Delete", bgcolor=DARK_RED, color=WHITE, on_click=confirm_delete)
            ]
        )
        page.show_dialog(dlg)

    def open_create_account_dialog():
        name_field = ft.TextField(label="Full Name", width=300, autofocus=True)
        email_field = ft.TextField(label="Email", width=300, keyboard_type=ft.KeyboardType.EMAIL)
        pw_field = ft.TextField(label="Password", width=300, password=True, can_reveal_password=True)
        pw2_field = ft.TextField(label="Confirm Password", width=300, password=True, can_reveal_password=True)
        err_txt = ft.Text("", size=11, color=DARK_RED)

        def save_account(e):
            name = (name_field.value or "").strip()
            email = (email_field.value or "").strip()
            pw = pw_field.value or ""
            if not name or not email or not pw:
                err_txt.value = "Name, email and password are required."
            elif "@" not in email or "." not in email.split("@")[-1]:
                err_txt.value = "Enter a valid email address."
            elif len(pw) < 8:
                err_txt.value = "Password must be at least 8 characters."
            elif pw != (pw2_field.value or ""):
                err_txt.value = "Passwords do not match."
            else:
                err_txt.value = ""
            if err_txt.value:
                err_txt.update()
                return

            def bg():
                try:
                    create_cashier_account(auth, name=name, email=email, password=pw)
                    page.pop_dialog()
                    show_snack(f"Created cashier account: {name}", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    err_txt.value = str(ex)
                    err_txt.update()

            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Create Cashier Account", weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, controls=[name_field, email_field, pw_field, pw2_field, err_txt]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Create", bgcolor=DARK_RED, color=WHITE, on_click=save_account)
            ]
        )
        page.show_dialog(dlg)

    def open_login_dialog():
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "attendant":
            return
        has_login = bool(emp.get("has_login"))

        username_field = ft.TextField(label="Username", width=300, value=emp.get("username") or "",
                                      hint_text="e.g. bruce", autofocus=not has_login)
        pw_field = ft.TextField(label="Password", width=300, password=True, can_reveal_password=True, autofocus=has_login)
        pw2_field = ft.TextField(label="Confirm Password", width=300, password=True, can_reveal_password=True)
        err_txt = ft.Text("", size=11, color=DARK_RED)

        def save_login(e):
            username = (username_field.value or "").strip().lower()
            pw = pw_field.value or ""
            if not re.fullmatch(r"[a-z0-9._-]{3,32}", username):
                err_txt.value = "Username: 3-32 characters, letters, numbers, . _ - only."
            elif len(pw) < 6:
                err_txt.value = "Password must be at least 6 characters."
            elif pw != (pw2_field.value or ""):
                err_txt.value = "Passwords do not match."
            else:
                err_txt.value = ""
            if err_txt.value:
                err_txt.update()
                return

            def bg():
                try:
                    set_attendant_login(auth, attendant_id=emp["id"], username=username, password=pw)
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack(f"Clock-in login saved for {emp['name']}.", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    err_txt.value = str(ex)
                    err_txt.update()

            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text(("Reset Password: " if has_login else "Set Clock-in Login: ") + emp["name"], weight=ft.FontWeight.BOLD),
            content=ft.Column(tight=True, spacing=10, controls=[
                ft.Text("Used on the QR clock-in page. Saving signs the attendant out of any phone.", size=12, color="#666666"),
                username_field, pw_field, pw2_field, err_txt,
            ]),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Save", bgcolor=DARK_RED, color=WHITE, on_click=save_login)
            ]
        )
        page.show_dialog(dlg)

    def open_reset_device_dialog():
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "attendant":
            return

        def confirm_reset(e):
            def bg():
                try:
                    reset_attendant_device(auth, attendant_id=emp["id"])
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack(f"Phone reset for {emp['name']}. Their next sign-in links the new phone.", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    page.pop_dialog()
                    show_snack(str(ex), DARK_RED)
            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Reset Registered Phone"),
            content=ft.Text(
                f"Unlink the phone registered to {emp['name']}? Use this for a new phone, a cleared or different "
                "browser. The next time they sign in on the QR page, the phone they use then becomes their registered "
                "phone, so only reset it once you have confirmed it is really them. Attendance records are kept."
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Reset phone", bgcolor=DARK_RED, color=WHITE, on_click=confirm_reset)
            ]
        )
        page.show_dialog(dlg)

    def open_remove_login_dialog():
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "attendant":
            return

        def confirm_remove(e):
            def bg():
                try:
                    remove_attendant_login(auth, attendant_id=emp["id"])
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack(f"Removed clock-in login of {emp['name']}.", GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    page.pop_dialog()
                    show_snack(str(ex), DARK_RED)
            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Remove Clock-in Login"),
            content=ft.Text(
                f"{emp['name']} will no longer be able to clock in or out with the QR code "
                "until you set a new login. Their attendance history is kept."
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Remove", bgcolor=DARK_RED, color=WHITE, on_click=confirm_remove)
            ]
        )
        page.show_dialog(dlg)

    def toggle_account_active():
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "cashier":
            return
        is_active = emp.get("is_active", emp.get("active", True))

        def run_toggle(e=None):
            def bg():
                try:
                    if is_active:
                        deactivate_user(auth, emp["id"])
                        msg = f"Deactivated {emp['name']}."
                    else:
                        reactivate_user(auth, emp["id"])
                        msg = f"Reactivated {emp['name']}."
                    if is_active:
                        page.pop_dialog()
                    close_profile_panel()
                    show_snack(msg, GREEN_SUCCESS)
                    load_backend_data()
                except Exception as ex:
                    show_snack(str(ex), DARK_RED)
            page.run_thread(bg)

        if not is_active:
            run_toggle()
            return

        dlg = ft.AlertDialog(
            title=ft.Text("Deactivate Account"),
            content=ft.Text(
                f"Deactivate {emp['name']}? They will be logged out and unable to sign in "
                "until the account is reactivated. Their sales history is kept."
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Deactivate", bgcolor=DARK_RED, color=WHITE, on_click=run_toggle)
            ]
        )
        page.show_dialog(dlg)

    def open_delete_account_dialog():
        emp = selected_emp_ref["data"]
        if not emp or selected_emp_ref["role_type"] != "cashier":
            return

        def confirm_delete_account(e):
            def bg():
                try:
                    delete_user(auth, emp["id"])
                    page.pop_dialog()
                    close_profile_panel()
                    show_snack(f"Deleted account {emp['name']}.", DARK_RED)
                    load_backend_data()
                except Exception as ex:
                    page.pop_dialog()
                    show_snack(str(ex), DARK_RED)
            page.run_thread(bg)

        dlg = ft.AlertDialog(
            title=ft.Text("Delete Account"),
            content=ft.Text(
                f"Permanently delete {emp['name']}'s account? This cannot be undone. "
                "If you only want to block access, use Deactivate instead."
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Delete", bgcolor=DARK_RED, color=WHITE, on_click=confirm_delete_account)
            ]
        )
        page.show_dialog(dlg)

    def go_dashboard(e):
        from pages.admin_dashboard import dashboard_page
        page.controls.clear()
        page.add(dashboard_page(page, auth))
        page.update()

    def go_logout(e):
        auth.clear()
        page.controls.clear()
        from admin import build_login_view
        page.add(build_login_view(page, auth))
        page.update()

    add_btn = ft.Button(
        content=ft.Row([
            ft.Icon(ft.Icons.ADD, size=16, color=WHITE),
            ft.Text("ADD ATTENDANT", color=WHITE, size=12, weight=ft.FontWeight.BOLD),
        ], spacing=6, tight=True),
        bgcolor=DARK_RED, height=40,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6)),
        on_click=lambda _: open_add_dialog()
    )

    create_btn = ft.Button(
        content=ft.Row([
            ft.Icon(ft.Icons.PERSON_ADD, size=16, color=WHITE),
            ft.Text("CREATE ACCOUNT", color=WHITE, size=12, weight=ft.FontWeight.BOLD),
        ], spacing=6, tight=True),
        bgcolor=DARK_RED, height=40,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6)),
        on_click=lambda _: open_create_account_dialog()
    )

    header = ft.Container(
        content=ft.Row([
            ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color=WHITE, on_click=go_dashboard),
            ft.Text("Employees", color=WHITE, size=22, weight=ft.FontWeight.BOLD),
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
            ft.Text("GAStoKITA", color=WHITE, size=12),
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, color=WHITE, size=18), ft.Text(auth.get("name","ADMIN"), color=WHITE, size=13, weight=ft.FontWeight.BOLD)], spacing=4),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        bgcolor=DARK_RED, padding=ft.Padding.symmetric(vertical=14, horizontal=24),
    )

    accounts_column = ft.Column(
        controls=[
            ft.Row([
                ft.Icon(ft.Icons.POINT_OF_SALE, size=20, color=DARK_RED),
                ft.Text("CASHIERS", size=15, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
            ], spacing=8),
            ft.Container(height=4),
            cashiers_row,
            ft.Container(height=16),
            ft.Divider(color="#D0D0D0", height=1),
            ft.Container(height=16),
            ft.Row([
                ft.Icon(ft.Icons.LOCAL_GAS_STATION, size=20, color=DARK_RED),
                ft.Text("PUMP ATTENDANTS", size=15, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
            ], spacing=8),
            ft.Container(height=4),
            attendants_row,
        ],
        spacing=0,
        expand=True,
        scroll=ft.ScrollMode.ADAPTIVE
    )

    body = ft.Container(
        expand=True, padding=24,
        content=ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        ft.Text("Staff", size=16, weight=ft.FontWeight.BOLD, color=TEXT_DARK),
                        ft.Row([create_btn, add_btn], spacing=10)
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                ),
                ft.Container(height=16),
                ft.Row(
                    controls=[
                        accounts_column,
                        details_panel
                    ],
                    spacing=24,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    expand=True
                )
            ],
            spacing=0,
            expand=True
        )
    )

    load_backend_data()

    return ft.Column(controls=[header, body, footer], spacing=0, expand=True)