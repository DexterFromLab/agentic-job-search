"""Unknown salary periods, exclusions fingerprint on evaluations.

* ``offers.salary_period_inferred``: the period the derived monthly values assume when
  the posting states none (inferred from the size of the amounts only when unambiguous).
  A missing ``salary_period`` no longer means "month": the monthly values computed under
  that assumption are cleared here and recomputed from the profile after the upgrade
  (``ajs.db.ensure_migrated``); until then they read as unknown.
* ``evaluations.exclusions_sha256``: fingerprint of the profile exclusions an evaluation
  was made with, so a plan can list offers graded before the exclusions changed.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17
"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('offers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('salary_period_inferred', sqlmodel.sql.sqltypes.AutoString(), nullable=True))

    with op.batch_alter_table('evaluations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('exclusions_sha256', sqlmodel.sql.sqltypes.AutoString(), nullable=True))

    op.execute(
        "UPDATE offers SET salary_monthly_min = NULL, salary_monthly_max = NULL, salary_monthly_currency = NULL "
        "WHERE salary_period IS NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table('evaluations', schema=None) as batch_op:
        batch_op.drop_column('exclusions_sha256')

    with op.batch_alter_table('offers', schema=None) as batch_op:
        batch_op.drop_column('salary_period_inferred')
