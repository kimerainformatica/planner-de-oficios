"""Módulos da Visão Clínica no cadastro de acessos (integração: login único com o PLANNER ACQUA)

Os três módulos da Visão Clínica (VC_CLINICA, VC_FATURAMENTO, VC_AUDITORIAS) entram no mesmo cadastro de acessos dos
módulos do PLANNER ACQUA (`usuario_modulos`). CLIENTE = usa o módulo; ADMIN em VC_AUDITORIAS = aprova os relatórios.
Ninguém começa com acesso: o script `scripts/vincular_visao_clinica.py` copia os acessos que cada pessoa já tem lá.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

MODULOS_ANTES = ("OFICIOS", "MANUTENCAO", "DOCUMENTOS")
MODULOS_DEPOIS = (*MODULOS_ANTES, "VC_CLINICA", "VC_FATURAMENTO", "VC_AUDITORIAS")


def upgrade() -> None:
    op.alter_column("usuario_modulos", "modulo", existing_type=sa.Enum(*MODULOS_ANTES, name="modulo"),
                    type_=sa.Enum(*MODULOS_DEPOIS, name="modulo"), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM usuario_modulos WHERE modulo IN ('VC_CLINICA', 'VC_FATURAMENTO', 'VC_AUDITORIAS')")
    op.alter_column("usuario_modulos", "modulo", existing_type=sa.Enum(*MODULOS_DEPOIS, name="modulo"),
                    type_=sa.Enum(*MODULOS_ANTES, name="modulo"), existing_nullable=False)
