from fastapi import APIRouter
from fastapi.responses import RedirectResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter(tags=["health"])

# Only added when METRICS_ENABLED is true (see create_app).
metrics_router = APIRouter(tags=["health"])


@router.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    """The API has no home page: send visitors to the interactive docs."""
    return RedirectResponse("/docs")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check: answers as long as the API process is running."""
    return {"status": "ok"}


@metrics_router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Prometheus scrapes this: every counter and histogram in plain text."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
