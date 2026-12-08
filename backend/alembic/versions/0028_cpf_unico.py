"""CPF único por pessoa (2.10)

O CPF passa a ser pedido no primeiro acesso de quem ainda não tem (menos o técnico das empresas terceirizadas) e é
por ele que a assinatura do GOV.BR é conferida: dois cadastros com o mesmo CPF confundiriam quem assinou. Vazio
continua permitido (o índice único aceita vários nulos).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-08
"""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint("uk_usuario_cpf", "usuarios", ["cpf"])


def downgrade() -> None:
    op.drop_constraint("uk_usuario_cpf", "usuarios", type_="unique")
