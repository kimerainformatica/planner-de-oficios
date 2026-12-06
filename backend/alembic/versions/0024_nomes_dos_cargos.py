"""Nomes dos cargos editáveis pelo MASTER

- `cargos_nomes`: o nome que o MASTER deu a um cargo da lista (o código continua o mesmo em `usuarios.cargo`).
  Sem linha, vale o nome que vem no código (app/services/cargos.py).

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cargos_nomes",
        sa.Column("valor", sa.String(40), primary_key=True),
        sa.Column("rotulo", sa.String(120), nullable=False),
        sa.Column("alterado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("cargos_nomes")
