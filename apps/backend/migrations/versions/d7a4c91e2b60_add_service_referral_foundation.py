"""add service referral foundation

Revision ID: d7a4c91e2b60
Revises: c4e8a91d2f70
Create Date: 2026-11-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a4c91e2b60"
down_revision: Union[str, Sequence[str], None] = "c4e8a91d2f70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reward_campaigns",
        sa.Column("minimum_service_amount", sa.Numeric(12, 2), nullable=True),
    )
    op.create_table(
        "reward_campaign_services",
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["campaign_id"], ["reward_campaigns.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["service_id"], ["services.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("campaign_id", "service_id"),
    )

    op.create_table(
        "service_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(120), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customers.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["service_id"], ["services.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["admin_users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reference"),
    )
    op.create_index(
        "ix_service_transactions_customer_id",
        "service_transactions", ["customer_id"],
    )
    op.create_index(
        "ix_service_transactions_service_id",
        "service_transactions", ["service_id"],
    )

    op.create_table(
        "referral_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("referrer_customer_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"], ["reward_campaigns.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["referrer_customer_id"], ["customers.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index(
        "ix_referral_invites_campaign_id",
        "referral_invites", ["campaign_id"],
    )
    op.create_index(
        "ix_referral_invites_referrer_customer_id",
        "referral_invites", ["referrer_customer_id"],
    )
    op.create_index(
        "ix_referral_invites_code_hash",
        "referral_invites", ["code_hash"], unique=True,
    )
    op.create_index(
        "ix_referral_invites_is_active",
        "referral_invites", ["is_active"],
    )

    op.add_column(
        "referrals",
        sa.Column("qualifying_service_transaction_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_referrals_qualifying_service_transaction",
        "referrals",
        "service_transactions",
        ["qualifying_service_transaction_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_referral_campaign_qualifying_service_transaction",
        "referrals",
        ["campaign_id", "qualifying_service_transaction_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_referral_campaign_qualifying_service_transaction",
        "referrals",
        type_="unique",
    )
    op.drop_constraint(
        "fk_referrals_qualifying_service_transaction",
        "referrals",
        type_="foreignkey",
    )
    op.drop_column("referrals", "qualifying_service_transaction_id")

    op.drop_index("ix_referral_invites_is_active", table_name="referral_invites")
    op.drop_index("ix_referral_invites_code_hash", table_name="referral_invites")
    op.drop_index(
        "ix_referral_invites_referrer_customer_id", table_name="referral_invites"
    )
    op.drop_index("ix_referral_invites_campaign_id", table_name="referral_invites")
    op.drop_table("referral_invites")

    op.drop_index(
        "ix_service_transactions_service_id", table_name="service_transactions"
    )
    op.drop_index(
        "ix_service_transactions_customer_id", table_name="service_transactions"
    )
    op.drop_table("service_transactions")
    op.drop_table("reward_campaign_services")
    op.drop_column("reward_campaigns", "minimum_service_amount")
