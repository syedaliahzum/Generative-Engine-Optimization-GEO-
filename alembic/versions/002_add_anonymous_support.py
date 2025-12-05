"""Add anonymous user support

Revision ID: 002
Revises: 001
Create Date: 2025-10-24

"""
from alembic import op
import sqlalchemy as sa
from datetime import datetime


# revision identifiers, used by Alembic.
revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade():
    """Add support for anonymous product analysis."""

    # Add new fields to products table
    op.add_column('products', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('products', sa.Column('ip_address', sa.String(50), nullable=True))

    # Create index for cleanup queries
    op.create_index(
        'idx_products_expires_at',
        'products',
        ['expires_at'],
        postgresql_where=sa.text('organization_id = 0')
    )

    # Create index on ip_address for rate limiting
    op.create_index('idx_products_ip_address', 'products', ['ip_address'])

    # Insert anonymous organization (ID will be auto-assigned)
    # We'll use a special convention: if organization name is "Anonymous System", it's the anonymous org
    op.execute("""
        INSERT INTO organizations (name, subscription_tier, max_products, max_prompts, max_checks_per_day, is_active, settings, created_at, updated_at)
        VALUES ('Anonymous System', 'anonymous', 0, 0, 2, true, '{}', NOW(), NOW())
        ON CONFLICT DO NOTHING
    """)


def downgrade():
    """Remove anonymous support."""

    # Remove indexes
    op.drop_index('idx_products_ip_address', table_name='products')
    op.drop_index('idx_products_expires_at', table_name='products')

    # Remove columns
    op.drop_column('products', 'ip_address')
    op.drop_column('products', 'expires_at')

    # Delete anonymous organization
    op.execute("DELETE FROM organizations WHERE name = 'Anonymous System'")
