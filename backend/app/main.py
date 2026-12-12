"""FastAPI-App + Composition Root.

Die gesamte Objekt-Komposition (welcher Provider, welche Parameter) passiert HIER —
der Kern kennt nur Interfaces (ADR-006/007).
"""

from __future__ import annotations

import base64
import logging

from fastapi import Depends, FastAPI, File, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.auth import ANONYMOUS, AuthUser, SupabaseJwtVerifier, TokenVerifier
from app.config import Settings
from app.domain import Notebook
from app.errors import (
    AuthenticationError,
    DocumentNotFoundError,
    EmptyDocumentError,
    FileTooLargeError,
    GenerationError,
    NotebookNotFoundError,
    ProviderUnavailableError,
    RateLimitExceededError,
    UnsupportedFileTypeError,
    UrlFetchFailedError,
    UrlNotAllowedError,
)
from app.ingest.chunker import Chunker
from app.ingest.extractor import PdfExtractor, PlainTextExtractor
from app.ingest.ingestor import MEDIA_TYPE_PDF, MEDIA_TYPE_TEXT, DocumentIngestor
from app.ingest.url_fetcher import WebPageFetcher
from app.providers.embeddings import FakeEmbeddings, OpenAIEmbeddings
from app.providers.llm import FakeLLM, OpenAIChat
from app.providers.ollama import OllamaChat, OllamaClient, OllamaEmbeddings
from app.providers.tts import FakeTTS, OpenAITTS
from app.providers.vector_store import InMemoryVectorStore, PineconeStore
from app.rag.audio_overview import AudioOverviewService
from app.rag.citations import CitationMapper
from app.rag.pipeline import RAGPipeline
from app.rag.prompt_builder import PromptBuilder
from app.rag.retriever import Retriever
from app.rag.studio import (
    FlashcardsResult,
    MindmapResult,
    QuizResult,
    ReportResult,
    StudioService,
    SuggestedQuestionsResult,
)
from app.ratelimit import RateLimiter
from app.repository import InMemoryNotebookRepository, NotebookRepository

logging.basicConfig(level=logging.INFO)


# --- API-Schemas (Pydantic am Rand, Dataclasses im Kern) ---------------------


class CreateNotebookRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class NotebookResponse(BaseModel):
    id: str
    name: str


class MeResponse(BaseModel):
    auth: str
    id: str | None
    email: str | None = None
    name: str | None = None
    avatar_url: str | None = None


class PasteTextRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1)


class DocumentResponse(BaseModel):
    id: str
    name: str
    media_type: str
    page_count: int
    chunk_count: int
    source_url: str | None = None


class ImportUrlRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class CitationResponse(BaseModel):
    n: int
    document_id: str
    document_name: str
    chunk_index: int
    page: int
    text: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[CitationResponse]


class AudioOverviewResponse(BaseModel):
    summary: str
    media_type: str
    audio_base64: str


# --- Composition Root --------------------------------------------------------


def create_app(
    settings: Settings | None = None,
    url_fetcher: WebPageFetcher | None = None,
    token_verifier: TokenVerifier | None = None,
) -> FastAPI:
    settings = settings or Settings()
    settings.validate()
    url_fetcher = url_fetcher or WebPageFetcher()
    if settings.auth == "supabase" and token_verifier is None:
        token_verifier = SupabaseJwtVerifier(
            supabase_url=settings.supabase_url,
            jwt_secret=settings.supabase_jwt_secret or None,
        )
    verifier = token_verifier if settings.auth == "supabase" else None

    repository: NotebookRepository
    if settings.providers == "openai":
        from app.repository_supabase import (
            SupabaseNotebookRepository,
            create_supabase_client,
        )

        embedder = OpenAIEmbeddings(api_key=settings.openai_api_key)
        store = PineconeStore(
            api_key=settings.pinecone_api_key, index_name=settings.pinecone_index
        )
        llm = OpenAIChat(api_key=settings.openai_api_key)
        tts = OpenAITTS(api_key=settings.openai_api_key)
        repository = SupabaseNotebookRepository(
            create_supabase_client(settings.supabase_url, settings.supabase_key)
        )
    elif settings.providers == "ollama":
        # Komplett selbst gehostet (ADR-013): kein Request verlässt die eigene
        # Infrastruktur. Vektoren/Metadaten bewusst In-Memory — der persistente
        # Schritt ist ein pgvector-VectorStore (siehe ADR-013, Konsequenzen).
        ollama = OllamaClient(base_url=settings.ollama_url)
        embedder = OllamaEmbeddings(ollama, model=settings.ollama_embed_model)
        store = InMemoryVectorStore()
        llm = OllamaChat(ollama, model=settings.ollama_chat_model)
        tts = FakeTTS()
        repository = InMemoryNotebookRepository()
    else:
        embedder = FakeEmbeddings()
        store = InMemoryVectorStore()
        llm = FakeLLM()
        tts = FakeTTS()
        repository = InMemoryNotebookRepository()
    ingestor = DocumentIngestor(
        extractors={MEDIA_TYPE_PDF: PdfExtractor(), MEDIA_TYPE_TEXT: PlainTextExtractor()},
        chunker=Chunker(chunk_size=settings.chunk_size, overlap=settings.chunk_overlap),
        embedder=embedder,
        store=store,
        repository=repository,
        max_bytes=settings.max_upload_bytes,
    )
    audio_overview_service = AudioOverviewService(repository=repository, llm=llm, tts=tts)
    studio = StudioService(repository=repository, llm=llm)
    pipeline = RAGPipeline(
        retriever=Retriever(
            embedder=embedder,
            store=store,
            top_k=settings.top_k,
            min_score=settings.min_score,
        ),
        prompt_builder=PromptBuilder(),
        llm=llm,
        citation_mapper=CitationMapper(),
    )

    docs_on = settings.api_docs == "on"
    app = FastAPI(
        title="Sourcerer",
        version="0.1.0",
        description="Grounded RAG mit klickbaren Zitaten — keine Antwort ohne "
        "Quelle. Vollständige Referenz: docs/api-reference.md im Repo.",
        # In Produktion aus: Swagger/OpenAPI legen sonst die komplette API-Oberfläche offen.
        docs_url="/docs" if docs_on else None,
        redoc_url="/redoc" if docs_on else None,
        openapi_url="/openapi.json" if docs_on else None,
    )
    limiter = RateLimiter(settings.rate_limit_per_hour)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        # Antworten enthalten Nutzerdaten (Quellen, Chat) — nie in Proxy-/Browser-Caches.
        response.headers.setdefault("Cache-Control", "no-store")
        if request.url.path not in ("/docs", "/redoc"):
            # Reine JSON-API: nichts darf als Dokument rendern oder Skripte laden.
            response.headers.setdefault(
                "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
            )
        return response
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _register_error_handlers(app)

    # --- Auth-Dependencies (ADR-011) -------------------------------------------
    bearer = HTTPBearer(auto_error=False, description="Supabase-Access-Token (OAuth)")

    # Dependencies als Default-Werte (nicht Annotated-Aliase): mit
    # `from __future__ import annotations` könnte FastAPI lokale Aliase nicht auflösen.
    def current_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    ) -> AuthUser:
        if verifier is None:
            return ANONYMOUS  # Auth aus: Single-User-Demo / offline
        if credentials is None or not credentials.credentials:
            raise AuthenticationError("Anmeldung erforderlich.")
        return verifier.verify(credentials.credentials)

    def owned_notebook(notebook_id: str, user: AuthUser = Depends(current_user)) -> Notebook:
        notebook = repository.get_notebook(notebook_id)
        # Fremdes Notebook → 404 statt 403: verrät nicht, dass die ID existiert.
        if notebook.owner_id != user.id:
            raise NotebookNotFoundError(f"Notebook '{notebook_id}' existiert nicht.")
        return notebook

    def metered_notebook(
        notebook: Notebook = Depends(owned_notebook), user: AuthUser = Depends(current_user)
    ) -> Notebook:
        # Erst Besitz prüfen (fremde IDs verbrauchen kein Kontingent), dann zählen.
        limiter.check(user.id)
        return notebook

    user_dep = Depends(current_user)
    owned = Depends(owned_notebook)
    metered = Depends(metered_notebook)  # kostet Modell-Aufrufe → Rate-Limit

    @app.get("/health", summary="Health-Check inkl. aktivem Provider- und Auth-Modus")
    def health() -> dict[str, str]:
        return {"status": "ok", "providers": settings.providers, "auth": settings.auth}

    @app.get("/me", response_model=MeResponse, summary="Aktueller Nutzer (aus dem Token)")
    def me(user: AuthUser = user_dep) -> MeResponse:
        return MeResponse(auth=settings.auth, **user.__dict__)

    @app.post("/notebooks", response_model=NotebookResponse, status_code=201,
              summary="Notebook anlegen (gehört dem aufrufenden Nutzer)")
    def create_notebook(body: CreateNotebookRequest, user: AuthUser = user_dep) -> NotebookResponse:
        notebook = repository.create_notebook(body.name, owner_id=user.id)
        return NotebookResponse(id=notebook.id, name=notebook.name)

    @app.get("/notebooks", response_model=list[NotebookResponse],
             summary="Eigene Notebooks auflisten")
    def list_notebooks(user: AuthUser = user_dep) -> list[NotebookResponse]:
        return [
            NotebookResponse(id=n.id, name=n.name)
            for n in repository.list_notebooks(owner_id=user.id)
        ]

    # 204-Routen: response_class=Response (body-los) — FastAPIs Default-JSONResponse
    # wuerde 'null' rendern, was neuere Starlette-Versionen bei 204 asserten.
    @app.delete("/notebooks/{notebook_id}", status_code=204, response_class=Response,
                summary="Notebook löschen (Metadaten + Vektor-Namespace)")
    def delete_notebook(notebook_id: str, _: Notebook = owned) -> None:
        repository.delete_notebook(notebook_id)
        # Vektor-Seite miträumen — sonst bleiben Orphans im Namespace (2d).
        store.delete_namespace(notebook_id)

    @app.post(
        "/notebooks/{notebook_id}/documents",
        response_model=DocumentResponse,
        status_code=201,
        summary="Datei-Upload (PDF/TXT/MD)",
    )
    async def upload_document(
        notebook_id: str, file: UploadFile = File(...), _: Notebook = metered
    ) -> DocumentResponse:
        # Höchstens Limit+1 Bytes lesen: Übergroßes landet nie komplett im RAM,
        # der Ingestor erkennt die Überschreitung trotzdem (→ 413).
        data = await file.read(settings.max_upload_bytes + 1)
        media_type = _normalize_media_type(file.content_type, file.filename or "")
        result = ingestor.ingest(
            data,
            filename=file.filename or "unbenannt",
            media_type=media_type,
            notebook_id=notebook_id,
        )
        return DocumentResponse(
            id=result.document_id,
            name=result.document_name,
            media_type=media_type,
            page_count=result.page_count,
            chunk_count=result.chunk_count,
        )

    @app.post(
        "/notebooks/{notebook_id}/documents/text",
        response_model=DocumentResponse,
        status_code=201,
        summary="Text als Quelle einfügen",
    )
    def paste_text(
        notebook_id: str, body: PasteTextRequest, _: Notebook = metered
    ) -> DocumentResponse:
        result = ingestor.ingest(
            body.text.encode("utf-8"),
            filename=body.name,
            media_type=MEDIA_TYPE_TEXT,
            notebook_id=notebook_id,
        )
        return DocumentResponse(
            id=result.document_id,
            name=result.document_name,
            media_type=MEDIA_TYPE_TEXT,
            page_count=result.page_count,
            chunk_count=result.chunk_count,
        )

    @app.post(
        "/notebooks/{notebook_id}/documents/url",
        response_model=DocumentResponse,
        status_code=201,
        summary="Website importieren (SSRF-gehärtet)",
        description="Nur http/https, interne Ziele geblockt, max. 5 MB, "
        "nur text/html oder text/plain (ADR-009).",
    )
    def import_url(
        notebook_id: str, body: ImportUrlRequest, _: Notebook = metered
    ) -> DocumentResponse:
        page = url_fetcher.fetch(body.url)  # wirft UrlNotAllowed/UrlFetchFailed (ADR-009)
        result = ingestor.ingest(
            page.text.encode("utf-8"),
            filename=page.title,
            media_type=MEDIA_TYPE_TEXT,
            notebook_id=notebook_id,
            source_url=page.url,
        )
        return DocumentResponse(
            id=result.document_id,
            name=result.document_name,
            media_type=MEDIA_TYPE_TEXT,
            page_count=result.page_count,
            chunk_count=result.chunk_count,
            source_url=page.url,
        )

    @app.get(
        "/notebooks/{notebook_id}/documents", response_model=list[DocumentResponse],
        summary="Quellen eines Notebooks auflisten"
    )
    def list_documents(notebook_id: str, _: Notebook = owned) -> list[DocumentResponse]:
        return [
            DocumentResponse(
                id=d.id,
                name=d.name,
                media_type=d.media_type,
                page_count=d.page_count,
                chunk_count=d.chunk_count,
                source_url=d.source_url,
            )
            for d in repository.list_documents(notebook_id)
        ]

    @app.delete("/notebooks/{notebook_id}/documents/{document_id}", status_code=204,
                response_class=Response,
                summary="Einzelne Quelle löschen",
                description="Entfernt Vektoren NUR dieses Dokuments (Namespace "
                "bleibt) und danach die Metadaten (Chunks via FK CASCADE).")
    def delete_document(notebook_id: str, document_id: str, _: Notebook = owned) -> None:
        # Existenz VOR dem Vektor-Löschen prüfen (404 statt stiller Teil-Löschung) …
        if not any(d.id == document_id for d in repository.list_documents(notebook_id)):
            raise DocumentNotFoundError(
                f"Dokument '{document_id}' existiert nicht in diesem Notebook."
            )
        # … dann Vektoren zuerst: schlägt danach die Metadaten-Löschung fehl, bleibt
        # kein zitierfähiger Geister-Chunk zurück (Retry räumt den Rest).
        store.delete_document(document_id, namespace=notebook_id)
        repository.delete_document(notebook_id, document_id)

    @app.post("/notebooks/{notebook_id}/reset", status_code=204, response_class=Response,
              summary="Notebook leeren, aber behalten")
    def reset_notebook(notebook_id: str, _: Notebook = owned) -> None:
        store.delete_namespace(notebook_id)
        repository.reset_notebook(notebook_id)

    @app.post(
        "/notebooks/{notebook_id}/suggested-questions",
        response_model=SuggestedQuestionsResult,
        summary="3-4 Einstiegsfragen aus den Quellen",
    )
    def suggested_questions(notebook_id: str, _: Notebook = metered) -> SuggestedQuestionsResult:
        return studio.suggested_questions(notebook_id)

    @app.post("/notebooks/{notebook_id}/report", response_model=ReportResult,
              summary="Zitierter Bericht über alle Quellen")
    def report(notebook_id: str, _: Notebook = metered) -> ReportResult:
        return studio.report(notebook_id)

    @app.post("/notebooks/{notebook_id}/flashcards", response_model=FlashcardsResult,
              summary="8-12 Karteikarten aus den Quellen")
    def flashcards(notebook_id: str, _: Notebook = metered) -> FlashcardsResult:
        return studio.flashcards(notebook_id)

    @app.post("/notebooks/{notebook_id}/quiz", response_model=QuizResult,
              summary="Multiple-Choice-Quiz aus den Quellen")
    def quiz(notebook_id: str, _: Notebook = metered) -> QuizResult:
        return studio.quiz(notebook_id)

    @app.post("/notebooks/{notebook_id}/mindmap", response_model=MindmapResult,
              summary="Mindmap (Mermaid, serverseitig bereinigt)")
    def mindmap(notebook_id: str, _: Notebook = metered) -> MindmapResult:
        return studio.mindmap(notebook_id)

    @app.post("/notebooks/{notebook_id}/audio-overview", response_model=AudioOverviewResponse,
              summary="Quellen-Zusammenfassung als Audio (TTS)")
    def audio_overview(notebook_id: str, _: Notebook = metered) -> AudioOverviewResponse:
        overview = audio_overview_service.generate(notebook_id)
        return AudioOverviewResponse(
            summary=overview.summary,
            media_type=overview.speech.media_type,
            audio_base64=base64.b64encode(overview.speech.audio).decode("ascii"),
        )

    @app.post("/notebooks/{notebook_id}/chat", response_model=ChatResponse,
              summary="Grounded Chat",
              description="Antwortet ausschließlich aus den Quellen des Notebooks, "
              "mit [n]-Zitaten. Ohne belastbare Quelle: 'Dazu steht nichts "
              "in den Quellen.'")
    def chat(notebook_id: str, body: ChatRequest, _: Notebook = metered) -> ChatResponse:
        answer = pipeline.answer(body.question, notebook_id)
        return ChatResponse(
            answer=answer.text,
            citations=[CitationResponse(**c.__dict__) for c in answer.citations],
        )

    return app


def _normalize_media_type(content_type: str | None, filename: str) -> str:
    """Browser liefern für .txt/.md Verschiedenes — Endung ist die verlässlichere Quelle."""
    if content_type == MEDIA_TYPE_PDF or filename.lower().endswith(".pdf"):
        return MEDIA_TYPE_PDF
    if filename.lower().endswith((".txt", ".md")):
        return MEDIA_TYPE_TEXT
    return content_type or "application/octet-stream"


def _register_error_handlers(app: FastAPI) -> None:
    def unauthorized(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={"detail": str(exc)},
            headers={"WWW-Authenticate": "Bearer"},
        )

    app.add_exception_handler(AuthenticationError, unauthorized)

    def too_many_requests(request: Request, exc: Exception) -> JSONResponse:
        retry_after = getattr(exc, "retry_after", 60)
        return JSONResponse(
            status_code=429,
            content={"detail": str(exc)},
            headers={"Retry-After": str(retry_after)},
        )

    app.add_exception_handler(RateLimitExceededError, too_many_requests)

    for error_type, status in (
        (UnsupportedFileTypeError, 400),
        (FileTooLargeError, 413),
        (EmptyDocumentError, 422),
        (NotebookNotFoundError, 404),
        (DocumentNotFoundError, 404),
        (GenerationError, 502),
        (ProviderUnavailableError, 503),
        (UrlNotAllowedError, 400),
        (UrlFetchFailedError, 422),
    ):

        def handler(
            request: Request, exc: Exception, status: int = status
        ) -> JSONResponse:
            return JSONResponse(status_code=status, content={"detail": str(exc)})

        app.add_exception_handler(error_type, handler)


app = create_app()
