import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request, WebSocket
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import db, stt, tts
from app.api import public, router
from app.auth import ApiError, origin_ok
from app.config import get_llm_config, settings
from app.session import Session

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_db()
    await asyncio.to_thread(stt.load)
    await asyncio.to_thread(tts.load)
    yield
    await db.close_db()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(public)
app.include_router(router)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


def _error(status: int, code: str, **extra) -> JSONResponse:
    return JSONResponse({"error": code, **extra}, status_code=status)


@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _error(exc.status, exc.code, **exc.extra)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Field names only: pydantic's error entries echo the submitted values.
    fields = sorted({".".join(str(p) for p in err["loc"][1:]) or "body" for err in exc.errors()})
    return _error(422, "invalid_input", fields=fields)


@app.exception_handler(psycopg.Error)
async def db_error(request: Request, exc: psycopg.Error) -> JSONResponse:
    log.warning("database error: %s", type(exc).__name__)
    return _error(503, "db_unavailable")


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if not request.url.path.startswith("/api"):
        # The page has its own addresses, such as /board: opened directly, they get the page.
        if exc.status_code == 404 and request.method == "GET" and "." not in request.url.path:
            return FileResponse(WEB_DIR / "index.html")
        return await http_exception_handler(request, exc)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error")
    return _error(exc.status_code, code)


LOCAL_HOSTS = ["localhost", "127.0.0.1", "server"]


def allowed_hosts(web_domain: str) -> list[str]:
    # An empty name in the list would allow an empty Host.
    return LOCAL_HOSTS + ([web_domain] if web_domain else [])


app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts(settings.web_domain))


@app.middleware("http")
async def origin_check(request: Request, call_next):
    # Every state-changing API call must come from this site: blocks cross-site forms.
    if request.url.path.startswith("/api") and request.method not in ("GET", "HEAD", "OPTIONS"):
        if not origin_ok(request.headers):
            return _error(403, "bad_origin")
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/health")
async def health() -> dict:
    db_ok = await db.ping()
    api_key = settings.llm_api_key  # used when the DB is down
    if db_ok:
        try:
            api_key = (await get_llm_config()).api_key
        except Exception:
            pass
    return {"db": "ok" if db_ok else "error", "llm": "ok" if api_key else "missing_key"}


@app.websocket("/xiaozhi/v1/")
async def xiaozhi(ws: WebSocket) -> None:
    # Browsers always send Origin, the board never does: a web page must not reach localhost.
    # No token here, so it must not answer on the domain, which is open to the home network.
    if "origin" in ws.headers or ws.url.hostname not in LOCAL_HOSTS:
        await ws.close()
        return
    await ws.accept()
    await Session(ws, ws.headers.get("device-id") or "unknown").run()


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
