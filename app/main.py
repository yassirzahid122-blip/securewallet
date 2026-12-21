from fastapi import FastAPI

from app.api import (
    admin,
    auth,
    cards,
    checks,
    errors,
    events,
    health,
    insights,
    messages,
    payees,
    requests,
    schedules,
    security_headers,
    transfers,
    two_factor,
    wallets,
)
from app.config import get_settings
from app.logs import setup_logging


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(
        title="SecureWallet",
        description="Wallet and payments API with a double-entry ledger.",
        version="0.1.0",
    )
    errors.install(app)
    # Added last, so it wraps everything, crashes turned into 500s included.
    security_headers.install(app)
    app.include_router(health.router)
    if get_settings().metrics_enabled:
        app.include_router(health.metrics_router)
    app.include_router(auth.router)
    app.include_router(two_factor.router)
    app.include_router(wallets.router)
    app.include_router(transfers.router)
    app.include_router(checks.router)
    app.include_router(messages.router)
    app.include_router(payees.router)
    app.include_router(schedules.router)
    app.include_router(requests.router)
    app.include_router(cards.router)
    app.include_router(insights.router)
    app.include_router(events.router)
    app.include_router(admin.router)
    app.include_router(admin.support_router)
    return app


app = create_app()
