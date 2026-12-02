"""Create the initial inventory and audit schema."""
from alembic import op
import sqlalchemy as sa

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create staff, stock and immutable adjustment records."""
    op.create_table("users", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("email", sa.String(255), nullable=False), sa.Column("name", sa.String(120), nullable=False), sa.Column("role", sa.String(30), nullable=False), sa.Column("password_hash", sa.String(255), nullable=False), sa.CheckConstraint("role IN ('coordinator', 'procurement', 'manager')", name="ck_user_role"))
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("inventory_items", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("sku", sa.String(80), nullable=False), sa.Column("name", sa.String(200), nullable=False), sa.Column("category", sa.String(40), nullable=False), sa.Column("warehouse", sa.String(120), nullable=False), sa.Column("location", sa.String(80), nullable=False), sa.Column("on_hand", sa.Integer(), nullable=False), sa.Column("reserved", sa.Integer(), nullable=False), sa.Column("reorder_threshold", sa.Integer(), nullable=False), sa.Column("unit_cost", sa.Numeric(12, 2), nullable=False), sa.UniqueConstraint("sku", "warehouse", name="uq_inventory_sku_warehouse"), sa.CheckConstraint("on_hand >= 0 AND reserved >= 0 AND reorder_threshold >= 0 AND unit_cost >= 0", name="ck_inventory_nonnegative"), sa.CheckConstraint("category IN ('Raw Materials', 'Packaging', 'Finished Goods', 'Spare Parts')", name="ck_inventory_category"))
    for column in ("sku", "name", "category", "warehouse"):
        op.create_index(f"ix_inventory_items_{column}", "inventory_items", [column])
    op.create_table("audit_entries", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("inventory_id", sa.Integer(), sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False), sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("actor_name", sa.String(120), nullable=False), sa.Column("entity_reference", sa.String(220), nullable=False), sa.Column("previous_value", sa.Integer(), nullable=False), sa.Column("new_value", sa.Integer(), nullable=False), sa.Column("reason", sa.String(500), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    for column in ("inventory_id", "actor_id", "created_at"):
        op.create_index(f"ix_audit_entries_{column}", "audit_entries", [column])


def downgrade() -> None:
    """Remove this revision's tables in dependency order."""
    op.drop_table("audit_entries")
    op.drop_table("inventory_items")
    op.drop_table("users")
