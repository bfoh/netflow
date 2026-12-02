"""where a plan runs: the person's choice and the address each device was reached at (v112, D-146)

``deployments.via_choice``: None runs the plan at the device's network address first, then
its bench address (D-135, as before); "bench" or "network" runs it at that address only.
``deployment_targets.via`` and ``.address``: the way and address UNDM reached the device at.

Revision ID: e5b2d8c41f07
Revises: c4e8a2f61b97
Create Date: 2026-12-02 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5b2d8c41f07'
down_revision: Union[str, Sequence[str], None] = 'c4e8a2f61b97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('deployments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('via_choice', sa.String(length=10), nullable=True))
    with op.batch_alter_table('deployment_targets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('via', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('address', sa.String(length=255), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('deployment_targets', schema=None) as batch_op:
        batch_op.drop_column('address')
        batch_op.drop_column('via')
    with op.batch_alter_table('deployments', schema=None) as batch_op:
        batch_op.drop_column('via_choice')
