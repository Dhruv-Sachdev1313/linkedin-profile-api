import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.errors import InvalidApiKeyError, LinkedInIntegrationError
from app.models import (
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    ProfileRequest,
    ProfileResponse,
    ResponseMeta,
)
from app.profile_url import parse_linkedin_profile_url
from app.service import ProfileService

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: Settings | None = None,
    profile_service: ProfileService | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()
    owns_service = profile_service is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=resolved_settings.log_level.upper(),
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
        app.state.settings = resolved_settings
        app.state.profile_service = profile_service or ProfileService(resolved_settings)
        try:
            yield
        finally:
            if owns_service:
                await app.state.profile_service.close()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        description=(
            "Fetches LinkedIn profile data through direct reverse-engineered HTTP requests; "
            "no browser automation is used."
        ),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Any:
        request_id = request.headers.get("x-request-id", str(uuid4()))[:128]
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        response.headers["cache-control"] = "no-store"
        return response

    @app.exception_handler(LinkedInIntegrationError)
    async def linkedin_error_handler(
        request: Request, exc: LinkedInIntegrationError
    ) -> JSONResponse:
        logger.warning("LinkedIn request failed: %s", exc.code)
        body = ErrorResponse(
            error=ErrorDetail(
                code=exc.code,
                message=exc.message,
                request_id=_request_id(request),
            )
        )
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(mode="json"),
            headers=headers,
        )

    @app.exception_handler(InvalidApiKeyError)
    async def invalid_api_key_handler(request: Request, exc: InvalidApiKeyError) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorDetail(
                code="invalid_api_key",
                message="A valid X-API-Key header is required",
                request_id=_request_id(request),
            )
        )
        return JSONResponse(status_code=401, content=body.model_dump(mode="json"))

    async def require_api_key(
        request: Request,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> None:
        configured = resolved_settings.api_key
        if configured is None or not configured.get_secret_value():
            return
        expected = configured.get_secret_value()
        if x_api_key is None or not hmac.compare_digest(x_api_key, expected):
            raise InvalidApiKeyError

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health(request: Request) -> HealthResponse:
        service: ProfileService = request.app.state.profile_service
        return HealthResponse(status="ok", linkedin_configured=service.configured)

    @app.post(
        "/v1/linkedin/profile",
        response_model=ProfileResponse,
        responses={
            401: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            502: {"model": ErrorResponse},
            503: {"model": ErrorResponse},
        },
        dependencies=[Depends(require_api_key)],
        tags=["linkedin"],
    )
    async def fetch_profile(request: Request, body: ProfileRequest) -> ProfileResponse:
        profile_ref = parse_linkedin_profile_url(body.profile_url)
        service: ProfileService = request.app.state.profile_service
        result = await service.fetch(profile_ref)
        return ProfileResponse(
            data=result.profile,
            meta=ResponseMeta(request_id=_request_id(request), cached=result.cached),
        )

    return app


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


app = create_app()
