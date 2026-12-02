"""Add the supplier registry and SKU pricing."""
from alembic import op
import sqlalchemy as sa

revision = "002_suppliers"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create supplier and price tables without changing existing data."""
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("contact_name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("region", sa.String(120), nullable=False),
        sa.Column("lead_days", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint("lead_days >= 0 AND lead_days <= 3650", name="ck_supplier_lead_days"),
    )
    op.create_table(
        "supplier_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sku", sa.String(80), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("supplier_id", "sku", name="uq_supplier_price_sku"),
        sa.CheckConstraint("unit_price >= 0", name="ck_supplier_price_nonnegative"),
    )
    op.create_index("ix_supplier_prices_supplier_id", "supplier_prices", ["supplier_id"])


def downgrade() -> None:
    """Remove supplier prices before their parent records."""
    op.drop_table("supplier_prices")
    op.drop_table("suppliers")
