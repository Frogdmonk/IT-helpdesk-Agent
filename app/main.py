"""HTTP API and chat page."""

import asyncio
import base64
import json
import logging
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastembed import TextEmbedding
from groq import AsyncGroq
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from app.config import Settings, get_settings
from app.graph.build import build_graph
from app.graph.run import HelpdeskAgent
from app.graph.state import TurnResult
from app.graph.steps import listen
from app.llm import agent_model, guard_classifier
from app.mcp_client import EmployeeTools
from app.observability import Tracing
from app.rag.store import PolicyStore
from app.service import PERSONAS, HelpdeskService
from app.voice.stt import Transcriber
from app.voice.tts import Speaker

logger = logging.getLogger(__name__)
ROOT = Path(__file__).parent
MAX_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_TYPES = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/mp4": "mp4",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
STREAM_TYPE = "application/x-ndjson"
SESSION_PATTERN = r"^[A-Za-z0-9-]{8,64}$"


async def build_service(settings: Settings) -> HelpdeskService:
    def open_store() -> PolicyStore:
        embedder = TextEmbedding(settings.embedding_model)
        client = QdrantClient(url=settings.qdrant_url)
        store = PolicyStore(client, embedder, settings.qdrant_collection)
        logger.info("Loaded %d policy sections", store.ingest(ROOT.parent / "policies"))
        return store

    store = await asyncio.to_thread(open_store)
    groq = AsyncGroq(api_key=settings.groq_api_key.get_secret_value(), timeout=30, max_retries=1)
    await warn_about_missing_models(groq, settings)
    tools = EmployeeTools(settings.mcp_url, settings.mcp_internal_token.get_secret_value())

    async def search(query: str):
        return await asyncio.to_thread(store.search, query)

    graph = build_graph(agent_model(settings), guard_classifier(settings), search, tools.load)
    return HelpdeskService(
        HelpdeskAgent(graph),
        Transcriber(groq, settings.stt_model),
        Speaker(groq, settings.tts_model, settings.tts_voice),
        Tracing.from_settings(settings),
    )


async def warn_about_missing_models(groq: AsyncGroq, settings: Settings) -> None:
    wanted = {settings.guard_model, settings.stt_model, settings.tts_model}
    if not settings.azure_enabled:
        wanted.add(settings.agent_model)
    try:
        available = {model.id for model in (await groq.models.list()).data}
    except Exception as error:
        logger.error("Could not reach Groq to check models: %s", type(error).__name__)
        return
    for name in sorted(wanted - available):
        logger.error("Model %s is not available to this Groq key; change it in .env", name)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    actor_id: str
    session_id: str = Field(pattern=SESSION_PATTERN)


def _known(actor_id: str) -> str:
    if actor_id not in PERSONAS:
        raise HTTPException(422, "Unknown demo user")
    return actor_id


def _body(result: TurnResult) -> dict[str, Any]:
    return asdict(result)


# Turns keep running if the browser disconnects, so a ticket is never left half made.
_running: set[asyncio.Task[None]] = set()


async def respond(request: Request, work: Coroutine[Any, Any, dict[str, Any]]) -> Any:
    """Return the result as JSON or, if the client asks, stream each step and then the result."""
    if STREAM_TYPE not in request.headers.get("accept", ""):
        return await work

    events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def run() -> None:
        try:
            with listen(events.put_nowait):
                events.put_nowait({"type": "result", "result": await work})
        except Exception:
            logger.exception("Request failed")
            events.put_nowait({"type": "error"})
        finally:
            events.put_nowait(None)

    task = asyncio.create_task(run())
    _running.add(task)
    task.add_done_callback(_running.discard)

    async def lines() -> AsyncIterator[str]:
        while (event := await events.get()) is not None:
            yield json.dumps(event) + "\n"

    return StreamingResponse(lines(), media_type=STREAM_TYPE, headers={"Cache-Control": "no-store"})


def create_app(service: HelpdeskService | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(level=logging.INFO)
        app.state.service = service or await build_service(get_settings())
        yield
        app.state.service.tracing.flush()

    app = FastAPI(title="HR/IT Helpdesk Agent", lifespan=lifespan)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        # Browsers send Origin with every cross-site POST, so other sites cannot use this API.
        origin = request.headers.get("origin")
        if request.method == "POST" and origin is not None:
            if urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-site requests are not allowed"}, 403)
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/openapi")):
            response.headers["Content-Security-Policy"] = "default-src 'self'; media-src data:"
        response.headers["X-Content-Type-Options"] = "nosniff"
        # Browsers may keep files but must check for a newer version before using them.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/personas")
    async def personas() -> list[dict[str, str]]:
        return [{"id": key, "name": name, "role": role} for key, (name, role) in PERSONAS.items()]

    @app.post("/api/chat", response_model=None)
    async def chat(request: Request, body: ChatRequest) -> Any:
        actor_id = _known(body.actor_id)
        service: HelpdeskService = request.app.state.service

        async def work() -> dict[str, Any]:
            return _body(await service.ask_text(body.message, actor_id, body.session_id))

        return await respond(request, work())

    @app.post("/api/voice", response_model=None)
    async def voice(
        request: Request,
        audio: Annotated[UploadFile, File()],
        actor_id: Annotated[str, Form()],
        session_id: Annotated[str, Form(pattern=SESSION_PATTERN)],
    ) -> Any:
        _known(actor_id)
        extension = AUDIO_TYPES.get((audio.content_type or "").split(";")[0].strip())
        if extension is None:
            raise HTTPException(415, "Unsupported audio format")
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Recording is too large")

        service: HelpdeskService = request.app.state.service

        async def work() -> dict[str, Any]:
            reply = await service.ask_voice(data, f"question.{extension}", actor_id, session_id)
            encoded = base64.b64encode(reply.audio).decode() if reply.audio else None
            return {**_body(reply.result), "transcript": reply.transcript, "audio_base64": encoded}

        return await respond(request, work())

    @app.get("/", include_in_schema=False)
    async def page() -> FileResponse:
        return FileResponse(ROOT / "static" / "index.html")

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    return app
