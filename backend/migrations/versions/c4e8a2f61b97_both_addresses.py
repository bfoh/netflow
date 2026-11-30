"""each device at its network address and its bench address, not one or the other (v101, D-135)

The system-wide choice "on the bench / in the network" (``projects.reached_via``) is gone:
UNDM tries a device's network address first, then its bench address. Moving a system to the
network had marked its real devices production (D-125); production now follows the address a
connection uses, so those devices are lab devices again, as they were before the move.

Revision ID: c4e8a2f61b97
Revises: 9a1c5e7b3d20
Create Date: 2026-11-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4e8a2f61b97'
down_revision: Union[str, Sequence[str], None] = '9a1c5e7b3d20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Real drivers: the move had marked only these production (simulated devices kept theirs).
_SIMULATED_PREFIX = 'mock.'


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(sa.text(
        "UPDATE devices SET environment = 'lab' WHERE environment = 'production' "
        "AND driver_id NOT LIKE :simulated AND project_id IN "
        "(SELECT id FROM projects WHERE reached_via = 'network')"
    ).bindparams(simulated=_SIMULATED_PREFIX + '%'))
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('reached_via')


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reached_via', sa.String(length=10), nullable=False,
                                      server_default='bench'))
