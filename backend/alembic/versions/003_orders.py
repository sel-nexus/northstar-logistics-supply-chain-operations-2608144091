"""Add warehouse identities and purchase order history."""
from alembic import op
import sqlalchemy as sa

revision = "003_orders"
down_revision = "002_suppliers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Preserve existing destinations and create order tables."""
    op.create_table("warehouses", sa.Column("name", sa.String(120), primary_key=True), sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute("INSERT INTO warehouses (name) SELECT DISTINCT warehouse FROM inventory_items")
    op.create_table("purchase_orders", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("po_number", sa.String(80), nullable=False, unique=True), sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False), sa.Column("warehouse", sa.String(120), sa.ForeignKey("warehouses.name", ondelete="RESTRICT"), nullable=False), sa.Column("expected_date", sa.Date(), nullable=False), sa.Column("status", sa.String(30), nullable=False), sa.CheckConstraint("status IN ('Draft', 'Pending Approval', 'Approved', 'Partially Received', 'Received', 'Rejected', 'Cancelled')", name="ck_order_status"))
    op.create_index("ix_purchase_orders_supplier_id", "purchase_orders", ["supplier_id"])
    op.create_table("order_lines", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("order_id", sa.Integer(), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False), sa.Column("sku", sa.String(80), nullable=False), sa.Column("quantity", sa.Integer(), nullable=False), sa.Column("received", sa.Integer(), nullable=False), sa.Column("unit_price", sa.Numeric(12, 2), nullable=False), sa.UniqueConstraint("order_id", "sku", name="uq_order_sku"), sa.CheckConstraint("quantity > 0 AND received >= 0 AND received <= quantity AND unit_price >= 0", name="ck_order_line_values"))
    op.create_index("ix_order_lines_order_id", "order_lines", ["order_id"])
    op.create_table("order_audit", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("order_id", sa.Integer(), sa.ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False), sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("actor_name", sa.String(120), nullable=False), sa.Column("entity_reference", sa.String(80), nullable=False), sa.Column("action", sa.String(30), nullable=False), sa.Column("previous_value", sa.Text(), nullable=False), sa.Column("new_value", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_order_audit_order_id", "order_audit", ["order_id"])


def downgrade() -> None:
    """Remove order records before their warehouse identities."""
    op.drop_table("order_audit")
    op.drop_table("order_lines")
    op.drop_table("purchase_orders")
    op.drop_table("warehouses")
