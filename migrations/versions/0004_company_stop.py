"""Stopped companies.

* ``companies.stop_reason``: the user's reason for not applying to this company any more
  (``ajs companies stop``). While it is set, the plan skips the company's offers and
  ``apps create``, ``apply prepare`` and the approval gate refuse them.
* ``companies.stopped_at``: when the stop was recorded.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('companies', schema=None) as batch_op:
        batch_op.add_column(sa.Column('stop_reason', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
        batch_op.add_column(sa.Column('stopped_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('companies', schema=None) as batch_op:
        batch_op.drop_column('stopped_at')
        batch_op.drop_column('stop_reason')
