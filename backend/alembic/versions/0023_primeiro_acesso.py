"""Primeiro acesso: senha provisória e registro no conselho de classe

- `usuarios.trocar_senha`: a senha foi criada ou redefinida por um administrador; no próximo acesso a pessoa troca a
  senha antes de usar o sistema. Quem já existe começa sem a obrigação.
- `usuarios.conselho`, `conselho_numero`, `conselho_uf`: o registro no conselho de classe (CRO, COREN, CRM…),
  obrigatório para os cargos da saúde. Quem tem um desses cargos e não tem o registro é pedido no próximo acesso.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("usuarios") as t:
        t.add_column(sa.Column("conselho", sa.String(10), nullable=True))
        t.add_column(sa.Column("conselho_numero", sa.String(20), nullable=True))
        t.add_column(sa.Column("conselho_uf", sa.String(2), nullable=True))
        t.add_column(sa.Column("trocar_senha", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as t:
        t.drop_column("trocar_senha")
        t.drop_column("conselho_uf")
        t.drop_column("conselho_numero")
        t.drop_column("conselho")
