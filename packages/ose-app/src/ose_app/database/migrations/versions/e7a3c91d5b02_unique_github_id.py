"""One user per GitHub id

Revision ID: e7a3c91d5b02
Revises: abc5f3fb8860
Create Date: 2026-12-04 12:00:00.000000

Logins used to look users up by their access token, so every new token created another row for the same GitHub
account. Only the newest row per GitHub id is kept, since it holds the latest token.
"""
from alembic import op

# revision identifiers, used by Alembic.
revision = 'e7a3c91d5b02'
down_revision = 'abc5f3fb8860'
branch_labels = None
depends_on = None


def upgrade():
    # The derived table lets MySQL delete from the table it selects from
    op.execute(
        "delete from users where id not in "
        "(select id from (select max(id) as id from users group by github_id) as newest)"
    )

    with op.batch_alter_table("users") as batch:
        batch.create_unique_constraint("uq_users_github_id", ["github_id"])


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("uq_users_github_id", type_="unique")
