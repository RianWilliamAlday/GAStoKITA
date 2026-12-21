import ipaddress
import os
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlmodel import Session, select

from db.database import get_session, Attendant, Attendance, User
from services.auth import (
    SECRET_KEY, ALGORITHM, create_access_token, hash_password, verify_password, require_admin,
)

router = APIRouter(prefix="/clock", tags=["Attendant Clock-in"])

COOKIE_NAME = "gk_attendant"
ATTENDANT_TOKEN_DAYS = 365
OVERNIGHT_GRACE_HOURS = float(os.getenv("CLOCK_OVERNIGHT_GRACE_HOURS", "0"))
LAN_ONLY = os.getenv("CLOCK_LAN_ONLY", "true").lower() == "true"
MAX_FAILS = 5
FAIL_WINDOW_SECONDS = 300

_fails: dict[str, list[float]] = {}
_scan_lock = threading.Lock()
_STALE_NOTE = "Never clocked out - needs admin review"
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")
_bind_lock = threading.Lock()
DEVICE_MISMATCH_MSG = "This account is registered to another phone. Please contact the Admin to reset your device."
DEVICE_TAKEN_MSG = "This phone is already registered to another attendant. Please contact the Admin."

def require_station_network(request: Request):
    if not LAN_ONLY:
        return
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise HTTPException(403, "Clock-in is only available on the station network")
    if not (ip.is_private or ip.is_loopback):
        raise HTTPException(403, "Clock-in is only available on the station network")

def _device_id_from(request: Request) -> Optional[str]:
    did = (request.headers.get("x-device-id") or "").strip()
    return did if _DEVICE_ID_RE.match(did) else None

def get_current_attendant(request: Request, session: Session = Depends(get_session)) -> Attendant:
    exc = HTTPException(401, "Please sign in")
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise exc
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise exc
    sub = str(payload.get("sub", ""))
    if payload.get("typ") != "attendant" or not sub.startswith("att:"):
        raise exc
    try:
        att_id = int(sub[4:])
    except ValueError:
        raise exc
    att = session.get(Attendant, att_id)
    if not att or not att.is_active or not att.password_hash:
        raise exc
    if payload.get("pv") != att.password_hash[-12:]:
        raise exc
    if not att.device_id or payload.get("dev") != att.device_id:
        raise exc
    if _device_id_from(request) != att.device_id:
        raise HTTPException(403, DEVICE_MISMATCH_MSG)
    return att

def _open_shifts(session: Session, attendant_id: int) -> list[Attendance]:
    return list(session.exec(
        select(Attendance)
        .where(Attendance.attendant_id == attendant_id, Attendance.clock_out == None)
        .order_by(Attendance.clock_in.desc())
    ).all())

def _current_open(session: Session, attendant_id: int, now: datetime) -> Optional[Attendance]:
    for rec in _open_shifts(session, attendant_id):
        if rec.clock_in.date() == now.date():
            return rec
        if OVERNIGHT_GRACE_HOURS > 0 and (now - rec.clock_in) < timedelta(hours=OVERNIGHT_GRACE_HOURS):
            return rec
    return None

def _fmt(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")

def _payload(att: Attendant, state: str, rec: Attendance, just_clocked_in: bool = False) -> dict:
    return {
        "name": att.name,
        "state": state,                      
        "just_clocked_in": just_clocked_in, 
        "since": _fmt(rec.clock_in),
        "clock_out": _fmt(rec.clock_out) if rec.clock_out else None,
        "hours": rec.hours_worked,
    }

def _fail_key(request: Request, username: str) -> str:
    ip = request.client.host if request.client else "?"
    return f"{ip}|{username}"

class LoginRequest(BaseModel):
    username: str
    password: str

@router.post("/api/login", dependencies=[Depends(require_station_network)])
def attendant_login(data: LoginRequest, request: Request, response: Response, session: Session = Depends(get_session)):
    did = _device_id_from(request)
    if not did:
        raise HTTPException(400, "This browser could not be identified. Reload the page and try again.")
    username = data.username.strip().lower()
    key = _fail_key(request, username)
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW_SECONDS]
    _fails[key] = recent
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, "Too many wrong attempts. Wait a few minutes and try again.")

    att = session.exec(select(Attendant).where(Attendant.username == username)).first()
    ok = bool(att and att.password_hash and att.is_active and verify_password(data.password, att.password_hash))
    if not ok:
        recent.append(now)
        _fails[key] = recent
        raise HTTPException(401, "Wrong username or password")

    _fails.pop(key, None)

    with _bind_lock:
        session.refresh(att)
        if att.device_id is None:
            owner = session.exec(select(Attendant).where(Attendant.device_id == did)).first()
            if owner and owner.id != att.id:
                raise HTTPException(403, DEVICE_TAKEN_MSG)
            att.device_id = did
            att.device_registered_at = datetime.now()
            session.add(att)
            session.commit()
        elif att.device_id != did:
            raise HTTPException(403, DEVICE_MISMATCH_MSG)

    token = create_access_token(
        {"sub": f"att:{att.id}", "typ": "attendant", "pv": att.password_hash[-12:], "dev": did},
        expires_delta=timedelta(days=ATTENDANT_TOKEN_DAYS),
    )
    response.set_cookie(
        COOKIE_NAME, token, max_age=ATTENDANT_TOKEN_DAYS * 86400,
        httponly=True, samesite="lax", path="/clock",
    )
    return {"name": att.name}

@router.post("/api/scan", dependencies=[Depends(require_station_network)])
def attendant_scan(att: Attendant = Depends(get_current_attendant), session: Session = Depends(get_session)):
    with _scan_lock:
        now = datetime.now()

        current = _current_open(session, att.id, now)
        if current:
            return _payload(att, "clocked_in", current)

        start_of_day = datetime.combine(now.date(), datetime.min.time())
        closed_today = session.exec(
            select(Attendance)
            .where(Attendance.attendant_id == att.id, Attendance.clock_in >= start_of_day,
                   Attendance.clock_out != None)
            .order_by(Attendance.clock_in.desc())
        ).first()
        if closed_today:
            return _payload(att, "done", closed_today)

        for stale in _open_shifts(session, att.id):
            if _STALE_NOTE not in (stale.notes or ""):
                stale.notes = f"{stale.notes} | {_STALE_NOTE}" if stale.notes else _STALE_NOTE
                session.add(stale)

        rec = Attendance(attendant_id=att.id, clock_in=now, date=now.date(), notes="QR clock-in")
        session.add(rec)
        session.commit()
        session.refresh(rec)
        return _payload(att, "clocked_in", rec, just_clocked_in=True)

@router.post("/api/clock-out", dependencies=[Depends(require_station_network)])
def attendant_clock_out(att: Attendant = Depends(get_current_attendant), session: Session = Depends(get_session)):
    with _scan_lock:
        now = datetime.now()
        current = _current_open(session, att.id, now)
        if not current:
            raise HTTPException(400, "You are not clocked in. Scan the QR code again.")
        current.clock_out = now
        current.hours_worked = round((now - current.clock_in).total_seconds() / 3600.0, 2)
        current.notes = ((current.notes or "") + " | QR clock-out").strip(" |")
        session.add(current)
        session.commit()
        session.refresh(current)
        return _payload(att, "done", current)

class CredentialsRequest(BaseModel):
    username: str
    password: str

class AdminCloseRequest(BaseModel):
    clock_out_time: Optional[datetime] = None
    note: Optional[str] = None

_USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")

@router.get("/admin/attendants")
def admin_list_attendants(session: Session = Depends(get_session), admin: User = Depends(require_admin)):
    rows = session.exec(select(Attendant).order_by(Attendant.name)).all()
    return [
        {
            "id": a.id,
            "name": a.name,
            "is_active": a.is_active,
            "username": a.username,
            "has_login": bool(a.username and a.password_hash),
            "has_device": bool(a.device_id),
            "device_registered_at": a.device_registered_at.isoformat() if a.device_registered_at else None,
        }
        for a in rows
    ]

@router.put("/admin/attendants/{attendant_id}/credentials")
def admin_set_credentials(
    attendant_id: int,
    data: CredentialsRequest,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
):
    att = session.get(Attendant, attendant_id)
    if not att:
        raise HTTPException(404, "Attendant not found")
    username = data.username.strip().lower()
    if not _USERNAME_RE.match(username):
        raise HTTPException(400, "Username must be 3-32 characters: letters, numbers, . _ -")
    if len(data.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    taken = session.exec(
        select(Attendant).where(Attendant.username == username, Attendant.id != attendant_id)
    ).first()
    if taken:
        raise HTTPException(400, "That username is already used by another attendant")

    att.username = username
    att.password_hash = hash_password(data.password)
    att.updated_at = datetime.now()
    session.add(att)
    session.commit()
    return {"message": f"Login saved for {att.name}", "username": username}

@router.delete("/admin/attendants/{attendant_id}/credentials")
def admin_revoke_credentials(
    attendant_id: int,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
):
    att = session.get(Attendant, attendant_id)
    if not att:
        raise HTTPException(404, "Attendant not found")
    att.username = None
    att.password_hash = None
    att.device_id = None
    att.device_registered_at = None
    att.updated_at = datetime.now()
    session.add(att)
    session.commit()
    return {"message": f"Login removed for {att.name}"}

@router.delete("/admin/attendants/{attendant_id}/device")
def admin_reset_device(
    attendant_id: int,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
):
    att = session.get(Attendant, attendant_id)
    if not att:
        raise HTTPException(404, "Attendant not found")
    att.device_id = None
    att.device_registered_at = None
    att.updated_at = datetime.now()
    session.add(att)
    session.commit()
    return {"message": f"Device reset for {att.name}. The next login registers their phone."}

@router.post("/admin/shifts/{attendance_id}/close")
def admin_close_shift(
    attendance_id: int,
    data: AdminCloseRequest,
    session: Session = Depends(get_session),
    admin: User = Depends(require_admin),
):
    rec = session.get(Attendance, attendance_id)
    if not rec or rec.attendant_id is None:
        raise HTTPException(404, "Attendant shift not found")
    if rec.clock_out is not None:
        raise HTTPException(400, "This shift is already closed")

    now = datetime.now()
    out = data.clock_out_time or now
    if out.tzinfo is not None:
        out = out.astimezone().replace(tzinfo=None)
    if out < rec.clock_in:
        raise HTTPException(400, "Clock-out cannot be earlier than clock-in")
    if out > now + timedelta(minutes=1):
        raise HTTPException(400, "Clock-out cannot be in the future")

    rec.clock_out = out
    rec.hours_worked = round((out - rec.clock_in).total_seconds() / 3600.0, 2)
    marker = f"Closed by admin {admin.name}" + (f": {data.note}" if data.note else "")
    rec.notes = f"{rec.notes} | {marker}" if rec.notes else marker
    session.add(rec)
    session.commit()
    return {
        "message": "Shift closed",
        "attendance_id": rec.id,
        "clock_out": rec.clock_out.isoformat(),
        "hours_worked": rec.hours_worked,
    }

_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GAStoKITA - Attendant Clock-in</title>
<style>
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body {
    margin: 0; min-height: 100vh; display: flex; flex-direction: column;
    font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
    background: linear-gradient(160deg, #8B0000 0%, #A61E22 55%, #5c0000 100%);
    color: #fff;
  }
  header { padding: 18px 24px; font-size: 22px; font-weight: 700; letter-spacing: .5px; }
  header span { font-weight: 400; opacity: .85; font-size: 16px; margin-left: 8px; }
  main { flex: 1; display: flex; align-items: center; justify-content: center; padding: 24px; }
  .card {
    width: 100%; max-width: 420px; padding: 32px 26px; text-align: center;
    border-radius: 25px; background: rgba(255,255,255,.15);
    border: 1.2px solid rgba(255,255,255,.3);
    backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
    box-shadow: 0 10px 30px rgba(0,0,0,.25);
  }
  h1 { margin: 0 0 6px; font-size: 24px; }
  p.sub { margin: 0 0 22px; font-size: 14px; opacity: .9; }
  .icon { font-size: 60px; line-height: 1; margin-bottom: 10px; }
  .title { font-size: 24px; font-weight: 700; margin: 0 0 6px; }
  .detail { font-size: 17px; margin: 0 0 4px; }
  .hint { font-size: 13px; opacity: .85; margin: 16px 0 0; }
  label { display: block; text-align: left; font-size: 13px; margin: 12px 0 6px; opacity: .9; }
  input {
    width: 100%; padding: 14px; font-size: 16px; border-radius: 12px; border: none; outline: none;
    background: rgba(255,255,255,.95); color: #222;
  }
  button.main {
    width: 100%; margin-top: 22px; padding: 16px; font-size: 18px; font-weight: 700;
    border: none; border-radius: 14px; background: #fff; color: #8B0000; cursor: pointer;
  }
  button.main:disabled { opacity: .6; }
  .msg { margin-top: 16px; padding: 10px 14px; border-radius: 12px; font-size: 14px; background: rgba(0,0,0,.35); }
  .msg:empty { display: none; }
</style>
</head>
<body>
  <header>GAStoKITA<span>Attendant Clock-in</span></header>
  <main>
    <div class="card">
      <div id="loadingView"><p class="title">Checking...</p></div>

      <div id="loginView" hidden>
        <h1>First time here?</h1>
        <p class="sub">Sign in once. This phone will be linked to your account and remember you.</p>
        <form id="loginForm">
          <label for="username">Username</label>
          <input id="username" type="text" autocomplete="username" autocapitalize="none" autocorrect="off" required>
          <label for="password">Password</label>
          <input id="password" type="password" autocomplete="current-password" required>
          <button class="main" id="loginBtn" type="submit">Sign in</button>
        </form>
      </div>

      <div id="resultView" hidden>
        <div class="icon" id="icon"></div>
        <p class="title" id="title"></p>
        <p class="detail" id="who"></p>
        <p class="detail" id="detail"></p>
        <button class="main" id="outBtn" type="button" hidden>Clock out</button>
        <p class="hint" id="hint"></p>
      </div>

      <div id="errorView" hidden>
        <div class="icon">&#9888;</div>
        <p class="title" id="errTitle"></p>
        <button class="main" id="retryBtn" type="button">Try again</button>
      </div>

      <div class="msg" id="msg"></div>
    </div>
  </main>
<script>
(function () {
  var DEVICE_KEY = 'gastokita_device_id';
  function newDeviceId() {
    var b = new Uint8Array(16), i;
    if (window.crypto && window.crypto.getRandomValues) { window.crypto.getRandomValues(b); }
    else { for (i = 0; i < 16; i++) { b[i] = Math.floor(Math.random() * 256); } }
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    var h = [];
    for (i = 0; i < 16; i++) { h.push((b[i] + 256).toString(16).substr(1)); }
    return h.slice(0, 4).join('') + '-' + h.slice(4, 6).join('') + '-' + h.slice(6, 8).join('') + '-' +
           h.slice(8, 10).join('') + '-' + h.slice(10, 16).join('');
  }
  function getDeviceId() {
    try {
      var id = window.localStorage.getItem(DEVICE_KEY);
      if (!id || !/^[A-Za-z0-9-]{16,64}$/.test(id)) {
        id = newDeviceId();
        window.localStorage.setItem(DEVICE_KEY, id);
        if (window.localStorage.getItem(DEVICE_KEY) !== id) { return null; }
      }
      return id;
    } catch (e) { return null; }
  }
  var deviceId = getDeviceId();

  function $(id) { return document.getElementById(id); }
  var VIEWS = ['loadingView', 'loginView', 'resultView', 'errorView'];
  function show(name) { VIEWS.forEach(function (v) { $(v).hidden = (v !== name); }); }
  function msg(text) { $('msg').textContent = text || ''; }

  function api(path) {
    return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device-Id': deviceId }, credentials: 'same-origin' })
      .then(handle);
  }
  function handle(r) {
    return r.json().catch(function () { return {}; }).then(function (d) {
      if (!r.ok) {
        var e = new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong');
        e.status = r.status;
        throw e;
      }
      return d;
    });
  }
  function fail(e) {
    if (e.status === 401) { show('loginView'); return; }
    $('retryBtn').hidden = (e.status === 403);
    $('errTitle').textContent = e.status ? e.message : 'Cannot reach the station network. Connect to the station wifi and try again.';
    show('errorView');
  }

  function render(d) {
    msg('');
    $('who').textContent = d.name;
    $('outBtn').hidden = true;
    $('outBtn').disabled = false;
    if (d.state === 'clocked_in' && d.just_clocked_in) {
      $('icon').innerHTML = '&#10003;';
      $('title').textContent = "You're clocked in";
      $('detail').textContent = 'Since ' + d.since;
      $('hint').textContent = 'Scan this QR code again at the end of your shift to clock out.';
    } else if (d.state === 'clocked_in') {
      $('icon').innerHTML = '&#9201;';
      $('title').textContent = 'Clocked in since ' + d.since;
      $('detail').textContent = '';
      $('outBtn').hidden = false;
      $('hint').textContent = 'Only tap Clock out when your shift is finished.';
    } else {
      $('icon').innerHTML = '&#10003;';
      $('title').textContent = 'Clocked out at ' + d.clock_out;
      $('detail').textContent = d.since + ' to ' + d.clock_out + (d.hours != null ? '  |  ' + d.hours + ' h' : '');
      $('hint').textContent = 'Thank you! See you on your next shift.';
    }
    show('resultView');
  }

  function scan() {
    show('loadingView');
    return api('/clock/api/scan').then(render).catch(fail);
  }

  $('loginForm').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var btn = $('loginBtn');
    btn.disabled = true;
    msg('');
    fetch('/clock/api/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device-Id': deviceId }, credentials: 'same-origin',
      body: JSON.stringify({ username: $('username').value, password: $('password').value })
    }).then(handle)
      .then(function () { $('password').value = ''; return scan(); })
      .catch(function (e) {
        if (e.status === 403) { fail(e); return; }
        msg(e.status ? e.message : 'Cannot reach the station network.');
      })
      .then(function () { btn.disabled = false; });
  });

  $('outBtn').addEventListener('click', function () {
    if (!window.confirm('Clock out now?')) { return; }
    var btn = $('outBtn');
    btn.disabled = true;
    api('/clock/api/clock-out').then(render).catch(function (e) {
      btn.disabled = false;
      if (e.status === 401) { fail(e); return; }
      msg(e.message);
    });
  });

  $('retryBtn').addEventListener('click', scan);
  if (!deviceId) {
    $('retryBtn').hidden = true;
    $('errTitle').textContent = 'This browser cannot save data. Please open this page in your normal browser, not in private mode.';
    show('errorView');
  } else {
    scan();
  }
})();
</script>
</body>
</html>"""

@router.get("", response_class=HTMLResponse, include_in_schema=False, dependencies=[Depends(require_station_network)])
@router.get("/", response_class=HTMLResponse, include_in_schema=False, dependencies=[Depends(require_station_network)])
def clock_page():
    return HTMLResponse(_PAGE, headers={"Cache-Control": "no-store"})