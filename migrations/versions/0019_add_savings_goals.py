"""add savings goals

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-21 11:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("wallets", sa.Column("goal_amount", sa.BigInteger(), nullable=True))
    op.add_column("wallets", sa.Column("goal_on", sa.Date(), nullable=True))
    # Autogenerate doesn't detect CHECK constraints on existing tables: written by hand.
    op.create_check_constraint(
        op.f("ck_wallets_goal_amount_positive"), "wallets", "goal_amount > 0"
    )
    op.create_check_constraint(
        op.f("ck_wallets_goal_date_needs_amount"),
        "wallets",
        "goal_on IS NULL OR goal_amount IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_wallets_goal_date_needs_amount"), "wallets", type_="check")
    op.drop_constraint(op.f("ck_wallets_goal_amount_positive"), "wallets", type_="check")
    op.drop_column("wallets", "goal_on")
    op.drop_column("wallets", "goal_amount")
