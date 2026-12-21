"""create cards, and allow card payments in the ledger

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-21 11:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "cards",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("wallet_id", sa.Integer(), nullable=False),
        sa.Column("last4", sa.String(length=4), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="active", nullable=False),
        sa.Column("payment_limit", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("last4 ~ '^[0-9]{4}$'", name=op.f("ck_cards_last4_digits")),
        sa.CheckConstraint("status IN ('active', 'frozen')", name=op.f("ck_cards_status")),
        sa.CheckConstraint("payment_limit > 0", name=op.f("ck_cards_payment_limit_positive")),
        sa.ForeignKeyConstraint(
            ["wallet_id"], ["wallets.id"], name=op.f("fk_cards_wallet_id_wallets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cards")),
        sa.UniqueConstraint("wallet_id", name=op.f("uq_cards_wallet_id")),
    )
    # A card payment is a third kind of movement (written by hand: autogenerate doesn't
    # see CHECK constraints on existing tables).
    op.drop_constraint(op.f("ck_transfers_kind"), "transfers", type_="check")
    op.create_check_constraint(
        op.f("ck_transfers_kind"), "transfers", "kind IN ('deposit', 'transfer', 'card')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Fails if card payments exist: they can't be turned into another kind, and ledger
    # rows are never deleted.
    op.drop_constraint(op.f("ck_transfers_kind"), "transfers", type_="check")
    op.create_check_constraint(
        op.f("ck_transfers_kind"), "transfers", "kind IN ('deposit', 'transfer')"
    )
    op.drop_table("cards")
