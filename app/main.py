from fastapi import FastAPI

from app.api import auth, health, transfers, wallets


def create_app() -> FastAPI:
    app = FastAPI(
        title="SecureWallet",
        description="Wallet and payments API with a double-entry ledger.",
        version="0.1.0",
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(wallets.router)
    app.include_router(transfers.router)
    return app


app = create_app()
