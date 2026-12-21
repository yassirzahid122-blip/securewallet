"""create money requests

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-21 11:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "money_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("requester_id", sa.Integer(), nullable=False),
        sa.Column("to_wallet_id", sa.Integer(), nullable=False),
        sa.Column("payer_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.String(length=140), nullable=True),
        sa.Column("status", sa.String(length=10), server_default="pending", nullable=False),
        sa.Column("transfer_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'paid') = (transfer_id IS NOT NULL)",
            name=op.f("ck_money_requests_paid_has_transfer"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'paid', 'declined', 'cancelled')",
            name=op.f("ck_money_requests_status"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_money_requests_amount_positive")),
        sa.CheckConstraint("requester_id <> payer_id", name=op.f("ck_money_requests_not_yourself")),
        sa.ForeignKeyConstraint(
            ["payer_id"], ["users.id"], name=op.f("fk_money_requests_payer_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["requester_id"], ["users.id"], name=op.f("fk_money_requests_requester_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["to_wallet_id"], ["wallets.id"], name=op.f("fk_money_requests_to_wallet_id_wallets")
        ),
        sa.ForeignKeyConstraint(
            ["transfer_id"], ["transfers.id"], name=op.f("fk_money_requests_transfer_id_transfers")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_money_requests")),
        sa.UniqueConstraint("transfer_id", name=op.f("uq_money_requests_transfer_id")),
    )
    op.create_index("ix_money_requests_payer_id", "money_requests", ["payer_id"], unique=False)
    op.create_index(
        "ix_money_requests_requester_id", "money_requests", ["requester_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_money_requests_requester_id", table_name="money_requests")
    op.drop_index("ix_money_requests_payer_id", table_name="money_requests")
    op.drop_table("money_requests")
