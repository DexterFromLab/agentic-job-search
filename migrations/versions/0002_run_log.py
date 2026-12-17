"""Run log, offer exceptions, research note publication dates.

* ``run_log``: routine checks (search scans, mailbox checks, liveness checks), recorded
  also when nothing new was found, so the session brief can say when each last ran.
* ``offers.user_exception``: the user's reason for planning an offer despite its
  evaluation.
* ``research_notes.published_at``: publication date of the source.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('run_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('source', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('started_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    sa.Column('finished_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    sa.Column('items_seen', sa.Integer(), nullable=True),
    sa.Column('items_new', sa.Integer(), nullable=True),
    sa.Column('note', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('run_log', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_run_log_finished_at'), ['finished_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_run_log_kind'), ['kind'], unique=False)

    with op.batch_alter_table('offers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_exception', sqlmodel.sql.sqltypes.AutoString(), nullable=True))

    with op.batch_alter_table('research_notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('published_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('research_notes', schema=None) as batch_op:
        batch_op.drop_column('published_at')

    with op.batch_alter_table('offers', schema=None) as batch_op:
        batch_op.drop_column('user_exception')

    with op.batch_alter_table('run_log', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_run_log_kind'))
        batch_op.drop_index(batch_op.f('ix_run_log_finished_at'))

    op.drop_table('run_log')
