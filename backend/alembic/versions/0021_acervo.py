"""Acervo: arquivos da instituição, controle de documentos (ONA) e o documento controlado

- as pastas ganham subpastas (`pai_id`); o nome passa a não se repetir só dentro da mesma pasta;
- a tabela `acervo_arquivos` (arquivos enviados ou importados das pastas da Qualidade, com código, versão, emissão e
  próxima revisão);
- os modelos ganham a estrutura CONTROLADO (POP, protocolo, política…) e o tipo por extenso, os aprovadores, o prazo
  de revisão e a capa (com capa e sumário, ou formulário); os documentos, o `controle` (código, versão, revisão e
  histórico) e o arquivo do acervo de onde foram construídos (`acervo_origem_id`);
- a tabela `documentos_imagens` (as figuras do texto dos documentos, guardadas pelo SHA-256);
- o item do acervo marca o texto lido por OCR (`ocr`).
Nada do que existe muda: os documentos emitidos continuam iguais (o hash deles não inclui o `controle`).
Para voltar (downgrade), não pode haver subpastas, documentos controlados nem modelos controlados.

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

ESTRUTURA_ANTIGA = sa.Enum("EXTERNO", "INTERNO", "SIMPLES", name="estrutura_documento")
ESTRUTURA_NOVA = sa.Enum("EXTERNO", "INTERNO", "SIMPLES", "CONTROLADO", name="estrutura_documento")
SITUACAO = sa.Enum("VIGENTE", "OBSOLETO", name="situacao_arquivo")


def _unicos_so_do_nome() -> list[str]:
    """O UNIQUE(nome) da 0020 (no MySQL é um índice chamado "nome")."""
    insp = sa.inspect(op.get_bind())
    nomes = {u["name"] for u in insp.get_unique_constraints("pastas_documento") if u["column_names"] == ["nome"]}
    nomes |= {i["name"] for i in insp.get_indexes("pastas_documento")
              if i.get("unique") and i["column_names"] == ["nome"]}
    return sorted(n for n in nomes if n)


def upgrade() -> None:
    unicos = _unicos_so_do_nome()
    with op.batch_alter_table("pastas_documento") as t:
        for nome in unicos:
            t.drop_constraint(nome, type_="unique")
        t.add_column(sa.Column("pai_id", sa.Integer()))
        t.create_index("ix_pastas_documento_pai_id", ["pai_id"])
        t.create_foreign_key("fk_pasta_pai", "pastas_documento", ["pai_id"], ["id"], ondelete="RESTRICT")
        t.create_unique_constraint("uk_pasta_nome", ["pai_id", "nome"])

    with op.batch_alter_table("modelos_documento") as t:
        t.alter_column("estrutura", existing_type=ESTRUTURA_ANTIGA, type_=ESTRUTURA_NOVA, existing_nullable=False)
        t.add_column(sa.Column("rotulo_tipo", sa.String(120), nullable=False, server_default=""))
        t.add_column(sa.Column("aprovadores", sa.Text()))
        t.add_column(sa.Column("validade_meses", sa.SmallInteger(), nullable=False, server_default="24"))
        t.add_column(sa.Column("capa", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute("UPDATE modelos_documento SET aprovadores = '', atualizado_em = atualizado_em WHERE aprovadores IS NULL")

    with op.batch_alter_table("documentos") as t:
        t.add_column(sa.Column("controle", sa.JSON()))
        # o texto do controlado construído de um protocolo grande passa dos 64 KB do TEXT do MySQL
        t.alter_column("corpo", existing_type=sa.Text(), type_=sa.Text().with_variant(mysql.MEDIUMTEXT(), "mysql"),
                       existing_nullable=False)

    op.create_table(
        "acervo_arquivos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("titulo", sa.String(255), nullable=False),
        sa.Column("codigo", sa.String(60)),
        sa.Column("tipo", sa.String(60)),
        sa.Column("setor", sa.String(80)),
        sa.Column("versao", sa.String(10)),
        sa.Column("emissao", sa.Date()),
        sa.Column("validade", sa.Date()),
        sa.Column("situacao", SITUACAO, nullable=False, server_default="VIGENTE"),
        sa.Column("substitui_id", sa.Integer(),
                  sa.ForeignKey("acervo_arquivos.id", ondelete="SET NULL", name="fk_acervo_substitui")),
        sa.Column("pasta_id", sa.Integer(),
                  sa.ForeignKey("pastas_documento.id", ondelete="SET NULL", name="fk_acervo_pasta")),
        sa.Column("documento_id", sa.Integer(),
                  sa.ForeignKey("documentos.id", ondelete="CASCADE", name="fk_acervo_documento"), unique=True),
        sa.Column("caminho", sa.String(255)),
        sa.Column("nome_original", sa.String(255)),
        sa.Column("mime_type", sa.String(120)),
        sa.Column("tamanho_bytes", sa.Integer()),
        sa.Column("hash_sha256", sa.String(64)),
        sa.Column("texto", sa.Text().with_variant(mysql.MEDIUMTEXT(), "mysql")),
        sa.Column("pesquisavel", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ocr", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("conferido", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("origem", sa.String(500)),
        sa.Column("observacao", sa.String(500)),
        sa.Column("enviado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("obsoleto_em", sa.DateTime()),
        sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("atualizado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("idx_acervo_codigo", "acervo_arquivos", ["codigo", "situacao"])
    op.create_index("idx_acervo_validade", "acervo_arquivos", ["situacao", "validade"])
    op.create_index("ix_acervo_arquivos_tipo", "acervo_arquivos", ["tipo"])
    op.create_index("ix_acervo_arquivos_setor", "acervo_arquivos", ["setor"])
    op.create_index("ix_acervo_arquivos_hash_sha256", "acervo_arquivos", ["hash_sha256"])
    op.create_index("ix_acervo_arquivos_substitui_id", "acervo_arquivos", ["substitui_id"])
    op.create_index("ix_acervo_arquivos_pasta_id", "acervo_arquivos", ["pasta_id"])

    with op.batch_alter_table("documentos") as t:
        t.add_column(sa.Column("acervo_origem_id", sa.Integer()))
        t.create_index("ix_documentos_acervo_origem_id", ["acervo_origem_id"])
        t.create_foreign_key("fk_documento_acervo_origem", "acervo_arquivos", ["acervo_origem_id"], ["id"],
                             ondelete="SET NULL")

    op.create_table(
        "documentos_imagens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("caminho", sa.String(255), nullable=False),
        sa.Column("hash_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(60), nullable=False),
        sa.Column("largura_px", sa.Integer(), nullable=False),
        sa.Column("altura_px", sa.Integer(), nullable=False),
        sa.Column("tamanho_bytes", sa.Integer(), nullable=False),
        sa.Column("enviado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("criado_em", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    bind = op.get_bind()
    impedimentos = {
        "subpastas": "SELECT COUNT(*) FROM pastas_documento WHERE pai_id IS NOT NULL",
        "documentos controlados": "SELECT COUNT(*) FROM documentos WHERE controle IS NOT NULL",
        "modelos controlados": "SELECT COUNT(*) FROM modelos_documento WHERE estrutura = 'CONTROLADO'",
    }
    for nome, sql in impedimentos.items():
        if bind.execute(sa.text(sql)).scalar():
            raise RuntimeError(f"Não dá para voltar para a 0020: há {nome} (apague ou mova antes)")
    op.drop_table("documentos_imagens")
    with op.batch_alter_table("documentos") as t:
        t.drop_constraint("fk_documento_acervo_origem", type_="foreignkey")
        t.drop_index("ix_documentos_acervo_origem_id")
        t.drop_column("acervo_origem_id")
    op.drop_table("acervo_arquivos")
    with op.batch_alter_table("documentos") as t:
        t.drop_column("controle")
        t.alter_column("corpo", existing_type=sa.Text().with_variant(mysql.MEDIUMTEXT(), "mysql"), type_=sa.Text(),
                       existing_nullable=False)
    with op.batch_alter_table("modelos_documento") as t:
        for coluna in ("capa", "validade_meses", "aprovadores", "rotulo_tipo"):
            t.drop_column(coluna)
        t.alter_column("estrutura", existing_type=ESTRUTURA_NOVA, type_=ESTRUTURA_ANTIGA, existing_nullable=False)
    with op.batch_alter_table("pastas_documento") as t:
        t.drop_constraint("uk_pasta_nome", type_="unique")
        t.drop_constraint("fk_pasta_pai", type_="foreignkey")
        t.drop_index("ix_pastas_documento_pai_id")
        t.drop_column("pai_id")
        t.create_unique_constraint("nome", ["nome"])
