import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from app.api import api_router
from app.core.config import load
from app.core.etl import connect

_UI_DIST = Path("app/static/ui")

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


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)


def _is_protected_backend_path(path: str) -> bool:
    return (
        path.startswith("/api/")
        or "/export/" in path
        or path.startswith("/farmasi/draft")
        or path.startswith("/farmasi/perencanaan")
        or path.startswith("/integrasi/keputusan")
        or path.startswith("/pemantauan/tindak-lanjut")
    )


@app.middleware("http")
async def session_guard(request: Request, call_next):
    path = request.url.path
    if path in ("/api/login", "/api/logout"):
        return await call_next(request)
    user = cek_token(request.cookies.get(_COOKIE_NAME, ""))
    if user:
        request.state.user = user
    elif _is_protected_backend_path(path):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    response = await call_next(request)
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


menu = []
for name, mod in load("router"):
    app.include_router(mod.router, prefix=f"/{name}")
    meta = getattr(mod, "MODULE_META", {})
    menu.append({
        "name": name,
        "data_dir": meta.get("data_dir", name),
        "url": f"/{name}",
        "title": mod.TITLE,
        "kode": meta.get("kode", name.upper()),
        "ringkasan": meta.get("ringkasan", f"Modul analisa {mod.TITLE}."),
        "indikator": meta.get("indikator", []),
    })
_urutan_menu = {"integrasi": 0, "farmasi": 1, "keuangan": 2, "sdm": 3, "pemantauan": 4}
menu.sort(key=lambda item: _urutan_menu.get(item["name"], len(_urutan_menu)))

app.include_router(api_router)

if (_UI_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_UI_DIST / "assets")), name="ui-assets")


@app.get("/{full_path:path}")
def spa_fallback(full_path: str = ""):
    if full_path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    index_file = _UI_DIST / "index.html"
    if not index_file.is_file():
        return JSONResponse(
            {"detail": "Build React belum tersedia. Jalankan npm run build di folder frontend/."},
            status_code=503,
        )
    candidate = (_UI_DIST / full_path).resolve()
    if full_path and candidate.is_file() and _UI_DIST.resolve() in candidate.parents:
        return FileResponse(str(candidate))
    return FileResponse(str(index_file), headers={"Cache-Control": "no-cache"})
