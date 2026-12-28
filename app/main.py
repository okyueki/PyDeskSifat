import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from urllib.parse import quote
from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from app.core.config import DATA, load
from app.core.etl import connect
from app.core.web import templates

_AUTH_SQL = (
    "SELECT 1 ok FROM user "
    "WHERE id_user = AES_ENCRYPT(%s, 'nur') "
    "AND password = AES_ENCRYPT(%s, 'windi') LIMIT 1"
)
_COOKIE_NAME = "simrs_session"
_SESSION_TTL = 12 * 3600
_SECRET_ENV = os.getenv("SESSION_SECRET", "")
if not _SECRET_ENV:
    logging.warning("SESSION_SECRET belum diatur di .env — sesi akan reset saat container restart")
_SECRET = _SECRET_ENV.encode() or secrets.token_bytes(32)
_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"
_MAX_GAGAL_LOGIN = 5
_JENDELA_LOCK = 60
_GAGAL_LOGIN: dict[tuple[str, str], list[float]] = {}


def cek_terkunci(kunci: tuple[str, str], now: float | None = None) -> bool:
    t = time.time() if now is None else now
    riwayat = [ts for ts in _GAGAL_LOGIN.get(kunci, ()) if t - ts < _JENDELA_LOCK]
    if riwayat:
        _GAGAL_LOGIN[kunci] = riwayat
    else:
        _GAGAL_LOGIN.pop(kunci, None)
    return len(riwayat) >= _MAX_GAGAL_LOGIN


def catat_gagal_login(kunci: tuple[str, str], now: float | None = None):
    t = time.time() if now is None else now
    riwayat = [ts for ts in _GAGAL_LOGIN.get(kunci, ()) if t - ts < _JENDELA_LOCK]
    riwayat.append(t)
    _GAGAL_LOGIN[kunci] = riwayat


def reset_gagal_login(kunci: tuple[str, str]):
    _GAGAL_LOGIN.pop(kunci, None)


def cek_user_khanza(username: str, password: str, connector=None) -> bool:
    """Verifikasi login langsung ke tabel user Khanza (read-only, tanpa mengambil password)."""
    if not username or not password:
        return False
    if connector is None:
        conn = connect(
            user=os.getenv("AUTH_DB_USER") or None,
            password=os.getenv("AUTH_DB_PASS") or None,
        )
    else:
        conn = connector()
    try:
        with conn.cursor() as cur:
            cur.execute(_AUTH_SQL, (username, password))
            return cur.fetchone() is not None
    finally:
        conn.close()


def buat_token(username: str, ttl: int = _SESSION_TTL, now: int | None = None, secret: bytes = _SECRET) -> str:
    exp = int(time.time() if now is None else now) + ttl
    user_b64 = base64.urlsafe_b64encode(username.encode("utf-8")).decode("ascii")
    payload = f"{user_b64}.{exp}"
    sig = hmac.new(secret, payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def cek_token(token: str, now: int | None = None, secret: bytes = _SECRET) -> str | None:
    if not token or token.count(".") != 2:
        return None
    user_b64, exp_str, sig = token.split(".")
    payload = f"{user_b64}.{exp_str}"
    expected = hmac.new(secret, payload.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        exp = int(exp_str)
        if (time.time() if now is None else now) > exp:
            return None
        return base64.urlsafe_b64decode(user_b64.encode("ascii")).decode("utf-8")
    except Exception:
        return None


def _safe_next(url: str) -> str:
    return url if url.startswith("/") and not url.startswith("//") else "/"


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def session_guard(request: Request, call_next):
    path = request.url.path
    if path in ("/login", "/logout"):
        return await call_next(request)
    user = cek_token(request.cookies.get(_COOKIE_NAME, ""))
    if not user:
        nxt = quote(path + (f"?{request.url.query}" if request.url.query else ""), safe="/?=&")
        return RedirectResponse(f"/login?next={nxt}", status_code=303)
    request.state.user = user
    return await call_next(request)


@app.get("/login")
def login_page(request: Request, next: str = "/"):
    if cek_token(request.cookies.get(_COOKIE_NAME, "")):
        return RedirectResponse(_safe_next(next), status_code=303)
    return templates.TemplateResponse(request, "core/login.html", {"error": "", "username": "", "next_url": _safe_next(next)})


@app.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/")):
    nxt = _safe_next(next)
    user_clean = username.strip()
    kunci = (request.client.host if request.client else "unknown", user_clean.lower())
    if cek_terkunci(kunci):
        return templates.TemplateResponse(
            request, "core/login.html",
            {"error": "Terlalu banyak percobaan gagal. Tunggu 1 menit lalu coba lagi.", "username": user_clean, "next_url": nxt},
            status_code=429,
        )
    try:
        valid = cek_user_khanza(user_clean, password)
    except Exception as exc:
        logging.warning("Gagal memverifikasi login ke database Khanza: %s", exc)
        return templates.TemplateResponse(
            request, "core/login.html",
            {"error": "Database Khanza sedang tidak terjangkau. Coba lagi sebentar.", "username": user_clean, "next_url": nxt},
            status_code=503,
        )
    if not valid:
        catat_gagal_login(kunci)
        return templates.TemplateResponse(
            request, "core/login.html",
            {"error": "ID User atau password Khanza salah.", "username": user_clean, "next_url": nxt},
            status_code=401,
        )
    reset_gagal_login(kunci)
    resp = RedirectResponse(nxt, status_code=303)
    resp.set_cookie(
        _COOKIE_NAME,
        buat_token(user_clean),
        httponly=True,
        samesite="lax",
        secure=_COOKIE_SECURE,
        max_age=_SESSION_TTL,
    )
    return resp


@app.post("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(_COOKIE_NAME)
    return resp


menu = []
for name, mod in load("router"):
    app.include_router(mod.router, prefix=f"/{name}")
    meta = getattr(mod, "MODULE_META", {})
    menu.append({
        "name": name,
        "data_dir": meta.get("data_dir", name),
        "url": f"/{name}/",
        "title": mod.TITLE,
        "kode": meta.get("kode", name.upper()),
        "ringkasan": meta.get("ringkasan", f"Modul analisa {mod.TITLE}."),
        "indikator": meta.get("indikator", []),
    })
_urutan_menu = {"integrasi": 0, "farmasi": 1, "keuangan": 2, "sdm": 3, "pemantauan": 4}
menu.sort(key=lambda item: _urutan_menu.get(item["name"], len(_urutan_menu)))
templates.env.globals["menu"] = menu


@app.get("/")
def home(request: Request):
    kartu = []
    for m in menu:
        folder = DATA / m["data_dir"]
        siap = folder.exists() and any(folder.glob("*.parquet"))
        kartu.append({**m, "siap": siap})
    return templates.TemplateResponse(request, "core/home.html", {"menu": kartu})
