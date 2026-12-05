"""Cargos da unidade: `usuarios.cargo` deixa de ser texto livre e passa a guardar o código do cargo (até 40 caracteres)

O cargo escrito à mão vira o código do cargo da lista com as mesmas palavras ("TEC. INFORMATICA" →
tecnico_informatica, "GERENTE OPERACIONAL" → gerencia_operacional). O que não corresponde a nenhum cargo fica vazio
(o cargo é opcional) e aparece no log da migração, para ser escolhido no cadastro. Os documentos já feitos não
mudam: o cargo de quem elaborou e de quem assinou fica gravado no próprio documento.

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-30
"""

import logging

import sqlalchemy as sa
from alembic import op

from app.services import cargos

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")
USUARIOS = sa.table("usuarios", sa.column("id", sa.Integer), sa.column("cargo", sa.String))


def upgrade() -> None:
    conexao = op.get_bind()
    linhas = conexao.execute(sa.select(USUARIOS.c.id, USUARIOS.c.cargo).where(USUARIOS.c.cargo.is_not(None))).all()
    for id_, texto in linhas:
        codigo = cargos.do_texto(texto)
        if codigo is None and (texto or "").strip():
            log.warning("Usuário %s: o cargo %r não está na lista e ficou vazio (escolha no cadastro)", id_, texto)
        if codigo != texto:
            conexao.execute(sa.update(USUARIOS).where(USUARIOS.c.id == id_).values(cargo=codigo))
    with op.batch_alter_table("usuarios") as t:
        t.alter_column("cargo", existing_type=sa.String(120), type_=sa.String(cargos.TAMANHO), existing_nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as t:
        t.alter_column("cargo", existing_type=sa.String(cargos.TAMANHO), type_=sa.String(120), existing_nullable=True)
    conexao = op.get_bind()
    linhas = conexao.execute(sa.select(USUARIOS.c.id, USUARIOS.c.cargo).where(USUARIOS.c.cargo.is_not(None))).all()
    for id_, codigo in linhas:
        conexao.execute(sa.update(USUARIOS).where(USUARIOS.c.id == id_).values(cargo=cargos.rotulo(codigo)))
