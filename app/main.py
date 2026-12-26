"""Application entry point and HTTP routes."""

import re
import sqlite3
import traceback
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Path, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    StringConstraints,
)
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import obs, quotes, sips, history
from app.scheduler import Scheduler
from app.config import load_settings
from app.db import connect, init_db, is_busy
from app.errors import AppError, ErrorCode
from app.ledger import log_missing_purchases, user_ledger
from app.llm import build_assistant
from app.money import format_rupees
from app.price import build_price_service
from app.router import Chat

USER_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
UserId = Annotated[StrictStr, StringConstraints(pattern=USER_ID_PATTERN)]
MAX_MESSAGE_LENGTH = 2000
STATIC_DIR = FilePath(__file__).with_name("static")
# The pages load only their own files and talk only to this server.
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}


def _storable(value: str) -> str:
    """Refuse lone surrogates, which cannot be stored or sent back."""
    value.encode("utf-8")  # raises a ValueError subclass
    return value


_STATUS = {
    ErrorCode.QUOTE_NOT_FOUND: 404,
    ErrorCode.SIP_NOT_FOUND: 404,
    ErrorCode.QUOTE_EXPIRED: 409,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.INVALID_STATE: 409,
    ErrorCode.PRICE_UNAVAILABLE: 503,
}


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UserId
    amount_inr: StrictStr | None = None
    grams: StrictStr | None = None


class SipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UserId
    amount_inr: StrictStr
    frequency: Literal["daily", "weekly", "monthly"]
    start_date: StrictStr | None = None
    day_of_month: Annotated[StrictInt, Field(ge=1, le=31)] | None = None


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UserId
    message: Annotated[
        StrictStr,
        StringConstraints(min_length=1, max_length=MAX_MESSAGE_LENGTH),
        AfterValidator(_storable),
    ]
    message_id: (
        Annotated[
            StrictStr,
            StringConstraints(min_length=1, max_length=200),
            AfterValidator(_storable),
        ]
        | None
    ) = None
    # The quote or SIP proposal on the card the customer answered.
    confirm_ref: (
        Annotated[StrictStr, StringConstraints(pattern=r"^[A-Za-z0-9_]{1,64}$")] | None
    ) = None


class UserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UserId


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = load_settings()
    init_db(settings.database_path)
    obs.configure(
        settings.log_path,
        (
            settings.gemini_api_key,
            settings.openrouter_api_key,
            settings.meta_api_key,
            settings.gold_price_api_key,
        ),
    )
    obs.new_trace()
    app.state.settings = settings
    app.state.prices = build_price_service(settings)
    app.state.assistant = build_assistant(settings)
    _recover_log(settings.database_path, settings.log_path)
    scheduler = Scheduler(settings, app.state.prices)
    app.state.scheduler = scheduler
    scheduler.start()
    try:
        yield
    finally:
        scheduler.close()
        app.state.prices.close()


def _recover_log(database_path: str, log_path: str) -> None:
    logged = {
        item.get("txn_id")
        for item in obs.read_events(log_path)
        if item.get("event") in obs.PURCHASE_EVENTS
    }
    connection = connect(database_path)
    try:
        log_missing_purchases(connection, logged)
        turns = {
            r.get("original_trace_id", r.get("trace_id"))
            for r in obs.read_events(log_path)
            if r.get("event") in ("assistant_response", "turn_recovered")
        }
        history.recover(connection, turns)
    finally:
        connection.close()


app = FastAPI(
    title="Kuber.AI Digital Gold",
    version="1.0.0",
    description="**Payment is simulated.** Confirmed quotes and SIP instalments are "
    "recorded in the ledger; no real money moves and no real gold is bought.",
    lifespan=lifespan,
)


def _error(
    status: int,
    code: ErrorCode,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Every error: a stable code, a plain message and the trace_id. No internals."""
    obs.event("rejected", "warning", error_code=code, status=status)
    body = {"code": code, "message": message, "trace_id": obs.trace_id()}
    return JSONResponse(status_code=status, content={"error": body}, headers=headers)


class TraceMiddleware:
    """Give each request a trace_id and turn any crash into a safe JSON error."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        obs.new_trace()
        started = False

        async def tracked(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracked)
        except Exception as error:
            if is_busy(error):
                response = _error(
                    503,
                    ErrorCode.DATABASE_BUSY,
                    "The service is busy. Please retry the same request.",
                )
            else:
                # The type and place only: the message may hold private data.
                frame = traceback.extract_tb(error.__traceback__)[-1]
                obs.event(
                    "internal_error",
                    "error",
                    error_code=ErrorCode.INTERNAL_ERROR,
                    error=type(error).__name__,
                    where=f"{FilePath(frame.filename).name}:{frame.lineno}",
                )
                response = _error(
                    500,
                    ErrorCode.INTERNAL_ERROR,
                    "Something went wrong. Please retry the same request.",
                )
            if started:
                raise
            await response(scope, receive, send)


app.add_middleware(TraceMiddleware)


@app.exception_handler(AppError)
def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    return _error(_STATUS.get(error.code, 422), error.code, error.message)


@app.exception_handler(HTTPException)
def handle_http(request: Request, error: HTTPException) -> JSONResponse:
    code = {404: ErrorCode.NOT_FOUND, 405: ErrorCode.METHOD_NOT_ALLOWED}.get(
        error.status_code, ErrorCode.INVALID_REQUEST
    )
    return _error(error.status_code, code, str(error.detail), error.headers)


@app.exception_handler(RequestValidationError)
def handle_validation(request: Request, error: RequestValidationError) -> JSONResponse:
    body = error.body
    user = request.path_params.get("user_id")
    if user is None and isinstance(body, dict):
        user = body.get("user_id")
    if isinstance(user, str) and re.fullmatch(USER_ID_PATTERN, user):
        obs.set_user(user)
    fields = [
        "body"
        if item["type"] == "json_invalid"
        else str(item["loc"][-1]).encode("utf-8", "replace").decode()[:64]
        for item in error.errors()
    ]
    code = ErrorCode.INVALID_REQUEST
    if fields and all(name in ("amount_inr", "grams") for name in fields):
        code = ErrorCode.INVALID_AMOUNT
    if any(
        item["type"] == "string_too_long" and item["loc"][-1] == "message"
        for item in error.errors()
    ):
        code = ErrorCode.MESSAGE_TOO_LONG
    return _error(422, code, "Invalid or missing field: " + ", ".join(fields))


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    # One connection per request. FastAPI may run setup, route and teardown
    # on different threads.
    connection = connect(
        request.app.state.settings.database_path, check_same_thread=False
    )
    try:
        yield connection
    finally:
        connection.close()


Database = Annotated[sqlite3.Connection, Depends(get_db)]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
]


@app.get("/health")
def health(request: Request, conn: Database) -> dict:
    conn.execute("SELECT 1 FROM users LIMIT 1")
    chain = request.app.state.assistant.providers
    return {
        "status": "ok",
        "llm_provider": chain[0].name if chain else "none",
        "llm_model_configured": bool(chain),
    }


@app.get("/price")
def price(request: Request) -> dict:
    current = request.app.state.prices.current()
    return {
        "rate_inr_per_gram": format_rupees(current.rate),
        "rate_24k_inr_per_gram": format_rupees(current.rate),
        "rate_22k_inr_per_gram": (
            format_rupees(current.rate_22k) if current.rate_22k is not None else None
        ),
        "provider_delay_minutes": current.delay_seconds // 60,
        "gst_percent": "3",
        "source": current.source,
        "cached": current.cached,
        "fetched_at": current.fetched_at.isoformat(),
        "price_type": current.price_type,
        "currency": current.currency,
        "purity": current.purity,
        "source_timestamp": (
            current.source_timestamp.isoformat()
            if current.source_timestamp
            else None
        ),
    }


@app.get("/price/status")
def price_status(request: Request) -> dict:
    return request.app.state.prices.status()


@app.post("/quotes")
def post_quote(body: QuoteRequest, request: Request, conn: Database) -> dict:
    """Price a purchase. No money moves. Payment is simulated."""
    obs.set_user(body.user_id)
    state = request.app.state
    return quotes.create_quote(
        conn, state.settings, state.prices, body.user_id, body.amount_inr, body.grams
    )


@app.post("/quotes/{quote_id}/confirm")
def post_confirm(
    quote_id: str,
    body: UserRequest,
    request: Request,
    conn: Database,
    idempotency_key: IdempotencyKey,
) -> dict:
    """Record the purchase once. Payment is simulated."""
    obs.set_user(body.user_id)
    settings = request.app.state.settings
    return quotes.confirm_quote(
        conn,
        body.user_id,
        quote_id,
        idempotency_key,
        required_source=(
            settings.gold_price_provider
            if settings.app_env == "production"
            else None
        ),
    )


@app.get("/users/{user_id}/ledger")
def get_ledger(
    user_id: Annotated[str, Path(pattern=USER_ID_PATTERN)],
    conn: Database,
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> dict:
    obs.set_user(user_id)
    return user_ledger(conn, user_id, limit, offset)


@app.post("/sips")
def post_sip(
    body: SipRequest,
    request: Request,
    conn: Database,
    idempotency_key: IdempotencyKey,
) -> dict:
    """Create a recurring purchase. Nothing is charged until it is run."""
    obs.set_user(body.user_id)
    return sips.create_sip(
        conn,
        request.app.state.settings,
        body.user_id,
        body.amount_inr,
        body.frequency,
        idempotency_key,
        body.start_date,
        body.day_of_month,
    )


@app.post("/sips/run-due")
def post_run_due(request: Request, conn: Database, as_of: str | None = None) -> dict:
    """Charge the instalments due on as_of (default today). Payment is simulated."""
    state = request.app.state
    return sips.run_due(conn, state.settings, state.prices, as_of)


@app.post("/sips/{sip_id}/pause")
def post_pause(sip_id: str, body: UserRequest, conn: Database) -> dict:
    obs.set_user(body.user_id)
    return sips.change_status(conn, body.user_id, sip_id, "pause")


@app.post("/sips/{sip_id}/resume")
def post_resume(sip_id: str, body: UserRequest, conn: Database) -> dict:
    obs.set_user(body.user_id)
    return sips.change_status(conn, body.user_id, sip_id, "resume")


@app.post("/sips/{sip_id}/cancel")
def post_cancel(sip_id: str, body: UserRequest, conn: Database) -> dict:
    obs.set_user(body.user_id)
    return sips.change_status(conn, body.user_id, sip_id, "cancel")


@app.get("/users/{user_id}/sips")
def get_sips(
    user_id: Annotated[str, Path(pattern=USER_ID_PATTERN)], conn: Database
) -> dict:
    obs.set_user(user_id)
    return sips.user_sips(conn, user_id)


@app.get("/users/{user_id}/chat")
def chat_history(
    user_id: Annotated[str, Path(pattern=USER_ID_PATTERN)],
    conn: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    obs.set_user(user_id)
    return history.page(conn, user_id, limit, before)


@app.post("/chat")
def post_chat(body: ChatRequest, request: Request, conn: Database) -> dict:
    """Talk to Kuber. A purchase needs a quote and your "yes". Payment is simulated."""
    state = request.app.state
    chat = Chat(conn, state.settings, state.prices, state.assistant)
    return chat.handle(body.user_id, body.message, body.message_id, body.confirm_ref)


@app.get("/", include_in_schema=False)
def landing_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers=PAGE_HEADERS)


@app.get("/dashboard", include_in_schema=False)
def dashboard_page() -> FileResponse:
    """The page is public; it holds no data until the browser asks the API."""
    return FileResponse(STATIC_DIR / "dashboard.html", headers=PAGE_HEADERS)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
