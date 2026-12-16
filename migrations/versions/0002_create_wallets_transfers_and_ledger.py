"""create wallets, transfers and the ledger

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16 15:23:08.600023

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wallets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=10), server_default="user", nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="active", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(kind = 'system') = (user_id IS NULL)", name=op.f("ck_wallets_owner_matches_kind")
        ),
        sa.CheckConstraint("kind IN ('user', 'system')", name=op.f("ck_wallets_kind")),
        sa.CheckConstraint("status IN ('active', 'frozen')", name=op.f("ck_wallets_status")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_wallets_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wallets")),
        sa.UniqueConstraint("user_id", "currency", name="uq_wallets_user_id_currency"),
    )
    op.create_index(
        "uq_wallets_system_currency",
        "wallets",
        ["currency"],
        unique=True,
        postgresql_where=sa.text("kind = 'system'"),
    )
    op.create_table(
        "transfers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("from_wallet_id", sa.Integer(), nullable=False),
        sa.Column("to_wallet_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="completed", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('deposit', 'transfer')", name=op.f("ck_transfers_kind")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_transfers_amount_positive")),
        sa.CheckConstraint(
            "from_wallet_id <> to_wallet_id", name=op.f("ck_transfers_different_wallets")
        ),
        sa.ForeignKeyConstraint(
            ["from_wallet_id"], ["wallets.id"], name=op.f("fk_transfers_from_wallet_id_wallets")
        ),
        sa.ForeignKeyConstraint(
            ["to_wallet_id"], ["wallets.id"], name=op.f("fk_transfers_to_wallet_id_wallets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transfers")),
    )
    op.create_index(op.f("ix_transfers_from_wallet_id"), "transfers", ["from_wallet_id"])
    op.create_index(op.f("ix_transfers_to_wallet_id"), "transfers", ["to_wallet_id"])
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("wallet_id", sa.Integer(), nullable=False),
        sa.Column("transfer_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount <> 0", name=op.f("ck_ledger_entries_amount_not_zero")),
        sa.ForeignKeyConstraint(
            ["transfer_id"], ["transfers.id"], name=op.f("fk_ledger_entries_transfer_id_transfers")
        ),
        sa.ForeignKeyConstraint(
            ["wallet_id"], ["wallets.id"], name=op.f("fk_ledger_entries_wallet_id_wallets")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
    )
    op.create_index(op.f("ix_ledger_entries_transfer_id"), "ledger_entries", ["transfer_id"])
    op.create_index("ix_ledger_entries_wallet_id_id", "ledger_entries", ["wallet_id", "id"])

    # The ledger is insert-only. This trigger makes PostgreSQL itself refuse any UPDATE or
    # DELETE, so not even a bug in the app or a mistaken manual query can rewrite history.
    # A correction is always a new transfer that reverses the old one.
    op.execute(
        """
        CREATE FUNCTION ledger_entries_insert_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'ledger_entries is insert-only: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER ledger_entries_insert_only
        BEFORE UPDATE OR DELETE ON ledger_entries
        FOR EACH ROW EXECUTE FUNCTION ledger_entries_insert_only()
        """
    )

    # The system wallet: where deposits come from (the outside world, a bank).
    op.execute("INSERT INTO wallets (user_id, kind, currency) VALUES (NULL, 'system', 'MAD')")


def downgrade() -> None:
    op.execute("DROP TRIGGER ledger_entries_insert_only ON ledger_entries")
    op.execute("DROP FUNCTION ledger_entries_insert_only()")
    op.drop_index("ix_ledger_entries_wallet_id_id", table_name="ledger_entries")
    op.drop_index(op.f("ix_ledger_entries_transfer_id"), table_name="ledger_entries")
    op.drop_table("ledger_entries")
    op.drop_index(op.f("ix_transfers_to_wallet_id"), table_name="transfers")
    op.drop_index(op.f("ix_transfers_from_wallet_id"), table_name="transfers")
    op.drop_table("transfers")
    op.drop_index(
        "uq_wallets_system_currency",
        table_name="wallets",
        postgresql_where=sa.text("kind = 'system'"),
    )
    op.drop_table("wallets")
