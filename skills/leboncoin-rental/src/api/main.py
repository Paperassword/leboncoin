from __future__ import annotations

# pyright: reportMissingImports=false

import os
from datetime import date, datetime
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .auth import ApiAuthSettings, build_api_auth_guard
from ..models import Message
from ..storage.database import DatabaseManager
from ..storage.fts import KeywordSearchService
from ..storage.repositories import MessageRecord, MessageRepository
from ..storage.search import SemanticSearchService
from ..utils.errors import build_api_error_payload
from ..utils.logging import get_logger, log_exception


api_logger = get_logger(__name__)


def _ensure_date_like(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} cannot be empty")

    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"

    try:
        date.fromisoformat(normalized)
        return value
    except ValueError:
        pass

    try:
        datetime.fromisoformat(normalized)
        return value
    except ValueError as exc:
        raise ValueError(
            f"{field_name} must be date-like (ISO date or datetime string)"
        ) from exc


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("API_CORS_ORIGINS", "*")
    origins = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not origins:
        return ["*"]
    return origins


class ApiErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    code: str
    details: Any | None = None


class MessagePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str = Field(default="leboncoin", min_length=1)
    external_message_id: str | None = None
    thread_id: str | None = None
    sender_name: str | None = None
    age: int | None = Field(default=None, ge=16, le=100)
    gender: str | None = None
    work_school: str | None = None
    guarantor: str | None = None
    move_in_date: str | None = None
    rental_duration: str | None = None
    raw_text: str = Field(min_length=1)
    normalized_text: str | None = None
    language: str | None = None
    message_timestamp: str | None = None
    is_unread: bool = True
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("move_in_date")
    @classmethod
    def validate_move_in_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _ensure_date_like(value, "move_in_date")

    @field_validator("message_timestamp")
    @classmethod
    def validate_message_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _ensure_date_like(value, "message_timestamp")


class MessageUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str | None = Field(default=None, min_length=1)
    external_message_id: str | None = None
    thread_id: str | None = None
    sender_name: str | None = None
    age: int | None = Field(default=None, ge=16, le=100)
    gender: str | None = None
    work_school: str | None = None
    guarantor: str | None = None
    move_in_date: str | None = None
    rental_duration: str | None = None
    raw_text: str | None = Field(default=None, min_length=1)
    normalized_text: str | None = None
    language: str | None = None
    message_timestamp: str | None = None
    is_unread: bool | None = None
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict[str, Any] | None = None

    @field_validator("move_in_date")
    @classmethod
    def validate_move_in_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _ensure_date_like(value, "move_in_date")

    @field_validator("message_timestamp")
    @classmethod
    def validate_message_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _ensure_date_like(value, "message_timestamp")


class MessageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    platform: str
    external_message_id: str | None
    thread_id: str | None
    sender_name: str | None
    age: int | None
    gender: str | None
    work_school: str | None
    guarantor: str | None
    move_in_date: str | None
    rental_duration: str | None
    raw_text: str
    normalized_text: str | None
    language: str | None
    message_timestamp: str | None
    is_unread: bool
    extraction_confidence: float | None
    metadata: dict[str, Any]
    created_at: str
    updated_at: str


class MessageListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MessageResponse]
    total: int


class SearchResultItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str
    score: float
    snippet: str | None = None
    message: MessageResponse


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    mode: Literal["keyword", "semantic"]
    total: int
    results: list[SearchResultItem]


class DeleteMessageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool


def _to_message_response(record: MessageRecord) -> MessageResponse:
    return MessageResponse(
        id=record.id,
        platform=record.platform,
        external_message_id=record.external_message_id,
        thread_id=record.thread_id,
        sender_name=record.sender_name,
        age=record.age,
        gender=record.gender,
        work_school=record.work_school,
        guarantor=record.guarantor,
        move_in_date=record.move_in_date,
        rental_duration=record.rental_duration,
        raw_text=record.raw_text,
        normalized_text=record.normalized_text,
        language=record.language,
        message_timestamp=record.message_timestamp,
        is_unread=record.is_unread,
        extraction_confidence=record.extraction_confidence,
        metadata=record.metadata,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def create_app(
    database_manager: DatabaseManager | None = None,
    message_repository: MessageRepository | None = None,
    keyword_search_service: KeywordSearchService | None = None,
    semantic_search_service: SemanticSearchService | None = None,
    auth_settings: ApiAuthSettings | None = None,
) -> FastAPI:
    db_manager = database_manager or DatabaseManager()
    db_manager.init_database()
    repository = message_repository or MessageRepository(db_manager)
    keyword_service = keyword_search_service or KeywordSearchService(db_manager)
    semantic_service = semantic_search_service or SemanticSearchService(db_manager)
    resolved_auth_settings = auth_settings or ApiAuthSettings.from_env()
    auth_guard = build_api_auth_guard(resolved_auth_settings)

    app = FastAPI(title="Leboncoin Rental API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        payload = ApiErrorBody(
            **build_api_error_payload(
                message="Validation failed",
                code="validation_error",
                details=exc.errors(),
                redact_details=True,
            )
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @app.exception_handler(ValueError)
    async def value_error_handler(_request: Request, exc: ValueError) -> JSONResponse:
        payload = ApiErrorBody(
            **build_api_error_payload(
                message=str(exc),
                code="invalid_request",
            )
        )
        return JSONResponse(status_code=400, content=payload.model_dump())

    @app.exception_handler(HTTPException)
    async def http_exception_handler(
        _request: Request, exc: HTTPException
    ) -> JSONResponse:
        message = str(exc.detail)
        if isinstance(exc.detail, dict):
            message = str(exc.detail.get("message") or exc.detail)
        payload = ApiErrorBody(
            **build_api_error_payload(
                message=message,
                code=f"http_{exc.status_code}",
                details=exc.detail,
                redact_details=True,
            )
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        log_exception(
            api_logger,
            message="Unhandled API exception",
            exc=exc,
            context={
                "method": request.method,
                "path": request.url.path,
                "query": str(request.url.query),
                "headers": dict(request.headers),
            },
        )
        payload = ApiErrorBody(
            **build_api_error_payload(
                message="Internal server error",
                code="internal_error",
            )
        )
        return JSONResponse(status_code=500, content=payload.model_dump())

    @app.get(
        "/api/messages",
        response_model=MessageListResponse,
        dependencies=[Depends(auth_guard)],
    )
    def list_messages(
        thread_id: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        unread_only: bool = Query(default=False),
    ) -> MessageListResponse:
        items = repository.list_messages(
            thread_id=thread_id,
            limit=limit,
            offset=offset,
            unread_only=unread_only,
        )
        total = repository.count_messages(thread_id=thread_id, unread_only=unread_only)
        return MessageListResponse(
            items=[_to_message_response(item) for item in items],
            total=total,
        )

    @app.get(
        "/api/messages/{message_id}",
        response_model=MessageResponse,
        dependencies=[Depends(auth_guard)],
    )
    def get_message(message_id: str) -> MessageResponse:
        record = repository.get_by_id(message_id)
        if record is None:
            raise HTTPException(
                status_code=404, detail=f"Message not found: {message_id}"
            )
        return _to_message_response(record)

    @app.post(
        "/api/messages",
        response_model=MessageResponse,
        status_code=201,
        dependencies=[Depends(auth_guard)],
    )
    def create_message(payload: MessagePayload) -> MessageResponse:
        created = repository.create(Message(**payload.model_dump()))
        return _to_message_response(created)

    @app.patch(
        "/api/messages/{message_id}",
        response_model=MessageResponse,
        dependencies=[Depends(auth_guard)],
    )
    def update_message(
        message_id: str, payload: MessageUpdatePayload
    ) -> MessageResponse:
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=400, detail="No fields provided for update")

        updated = repository.update_fields(message_id, **changes)
        if updated is None:
            raise HTTPException(
                status_code=404, detail=f"Message not found: {message_id}"
            )
        return _to_message_response(updated)

    @app.delete(
        "/api/messages/{message_id}",
        response_model=DeleteMessageResponse,
        dependencies=[Depends(auth_guard)],
    )
    def delete_message(message_id: str) -> DeleteMessageResponse:
        deleted = repository.delete(message_id)
        if not deleted:
            raise HTTPException(
                status_code=404, detail=f"Message not found: {message_id}"
            )
        return DeleteMessageResponse(deleted=True)

    @app.get(
        "/api/search",
        response_model=SearchResponse,
        dependencies=[Depends(auth_guard)],
    )
    def search_messages(
        query: str = Query(min_length=1),
        mode: Literal["keyword", "semantic"] = Query(default="semantic"),
        limit: int = Query(default=20, ge=1, le=100),
        snippet_tokens: int = Query(default=12, ge=1, le=64),
        min_similarity: float = Query(default=-1.0, ge=-1.0, le=1.0),
    ) -> SearchResponse:
        normalized_query = query.strip()
        if not normalized_query:
            raise HTTPException(status_code=400, detail="query must not be empty")

        if mode == "keyword":
            matches = keyword_service.keyword_search(
                normalized_query,
                limit=limit,
                snippet_tokens=snippet_tokens,
            )
            results = [
                SearchResultItem(
                    message_id=item.message.id,
                    score=float(-item.rank),
                    snippet=item.snippet,
                    message=_to_message_response(item.message),
                )
                for item in matches
            ]
            return SearchResponse(
                query=normalized_query,
                mode=mode,
                total=len(results),
                results=results,
            )

        semantic_matches = semantic_service.semantic_search(
            normalized_query,
            limit=limit,
        )
        filtered = [
            item for item in semantic_matches if item.similarity >= min_similarity
        ]
        results = [
            SearchResultItem(
                message_id=item.message.id,
                score=item.similarity,
                snippet=None,
                message=_to_message_response(item.message),
            )
            for item in filtered
        ]
        return SearchResponse(
            query=normalized_query,
            mode=mode,
            total=len(results),
            results=results,
        )

    return app


app = create_app()
