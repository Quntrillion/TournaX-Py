import socketio
from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from app.config import settings
from app.database import init_db
from app.core.middleware import log_requests
from app.websocket.manager import sio

from app.routers import (
    health, auth, games, push, ai, leaderboard, storage,
    referral, wallet, groups, users, admin, matches, posts, auctions, store,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    from app.services.scheduler import start_scheduler
    scheduler = start_scheduler()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(
    title="Tournax API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.middleware("http")(log_requests)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    # If detail is already {"error": ...} dict, unwrap and return it directly
    if isinstance(detail, dict) and "error" in detail:
        content = detail
    elif isinstance(detail, str):
        content = {"error": detail}
    else:
        content = {"error": str(detail)}
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    msg = errors[0]["msg"] if errors else "Validation error"
    return JSONResponse(status_code=422, content={"error": msg})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"error": "Internal server error"})


PREFIX = "/api"

for router_module in [
    health, auth, games, push, ai, leaderboard, storage,
    referral, wallet, groups, users, admin, matches, posts, auctions, store,
]:
    app.include_router(router_module.router, prefix=PREFIX)

socket_app = socketio.ASGIApp(sio, other_asgi_app=app, socketio_path="/api/socket.io")

application = socket_app
