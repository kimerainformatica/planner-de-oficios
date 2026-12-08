"""Setores em árvore e hierarquia (2.8)

- `setores`: a árvore da unidade (Diretoria → Coordenação → Setor), cadastrada pelo MASTER.
- `usuarios.setor_id` e `usuarios.nivel`: o setor da pessoa e o nível dela (AUXILIAR, SUPERVISOR, COORDENADOR,
  DIRETOR). Sem nível gravado, vale o do cargo (app/services/hierarquia.py). Ninguém começa com setor: até o MASTER
  montar a árvore, cada um continua vendo só o que é seu.
- `documentos.aprovador_*` e o papel APROVADOR: o diretor que assina por último o ofício externo.

Nada do que já existe muda (os documentos emitidos mantêm o hash: o aprovador só entra no conteúdo quando existe).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

PAPEIS_ANTES = ("ELABORADOR", "VALIDADOR")
PAPEIS_DEPOIS = (*PAPEIS_ANTES, "APROVADOR")
NIVEIS = ("AUXILIAR", "SUPERVISOR", "COORDENADOR", "DIRETOR")
TIPOS_SETOR = ("DIRETORIA", "COORDENACAO", "SETOR")


def upgrade() -> None:
    op.create_table(
        "setores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nome", sa.String(80), nullable=False),
        sa.Column("tipo", sa.Enum(*TIPOS_SETOR, name="tipo_setor"), nullable=False),
        sa.Column("pai_id", sa.Integer(), sa.ForeignKey("setores.id", ondelete="RESTRICT", name="fk_setor_pai"),
                  nullable=True),
        sa.Column("ordem", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("pai_id", "nome", name="uk_setor_nome"),
    )
    op.create_index("ix_setores_pai_id", "setores", ["pai_id"])

    op.add_column("usuarios", sa.Column("setor_id", sa.Integer(), nullable=True))
    op.add_column("usuarios", sa.Column("nivel", sa.Enum(*NIVEIS, name="nivel_hierarquia"), nullable=True))
    op.create_foreign_key("fk_usuario_setor", "usuarios", "setores", ["setor_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_usuarios_setor_id", "usuarios", ["setor_id"])

    op.add_column("documentos", sa.Column("aprovador_id", sa.Integer(), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_nome", sa.String(120), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_cargo", sa.String(120), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_ident", sa.String(30), nullable=True))
    op.create_foreign_key("fk_documento_aprovador", "documentos", "usuarios", ["aprovador_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_documentos_aprovador_id", "documentos", ["aprovador_id"])

    op.alter_column("documento_assinaturas", "papel", existing_type=sa.Enum(*PAPEIS_ANTES, name="papel_assinatura"),
                    type_=sa.Enum(*PAPEIS_DEPOIS, name="papel_assinatura"), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM documento_assinaturas WHERE papel = 'APROVADOR'")
    op.alter_column("documento_assinaturas", "papel", existing_type=sa.Enum(*PAPEIS_DEPOIS, name="papel_assinatura"),
                    type_=sa.Enum(*PAPEIS_ANTES, name="papel_assinatura"), existing_nullable=False)
    op.drop_constraint("fk_documento_aprovador", "documentos", type_="foreignkey")
    op.drop_index("ix_documentos_aprovador_id", table_name="documentos")
    for coluna in ("aprovador_ident", "aprovador_cargo", "aprovador_nome", "aprovador_id"):
        op.drop_column("documentos", coluna)
    op.drop_constraint("fk_usuario_setor", "usuarios", type_="foreignkey")
    op.drop_index("ix_usuarios_setor_id", table_name="usuarios")
    op.drop_column("usuarios", "nivel")
    op.drop_column("usuarios", "setor_id")
    op.drop_index("ix_setores_pai_id", table_name="setores")
    op.drop_table("setores")
