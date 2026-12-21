import os
import time
import flet as ft
from pages.sidebar import Sidebar
from pages.c_api_client import save_receipt_pdf
from pages.receipt import build_items_list

RED = "#8B0000"
LIGHT_GRAY = "#E9E9E9"
CARD_GRAY = "#D9D9D9"
GREEN_BUTTON = "#118C4F"


PRINTER_NAME = "XP-58H"
PRINTER_MODE = os.getenv("PRINTER_MODE", "auto")
BT_COM_PORT = os.getenv("BT_PRINTER_COM", "COM6")
BT_MAC = os.getenv("BT_PRINTER_MAC", "")
BT_CHANNEL = int(os.getenv("BT_PRINTER_CHANNEL", "1"))
BT_CHUNK_SIZE = 512


def log_print_error(msg: str):
    try:
        import datetime
        base = os.path.join(os.getenv("LOCALAPPDATA") or os.path.expanduser("~"), "GAStoKITA")
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "print.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except Exception:
        pass

class _EscBuf:

    def __init__(self):
        self.buf = bytearray(b"\x1b@")

    def set(self, align="left", bold=False, width=1, height=1):
        a = {"left": 0, "center": 1, "right": 2}.get(align, 0)
        w = max(1, min(int(width), 8))
        h = max(1, min(int(height), 8))
        self.buf += b"\x1ba" + bytes([a])
        self.buf += b"\x1bE" + bytes([1 if bold else 0])
        self.buf += b"\x1d!" + bytes([((w - 1) << 4) | (h - 1)])

    def text(self, s: str):
        self.buf += s.encode("cp437", errors="replace")

    def cut(self):
        self.buf += b"\n\n\n\n" + b"\x1dV\x42\x00"

    @property
    def output(self) -> bytes:
        return bytes(self.buf)


def check_printer(name=PRINTER_NAME):
    try:
        import win32com.client
        wmi = win32com.client.GetObject("winmgmts:")
        for p in wmi.ExecQuery(f"Select * from Win32_Printer where Name='{name}'"):
            return not p.WorkOffline
        return False
    except Exception as e:
        print(f"WMI check fail, attempting print anyway: {e}")
        return True


def build_receipt_bytes(payload: dict) -> bytes:
    p = _EscBuf()

    p.set(align='center', bold=True, width=2, height=2)
    p.text("U-Fuel\n")
    p.set(align='center', bold=False, width=1, height=1)
    p.text("GAStoKITA Receipt\n")
    p.text("------------------------------\n")
    p.set(align='left')

    items = payload.get("items", [])
    if items:
        for item in items:
            p.text(f"{item}\n")
    else:
        line = f"{payload.get('label','')} {payload.get('details','')}".strip()
        p.text(f"{line}\n")

    if payload.get("discount"):
        p.text(f"Subtotal: P{payload.get('subtotal',0):.2f}\n")
        p.text(f"{payload.get('discount_label') or 'Discount'}: -P{payload.get('discount',0):.2f}\n")

    if payload.get("gcash"):
        p.text(f"Total:    P{payload.get('grand_total',0):.2f}\n")
        p.text(f"GCash:    P{payload.get('gcash',0):.2f}\n")
        p.text(f"Cash due: P{payload.get('total',0):.2f}\n")
        p.text(f"Cash paid: P{payload.get('paid',0):.2f}\n")
    else:
        p.text(f"Due:  P{payload.get('total',0):.2f}\n")
        p.text(f"Paid: P{payload.get('paid',0):.2f}\n")
    p.set(align='center', bold=True, width=2, height=2)
    p.text(f"\nP {payload.get('change',0):.2f}\n")
    p.set(align='center', bold=True, width=1, height=1)
    p.text("CHANGE\n\n")
    p.set(align='center')
    p.text("Thank you!\n")
    p.text("------------------------------\n")
    p.cut()

    return p.output

def _chunks(data: bytes, size: int = BT_CHUNK_SIZE):
    for i in range(0, len(data), size):
        yield data[i:i + size]

def _send_bluetooth_serial(data: bytes, port: str):
    import serial

    with serial.Serial(port, baudrate=9600, timeout=3, write_timeout=10) as ser:
        for chunk in _chunks(data):
            ser.write(chunk)
            ser.flush()
            time.sleep(0.05)
        time.sleep(0.5)

def _send_bluetooth_socket(data: bytes, mac: str, channel: int):
    import socket

    s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    s.settimeout(10)
    try:
        s.connect((mac, channel))
        for chunk in _chunks(data):
            s.sendall(chunk)
            time.sleep(0.05)
        time.sleep(0.5)
    finally:
        s.close()


def print_receipt_bluetooth(payload: dict):
    data = build_receipt_bytes(payload)
    errors = []

    if BT_COM_PORT:
        try:
            _send_bluetooth_serial(data, BT_COM_PORT)
            return
        except Exception as e:
            errors.append(f"COM port {BT_COM_PORT}: {e}")

    if BT_MAC:
        try:
            _send_bluetooth_socket(data, BT_MAC, BT_CHANNEL)
            return
        except Exception as e:
            errors.append(f"RFCOMM {BT_MAC}: {e}")

    if not errors:
        raise Exception("Bluetooth printer not configured (set BT_COM_PORT or BT_MAC)")
    raise Exception("Bluetooth print failed - " + "; ".join(errors))


def _send_usb_raw(data: bytes, printer_name: str):
    import win32print

    h = win32print.OpenPrinter(printer_name)
    try:
        win32print.StartDocPrinter(h, 1, ("Receipt", None, "RAW"))
        try:
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, data)
            win32print.EndPagePrinter(h)
        finally:
            win32print.EndDocPrinter(h)
    finally:
        win32print.ClosePrinter(h)


def print_receipt_usb(payload: dict, printer_name: str = PRINTER_NAME):
    if not check_printer(printer_name):
        raise Exception("Printer offline or USB unplugged")

    data = build_receipt_bytes(payload)
    _send_usb_raw(data, printer_name)


def print_receipt_locally(payload: dict, printer_name: str = PRINTER_NAME, mode: str = None) -> str:
    mode = (mode or PRINTER_MODE or "auto").lower()

    methods = []
    if mode in ("auto", "bluetooth") and (mode == "bluetooth" or BT_COM_PORT or BT_MAC):
        methods.append(("Bluetooth", lambda: print_receipt_bluetooth(payload)))
    if mode in ("auto", "usb"):
        methods.append(("USB", lambda: print_receipt_usb(payload, printer_name)))

    if not methods:
        raise Exception(f"No printer method available for mode '{mode}'")

    errors = []
    for name, fn in methods:
        try:
            fn()
            return name
        except Exception as e:
            print(f"{name} print failed: {e}")
            log_print_error(f"{name} print failed: {e}")
            errors.append(f"{name}: {e}")

    raise Exception(" | ".join(errors))


def build_change_page(page: ft.Page, auth: dict, transaction: dict = None, paid: float = 0, change: float = 0, sale=None, tx_type="fuel"):
    page.title = "Change"
    page.bgcolor = LIGHT_GRAY
    page.padding = 0

    sidebar = Sidebar(page, auth, active="pos")

    def show_snack(msg, color=RED):
        snack = ft.SnackBar(content=ft.Text(msg, color="white"), bgcolor=color, open=True)
        page.overlay.append(snack)
        page.update()

    s = sale[0] if isinstance(sale, list) and sale else sale

    ref_no = ""
    if isinstance(s, dict):
        ref_no = (
            s.get('receipt_no') or 
            s.get('transaction_ref') or 
            s.get('receipt_number') or 
            s.get('gcash_ref_no') or ""
        )
        if not ref_no and 'id' in s:
            prefix = "F" if tx_type == "fuel" else "O"
            ref_no = f"{prefix}-{s['id']:06d}"

    tx = transaction or {}
    if isinstance(tx, list):
        tx = tx[0] if tx and isinstance(tx[0], dict) else {}

    raw_label = tx.get('label', '') if isinstance(tx, dict) else ""
    raw_details = tx.get('details', '') if isinstance(tx, dict) else ""

    clean_details = (
        raw_details
        .replace("GCash PAID - ", "")
        .replace("GCash PAID", "")
        .replace('₱', 'P')
        .replace('?', '')
        .strip()
    )
    clean_label = raw_label.replace('₱', 'P').strip()

    discount_amt = float(tx.get("discount_amount", 0) or 0) if isinstance(tx, dict) else 0.0
    discount_label = (tx.get("discount_label") or "Discount").replace('₱', 'P') if discount_amt > 0 else ""
    is_split = isinstance(tx, dict) and tx.get("payment_method") == "split"
    gcash_part = float(tx.get("gcash_amount", 0) or 0) if is_split else 0.0
    cash_due = float(tx.get("total", 0) or 0) if isinstance(tx, dict) else 0.0
    grand_total = float(tx.get("grand_total", cash_due + gcash_part) or 0) if is_split else cash_due
    subtotal_amt = float(tx.get("subtotal", grand_total + discount_amt) or 0) if discount_amt > 0 else grand_total

    items_list = build_items_list(s, auth)

    def on_print(e):
        print_err = ""
        try:
            payload = {
                "label": "" if items_list else clean_label,
                "details": "" if items_list else clean_details,
                "total": float(tx.get('total', 0) if isinstance(tx, dict) else 0),
                "paid": paid,
                "change": change,
                "items": items_list,
                "discount": discount_amt,
                "discount_label": discount_label,
                "subtotal": subtotal_amt,
                "gcash": gcash_part,
                "grand_total": grand_total,
            }
            
            method = print_receipt_locally(payload, printer_name=PRINTER_NAME)
            show_snack(f"Printed successfully ({method})", color=GREEN_BUTTON)
            return

        except Exception as err:
            print(f"Local printer failed, falling back to PDF download: {err}")
            print_err = str(err)
            log_print_error(f"Local printer failed, falling back to PDF: {err}")

        if not sale:
            show_snack("Printer unavailable & no sale data found for PDF", color=RED)
            return

        try:
            sale_id = s.get('id') or s.get('sale_id') or ref_no or "1"
            receipt_no = ref_no or f"TEMP-{sale_id}"
            
            path = save_receipt_pdf(auth, sale_id, receipt_no, tx_type)
            reason = f" ({print_err[:90]})" if print_err else ""
            show_snack(f"Printer failed{reason} - Receipt saved to {path}", color=GREEN_BUTTON)
        except Exception as pdf_err:
            show_snack(f"Failed to generate PDF: {pdf_err}", color=RED)

    def on_done(e):
        from pages.select_pa import pa_selection
        page.clean()
        page.add(pa_selection(page, auth))
        page.update()

    display_text = ", ".join(items_list) if items_list else f"{clean_label} {clean_details}".strip()

    extra_rows = []
    if discount_amt > 0:
        extra_rows.append(ft.Text(f"Subtotal: ₱{subtotal_amt:.2f}", size=17))
        extra_rows.append(ft.Text(f"{discount_label}: -₱{discount_amt:.2f}", size=17, weight=ft.FontWeight.BOLD, color=GREEN_BUTTON))
    if is_split:
        extra_rows.append(ft.Text(f"GCash: ₱{gcash_part:.2f}", size=17, color="#007CFF"))

    header = ft.Container(
        bgcolor=RED, height=100, padding=20,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(spacing=10, controls=[
                    sidebar.menu_button(),
                    ft.Text("GAStoKITA", size=28, weight=ft.FontWeight.BOLD, color="white")
                ]),
                ft.Row(spacing=15, vertical_alignment=ft.CrossAxisAlignment.CENTER, controls=[
                    ft.Text("U-Fuel", size=28, weight=ft.FontWeight.BOLD, color="white"),
                    ft.Container(width=70, height=70, bgcolor="white", border_radius=12,
                        content=ft.Image(src="u-fuel_logo.jpg", fit=ft.BoxFit.CONTAIN))
                ])
            ]))

    footer = ft.Container(height=80, bgcolor=RED)

    change_dialog = ft.Container(
        width=500, height=380, bgcolor=CARD_GRAY, border_radius=20,
        border=ft.Border.all(1.5, ft.Colors.BLACK87),
        content=ft.Stack(
            controls=[
                ft.Container(width=420, height=220, bgcolor=ft.Colors.WHITE, border_radius=15,
                    border=ft.Border.all(1.5, ft.Colors.BLACK87), left=40, top=80,
                    alignment=ft.Alignment(0, 0),
                    padding=15,
                    content=ft.Column(
                        alignment=ft.MainAxisAlignment.CENTER,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=5,
                        controls=[
                            ft.Text(display_text, size=17, color="black", text_align=ft.TextAlign.CENTER, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                            *extra_rows,
                            ft.Text(f"Paid: ₱{paid:.2f}", size=17),
                            ft.Text(f"{'Cash due' if is_split else 'Due'}: ₱{float(tx.get('total',0)):.2f}" if tx else "", size=17),
                        ]
                    )
                ),
                ft.Container(width=180, height=75, bgcolor=RED, border_radius=15, left=160, top=2.5,
                    alignment=ft.Alignment(0, 0),
                    content=ft.Column(alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=0, controls=[
                        ft.Text(f"₱ {change:.2f}", size=24, weight=ft.FontWeight.BOLD, color="white"),
                        ft.Text("CHANGE", size=16, weight=ft.FontWeight.BOLD, color="white"),
                    ])
                ),
                ft.Container(
                    width=500, left=0, top=310,
                    alignment=ft.Alignment(0, 0),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=15,
                        controls=[
                            ft.Container(
                                width=110, height=45, bgcolor=GREEN_BUTTON,
                                border_radius=8, ink=True, on_click=on_done,
                                alignment=ft.Alignment(0, 0),
                                content=ft.Text("Done", size=20, weight=ft.FontWeight.BOLD, color="white")
                            ),
                            ft.Container(
                                width=130, height=45, bgcolor="#0F3057",
                                border_radius=8, ink=True, on_click=on_print,
                                alignment=ft.Alignment(0, 0),
                                content=ft.Text("Print Receipt", color="white", weight=ft.FontWeight.BOLD)
                            ),
                        ]
                    )
                ),
            ]
        )
    )

    body_content = ft.Container(expand=True, bgcolor=ft.Colors.WHITE, alignment=ft.Alignment(0, 0), content=change_dialog)

    return sidebar.wrap(ft.Column(spacing=0, expand=True, controls=[header, body_content, footer]))