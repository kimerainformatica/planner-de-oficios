"""Aprovação da Direção com um ou mais diretores (2.9)

- `documento_aprovadores`: os diretores que aprovam o documento (todo documento tem um ou mais; assinam por último).
  O aprovador único da 2.8 (`documentos.aprovador_*`) passa para cá e as colunas saem.
- `documento_assinaturas`: a chave única passa a ser (documento, papel, usuário), para caber uma assinatura de cada
  diretor. Os papéis de quem elaborou e do De acordo continuam com uma assinatura só (o app garante).

O hash dos documentos emitidos não muda: com um diretor só, o conteúdo traz os mesmos campos da 2.8.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documento_aprovadores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("documento_id", sa.Integer(), sa.ForeignKey("documentos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ordem", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("cargo", sa.String(120), nullable=True),
        sa.Column("ident", sa.String(30), nullable=True),
        sa.UniqueConstraint("documento_id", "usuario_id", name="uk_aprovador_usuario"),
    )
    op.create_index("ix_documento_aprovadores_usuario_id", "documento_aprovadores", ["usuario_id"])
    op.execute(
        "INSERT INTO documento_aprovadores (documento_id, usuario_id, ordem, nome, cargo, ident) "
        "SELECT id, aprovador_id, 0, aprovador_nome, aprovador_cargo, aprovador_ident FROM documentos "
        "WHERE aprovador_nome IS NOT NULL"
    )
    op.drop_constraint("fk_documento_aprovador", "documentos", type_="foreignkey")
    op.drop_index("ix_documentos_aprovador_id", table_name="documentos")
    for coluna in ("aprovador_ident", "aprovador_cargo", "aprovador_nome", "aprovador_id"):
        op.drop_column("documentos", coluna)

    # A chave nova começa por documento_id: serve à chave estrangeira antes de a antiga sair
    op.create_unique_constraint("uk_assinatura_papel_usuario", "documento_assinaturas",
                                ["documento_id", "papel", "usuario_id"])
    op.drop_constraint("uk_assinatura_papel", "documento_assinaturas", type_="unique")


def downgrade() -> None:
    # Volta a um diretor por documento: fica o primeiro (as outras assinaturas da Direção saem)
    op.execute(
        "DELETE a FROM documento_assinaturas a JOIN documento_assinaturas b ON a.documento_id = b.documento_id "
        "AND a.papel = b.papel AND a.id > b.id"
    )
    op.create_unique_constraint("uk_assinatura_papel", "documento_assinaturas", ["documento_id", "papel"])
    op.drop_constraint("uk_assinatura_papel_usuario", "documento_assinaturas", type_="unique")

    op.add_column("documentos", sa.Column("aprovador_id", sa.Integer(), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_nome", sa.String(120), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_cargo", sa.String(120), nullable=True))
    op.add_column("documentos", sa.Column("aprovador_ident", sa.String(30), nullable=True))
    op.create_foreign_key("fk_documento_aprovador", "documentos", "usuarios", ["aprovador_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_documentos_aprovador_id", "documentos", ["aprovador_id"])
    op.execute(
        "UPDATE documentos d JOIN documento_aprovadores a ON a.documento_id = d.id AND a.ordem = "
        "(SELECT MIN(x.ordem) FROM documento_aprovadores x WHERE x.documento_id = d.id) "
        "SET d.aprovador_id = a.usuario_id, d.aprovador_nome = a.nome, d.aprovador_cargo = a.cargo, "
        "d.aprovador_ident = a.ident"
    )
    op.drop_index("ix_documento_aprovadores_usuario_id", table_name="documento_aprovadores")
    op.drop_table("documento_aprovadores")
