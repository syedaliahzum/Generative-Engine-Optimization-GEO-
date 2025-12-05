"""Add Google OAuth fields to users

Revision ID: 003
Revises: 002
Create Date: 2025-01-11 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add google_id and avatar_url columns to users table, make password_hash nullable."""
    # Add OAuth fields
    op.add_column('users', sa.Column('google_id', sa.String(length=255), nullable=True))
    op.add_column('users', sa.Column('avatar_url', sa.String(length=500), nullable=True))

    # Create indexes
    op.create_index(op.f('ix_users_google_id'), 'users', ['google_id'], unique=True)

    # Make password_hash nullable for OAuth users
    op.alter_column('users', 'password_hash',
               existing_type=sa.String(length=255),
               nullable=True)


def downgrade() -> None:
    """Remove Google OAuth fields and revert password_hash to required."""
    # Drop indexes
    op.drop_index(op.f('ix_users_google_id'), table_name='users')

    # Remove columns
    op.drop_column('users', 'avatar_url')
    op.drop_column('users', 'google_id')

    # Make password_hash required again (may fail if OAuth users exist)
    op.alter_column('users', 'password_hash',
               existing_type=sa.String(length=255),
               nullable=False)
