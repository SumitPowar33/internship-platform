"""public portfolio fields on users

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("portfolio_handle", sa.String(length=30), nullable=True))
    op.add_column("users", sa.Column("portfolio_public", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("users", sa.Column("portfolio_headline", sa.String(length=140), server_default="", nullable=False))
    op.create_unique_constraint("uq_users_portfolio_handle", "users", ["portfolio_handle"])


def downgrade() -> None:
    op.drop_constraint("uq_users_portfolio_handle", "users", type_="unique")
    op.drop_column("users", "portfolio_headline")
    op.drop_column("users", "portfolio_public")
    op.drop_column("users", "portfolio_handle")
