"""orders and payment verification

Revision ID: 8b83f714f2d5
Revises: 71aaad0f6709
Create Date: 2026-11-06 01:48:31.200724

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '8b83f714f2d5'
down_revision: Union[str, Sequence[str], None] = '71aaad0f6709'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # --------------------------------------------------
    # 1. Receiving accounts
    # --------------------------------------------------

    op.create_table(
        'receiving_accounts',
        sa.Column(
            'method',
            sa.Enum(
                'TELEBIRR',
                'CBE_BIRR',
                'BANK_TRANSFER',
                name='paymentmethod',
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column('label', sa.String(length=100), nullable=False),
        sa.Column('account_name', sa.String(length=150), nullable=False),
        sa.Column('account_number', sa.String(length=50), nullable=False),
        sa.Column('instructions', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('id'),
    )

    # --------------------------------------------------
    # 2. Registered devices
    # --------------------------------------------------

    op.create_table(
        'devices',
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('receiving_account_id', sa.Uuid(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['receiving_account_id'],
            ['receiving_accounts.id'],
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_index(
        op.f('ix_devices_key_hash'),
        'devices',
        ['key_hash'],
        unique=True,
    )

    # --------------------------------------------------
    # 3. Independent bank transactions
    # --------------------------------------------------

    op.create_table(
        'bank_transactions',
        sa.Column('device_id', sa.Uuid(), nullable=False),
        sa.Column('receiving_account_id', sa.Uuid(), nullable=True),
        sa.Column(
            'method',
            sa.Enum(
                'TELEBIRR',
                'CBE_BIRR',
                'BANK_TRANSFER',
                name='paymentmethod',
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column('reference', sa.String(length=100), nullable=False),
        sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('sender_name', sa.String(length=150), nullable=True),
        sa.Column('sender_phone', sa.String(length=20), nullable=True),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('raw_message', sa.Text(), nullable=False),
        sa.Column(
            'status',
            sa.Enum(
                'UNMATCHED',
                'REVIEW',
                'MATCHED',
                'IGNORED',
                name='banktransactionstatus',
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column('payment_id', sa.Uuid(), nullable=True),
        sa.Column('matched_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('admin_note', sa.Text(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['device_id'],
            ['devices.id'],
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(
            ['payment_id'],
            ['payments.id'],
            ondelete='SET NULL',
        ),
        sa.ForeignKeyConstraint(
            ['receiving_account_id'],
            ['receiving_accounts.id'],
            ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'method',
            'reference',
            name='uq_bank_tx_method_reference',
        ),
        sa.UniqueConstraint('payment_id'),
    )

    op.create_index(
        op.f('ix_bank_transactions_device_id'),
        'bank_transactions',
        ['device_id'],
        unique=False,
    )

    op.create_index(
        op.f('ix_bank_transactions_status'),
        'bank_transactions',
        ['status'],
        unique=False,
    )

    # --------------------------------------------------
    # 4. Change category parent deletion behavior
    # CASCADE -> RESTRICT
    # --------------------------------------------------

    op.drop_constraint(
        'categories_parent_id_fkey',
        'categories',
        type_='foreignkey',
    )

    op.create_foreign_key(
        'categories_parent_id_fkey',
        'categories',
        'categories',
        ['parent_id'],
        ['id'],
        ondelete='RESTRICT',
    )

    # --------------------------------------------------
    # 5. Add order expiration
    # --------------------------------------------------

    op.add_column(
        'orders',
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )

    # --------------------------------------------------
    # 6. Add payment verification fields
    # --------------------------------------------------

    op.add_column(
        'payments',
        sa.Column('claimed_reference', sa.String(length=100), nullable=False),
    )

    op.add_column(
        'payments',
        sa.Column('payer_name', sa.String(length=150), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column('payer_phone', sa.String(length=20), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column(
            'verification_method',
            sa.Enum(
                'AUTO',
                'MANUAL',
                'OVERRIDE',
                name='verificationmethod',
                native_enum=False,
                length=20,
            ),
            nullable=True,
        ),
    )

    op.add_column(
        'payments',
        sa.Column('review_reason', sa.Text(), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column('admin_note', sa.Text(), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    )

    op.add_column(
        'payments',
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    )

    # Add reviewer foreign key
    op.create_foreign_key(
        'payments_reviewed_by_fkey',
        'payments',
        'admin_users',
        ['reviewed_by'],
        ['id'],
        ondelete='SET NULL',
    )

    # --------------------------------------------------
    # 7. Replace old payment reference index
    # --------------------------------------------------

    op.drop_index(
        op.f('ix_payments_reference'),
        table_name='payments',
    )

    op.create_index(
        'ix_payments_method_reference',
        'payments',
        ['method', 'claimed_reference'],
        unique=False,
    )

    # --------------------------------------------------
    # 8. Remove old payment verification fields
    # --------------------------------------------------

    op.drop_column('payments', 'confirmed_at')
    op.drop_column('payments', 'confirmed_by')
    op.drop_column('payments', 'reference')


def downgrade() -> None:
    """Downgrade schema."""

    # --------------------------------------------------
    # 1. Restore old payment fields
    # --------------------------------------------------

    op.add_column(
        'payments',
        sa.Column(
            'reference',
            sa.VARCHAR(length=100),
            autoincrement=False,
            nullable=True,
        ),
    )

    op.add_column(
        'payments',
        sa.Column(
            'confirmed_by',
            sa.UUID(),
            autoincrement=False,
            nullable=True,
        ),
    )

    op.add_column(
        'payments',
        sa.Column(
            'confirmed_at',
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
    )

    # Restore old confirmed_by foreign key
    op.create_foreign_key(
        'payments_confirmed_by_fkey',
        'payments',
        'admin_users',
        ['confirmed_by'],
        ['id'],
        ondelete='SET NULL',
    )

    # --------------------------------------------------
    # 2. Remove new payment verification fields
    # --------------------------------------------------

    op.drop_constraint(
        'payments_reviewed_by_fkey',
        'payments',
        type_='foreignkey',
    )

    op.drop_index(
        'ix_payments_method_reference',
        table_name='payments',
    )

    op.create_index(
        op.f('ix_payments_reference'),
        'payments',
        ['reference'],
        unique=False,
    )

    op.drop_column('payments', 'verified_at')
    op.drop_column('payments', 'reviewed_at')
    op.drop_column('payments', 'reviewed_by')
    op.drop_column('payments', 'admin_note')
    op.drop_column('payments', 'review_reason')
    op.drop_column('payments', 'verification_method')
    op.drop_column('payments', 'payer_phone')
    op.drop_column('payments', 'payer_name')
    op.drop_column('payments', 'claimed_reference')

    # --------------------------------------------------
    # 3. Remove order expiration
    # --------------------------------------------------

    op.drop_column('orders', 'expires_at')

    # --------------------------------------------------
    # 4. Restore category deletion behavior
    # RESTRICT -> CASCADE
    # --------------------------------------------------

    op.drop_constraint(
        'categories_parent_id_fkey',
        'categories',
        type_='foreignkey',
    )

    op.create_foreign_key(
        'categories_parent_id_fkey',
        'categories',
        'categories',
        ['parent_id'],
        ['id'],
        ondelete='CASCADE',
    )

    # --------------------------------------------------
    # 5. Remove bank transactions
    # --------------------------------------------------

    op.drop_index(
        op.f('ix_bank_transactions_status'),
        table_name='bank_transactions',
    )

    op.drop_index(
        op.f('ix_bank_transactions_device_id'),
        table_name='bank_transactions',
    )

    op.drop_table('bank_transactions')

    # --------------------------------------------------
    # 6. Remove devices
    # --------------------------------------------------

    op.drop_index(
        op.f('ix_devices_key_hash'),
        table_name='devices',
    )

    op.drop_table('devices')

    # --------------------------------------------------
    # 7. Remove receiving accounts
    # --------------------------------------------------

    op.drop_table('receiving_accounts')