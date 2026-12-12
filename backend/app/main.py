import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse

from app.config import get_settings
from app.db import init_db, session_scope
from app.followups import scan
from app.paths import FRONTEND_DIST
from app.routes.approvals import router as approvals_router
from app.routes.cases import router as cases_router
from app.routes.meta import router as meta_router
from app.routes.tickets import router as tickets_router
from app.timeutil import utcnow


async def _followup_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=get_settings().followup_interval_seconds)
            return
        except asyncio.TimeoutError:
            pass
        try:
            with session_scope() as session:
                scan(session, now=utcnow(), stale_after_seconds=get_settings().followup_stale_seconds)
        except Exception:
            continue


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    stop = asyncio.Event()
    task = asyncio.create_task(_followup_loop(stop))
    yield
    stop.set()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Casework", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(meta_router)
app.include_router(cases_router)
app.include_router(approvals_router)
app.include_router(tickets_router)


@app.get("/")
def index():
    page = FRONTEND_DIST / "index.html"
    if page.exists():
        return FileResponse(page)
    return PlainTextResponse("frontend not built")


@app.get("/{asset_path:path}")
def assets(asset_path: str):
    if asset_path.startswith("api"):
        raise HTTPException(status_code=404, detail="not found")
    candidate = FRONTEND_DIST / asset_path
    if candidate.is_file():
        return FileResponse(candidate)
    page = FRONTEND_DIST / "index.html"
    if page.exists():
        return FileResponse(page)
    raise HTTPException(status_code=404, detail="not found")
