"""add the support role

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-21 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A CHECK constraint can't be altered in place: drop it and add the wider one.
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(
        op.f("ck_users_role"), "users", "role IN ('user', 'support', 'admin')"
    )


def downgrade() -> None:
    # Support staff become customers again; the old constraint wouldn't accept them.
    op.execute("UPDATE users SET role = 'user' WHERE role = 'support'")
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('user', 'admin')")
