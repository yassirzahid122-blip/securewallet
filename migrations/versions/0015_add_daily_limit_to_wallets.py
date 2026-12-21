"""add daily limit to wallets

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-21 10:26:25.845422

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # NULL means the bank's default limit (settings.daily_send_limit).
    op.add_column("wallets", sa.Column("daily_limit", sa.BigInteger(), nullable=True))
    # Autogenerate doesn't detect CHECK constraints, so this one is written by hand.
    op.create_check_constraint(
        op.f("ck_wallets_daily_limit_positive"), "wallets", "daily_limit > 0"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_wallets_daily_limit_positive"), "wallets", type_="check")
    op.drop_column("wallets", "daily_limit")
