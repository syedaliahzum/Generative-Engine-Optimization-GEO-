"""add competitor_id to products

Revision ID: 004
Revises: 003
Create Date: 2025-11-17 12:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '004'
down_revision = '003'
branch_labels = None
depends_on = None


def upgrade():
    # Add competitor_id column to products table
    op.add_column('products', sa.Column('competitor_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'products_competitor_id_fkey',
        'products', 'competitors',
        ['competitor_id'], ['id'],
        ondelete='CASCADE'
    )


def downgrade():
    # Remove competitor_id column from products table
    op.drop_constraint('products_competitor_id_fkey', 'products', type_='foreignkey')
    op.drop_column('products', 'competitor_id')
