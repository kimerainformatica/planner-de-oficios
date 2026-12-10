"""Manutenções: conclusão do chamado em campos, relatório com término e cronograma das preventivas (2.11)

- `chamados`: o resultado, a solução, como o equipamento ficou, o que ficou pendente e quem concluiu (antes só texto na
  linha do tempo). Os chamados já concluídos ficam sem esses campos: o relatório usa o texto da conclusão.
- `relatorios_tecnicos.termino_em`: fim do atendimento (a duração sai no PDF).
- `planos_preventiva`: o checklist da rotina e a opção de passar o fim de semana para a segunda-feira.
- `preventivas`: as respostas do checklist e o reagendamento (a data de origem e o histórico da mudança).

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

SITUACOES = ("OPERANDO", "OPERANDO_COM_RESTRICAO", "PARADO", "AGUARDANDO_PECA", "NAO_SE_APLICA")


def upgrade() -> None:
    op.add_column("chamados", sa.Column(
        "resultado", sa.Enum("RESOLVIDO", "PROVISORIO", "NAO_RESOLVIDO", name="resultado_chamado"), nullable=True))
    op.add_column("chamados", sa.Column("solucao", sa.Text(), nullable=True))
    op.add_column("chamados", sa.Column("situacao_final", sa.Enum(*SITUACOES, name="situacao_equipamento"), nullable=True))
    op.add_column("chamados", sa.Column("pendencias", sa.Text(), nullable=True))
    op.add_column("chamados", sa.Column("concluido_por_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_chamado_concluido_por", "chamados", "usuarios", ["concluido_por_id"], ["id"],
                          ondelete="SET NULL")

    op.add_column("relatorios_tecnicos", sa.Column("termino_em", sa.DateTime(), nullable=True))

    op.add_column("planos_preventiva", sa.Column("itens", sa.JSON(), nullable=True))
    op.add_column("planos_preventiva", sa.Column("dia_util", sa.Boolean(), nullable=False, server_default="0"))

    op.add_column("preventivas", sa.Column("checklist", sa.JSON(), nullable=True))
    op.add_column("preventivas", sa.Column("data_original", sa.Date(), nullable=True))
    op.add_column("preventivas", sa.Column("reagendamento", sa.Text(), nullable=True))


def downgrade() -> None:
    # Apaga os campos da conclusão (o texto continua na linha do tempo), os checklists e o histórico dos reagendamentos
    for coluna in ("reagendamento", "data_original", "checklist"):
        op.drop_column("preventivas", coluna)
    for coluna in ("dia_util", "itens"):
        op.drop_column("planos_preventiva", coluna)
    op.drop_column("relatorios_tecnicos", "termino_em")
    op.drop_constraint("fk_chamado_concluido_por", "chamados", type_="foreignkey")
    for coluna in ("concluido_por_id", "pendencias", "situacao_final", "solucao", "resultado"):
        op.drop_column("chamados", coluna)
