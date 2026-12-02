"""Add shipment tracking and its audit ledger."""
from alembic import op
import sqlalchemy as sa

revision = '004_shipments'
down_revision = '003_orders'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create shipment and history tables without modifying existing records."""
    op.create_table('shipments', sa.Column('id', sa.Integer, primary_key=True), sa.Column('tracking_reference', sa.String(80), nullable=False, unique=True), sa.Column('carrier', sa.String(120), nullable=False), sa.Column('order_id', sa.Integer, sa.ForeignKey('purchase_orders.id', ondelete='RESTRICT')), sa.Column('origin', sa.String(200), nullable=False), sa.Column('warehouse', sa.String(120), sa.ForeignKey('warehouses.name', ondelete='RESTRICT'), nullable=False), sa.Column('promised_date', sa.Date, nullable=False), sa.Column('eta', sa.Date, nullable=False), sa.Column('status', sa.String(30), nullable=False), sa.Column('exception_reason', sa.String(500)), sa.Column('escalated', sa.Boolean, nullable=False, server_default=sa.false()), sa.CheckConstraint("status IN ('Scheduled', 'In Transit', 'Customs Hold', 'Delayed', 'Delivered')", name='ck_shipment_status'))
    for column in ('carrier', 'order_id', 'warehouse', 'status'):
        op.create_index(f'ix_shipments_{column}', 'shipments', [column])
    op.create_table('shipment_audit', sa.Column('id', sa.Integer, primary_key=True), sa.Column('shipment_id', sa.Integer, sa.ForeignKey('shipments.id', ondelete='RESTRICT'), nullable=False), sa.Column('actor_id', sa.Integer, sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False), sa.Column('actor_name', sa.String(120), nullable=False), sa.Column('entity_reference', sa.String(80), nullable=False), sa.Column('action', sa.String(30), nullable=False), sa.Column('previous_value', sa.Text, nullable=False), sa.Column('new_value', sa.Text, nullable=False), sa.Column('reason', sa.String(500)), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_shipment_audit_shipment_id', 'shipment_audit', ['shipment_id'])
    op.create_index('ix_shipment_audit_created_at', 'shipment_audit', ['created_at'])


def downgrade() -> None:
    """Remove shipment history and tracking tables."""
    op.drop_table('shipment_audit')
    op.drop_table('shipments')
