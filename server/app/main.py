import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket

from app import db, stt, tts
from app.config import get_llm_config, settings
from app.session import Session

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_db()
    await asyncio.to_thread(stt.load)
    await asyncio.to_thread(tts.load)
    yield
    await db.close_db()


app = FastAPI(lifespan=lifespan)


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
    if "origin" in ws.headers:
        await ws.close()
        return
    await ws.accept()
    await Session(ws, ws.headers.get("device-id") or "unknown").run()
