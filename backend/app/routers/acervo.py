"""Acervo do módulo Documentos: os arquivos da instituição e o controle de documentos da Qualidade.

Quem usa o módulo consulta, busca (também no texto dos arquivos) e baixa. Redator e administrador enviam arquivos;
quem enviou ou o administrador muda a ficha (título, código, versão, datas, pasta) e põe versões novas; só o
administrador apaga. A versão nova deixa a anterior obsoleta. Lista mestra: os vigentes com código (também em Excel).
O documento controlado emitido no app entra aqui sozinho (ver `services/acervo.publicar_documento`).
Fica em arquivo próprio e é incluído antes de `documentos.py`, para que `/acervo` não seja lido como `/{documento_id}`.
"""

from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import AgoraDep, DbDep, HojeDep, SettingsDep, UsuarioDep, exige_acesso_ao
from app.models import ArquivoAcervo, Documento, Modulo, PastaDocumento, SituacaoArquivo, Usuario
from app.schemas_acervo import (
    ArquivoAtualizar,
    ArquivoOut,
    ArquivoResumo,
    Construcao,
    CopiaResumo,
    LinhaListaMestra,
    LinhaMapa,
    PaginaAcervo,
    ResumoAcervo,
    Situacao,
    VersaoResumo,
)
from app.services import acervo as regras
from app.services import construcao
from app.services import documentos as documentos_regras
from app.services.armazenamento import caminho_absoluto
from app.services.auditoria import Acao, registrar

router = APIRouter(prefix="/api/documentos/acervo", tags=["Acervo"],
                   dependencies=[Depends(exige_acesso_ao(Modulo.DOCUMENTOS))])

ORDENS = {
    "titulo": (ArquivoAcervo.titulo, ArquivoAcervo.id),
    "codigo": (ArquivoAcervo.codigo.is_(None), ArquivoAcervo.codigo, ArquivoAcervo.titulo),
    "recentes": (ArquivoAcervo.atualizado_em.desc(), ArquivoAcervo.id.desc()),
    "revisao": (ArquivoAcervo.validade.is_(None), ArquivoAcervo.validade, ArquivoAcervo.titulo),
}
CAMPOS = {"titulo": "título", "codigo": "código", "tipo": "tipo", "setor": "setor", "versao": "versão",
          "emissao": "emissão", "validade": "próxima revisão", "pasta_id": "pasta", "observacao": "observação"}
DO_DOCUMENTO = {"titulo", "codigo", "versao", "emissao", "validade"}  # vêm do documento emitido no app


def _ref(item: ArquivoAcervo) -> str:
    return f"Acervo · {item.codigo + ' · ' if item.codigo else ''}{item.titulo[:80]}"


def _extensao(item: ArquivoAcervo) -> str:
    return Path(item.nome_original or "").suffix.lower() or (".pdf" if item.documento_id else "")


def _construidos(db: Session) -> dict[int, int]:
    """item do acervo -> o documento construído a partir dele (o mais novo)."""
    return dict(db.execute(select(Documento.acervo_origem_id, func.max(Documento.id))
                           .where(Documento.acervo_origem_id.is_not(None)).group_by(Documento.acervo_origem_id)).all())


def _mapa(db: Session) -> dict[int, construcao.LinhaMapa]:
    return {linha.item.id: linha for linha in construcao.mapear(db)}


def _resumo(item: ArquivoAcervo, hoje: date, settings: Settings, caminhos: dict[int, str],
            trecho: str | None = None, mapa: dict | None = None, construidos: dict | None = None) -> ArquivoResumo:
    linha = (mapa or {}).get(item.id)
    return ArquivoResumo(
        id=item.id, titulo=item.titulo, codigo=item.codigo, tipo=item.tipo, setor=item.setor, versao=item.versao,
        emissao=item.emissao, validade=item.validade, situacao=item.situacao,
        alerta_revisao=regras.alerta_revisao(item, hoje, settings.acervo_dias_revisao),
        dias_revisao=regras.dias_para_revisao(item, hoje), pasta_id=item.pasta_id,
        pasta_caminho=caminhos.get(item.pasta_id) if item.pasta_id else None, extensao=_extensao(item),
        mime_type=item.mime_type, tamanho_bytes=item.tamanho_bytes, pesquisavel=item.pesquisavel,
        conferido=item.conferido, documento_id=item.documento_id, atualizado_em=item.atualizado_em, trecho=trecho,
        ocr=item.ocr, construcao=linha.forma.acao if linha else None, construido_id=(construidos or {}).get(item.id),
    )


def _saida(db: Session, item: ArquivoAcervo, usuario: Usuario, hoje: date, settings: Settings) -> ArquivoOut:
    caminhos = regras.caminhos(db)
    linha = construcao.forma_do_item(db, item) if item.documento_id is None else None
    feito = item.construido
    dados = _resumo(item, hoje, settings, caminhos, mapa={item.id: linha} if linha else None,
                    construidos={item.id: feito.id} if feito is not None else None).model_dump()
    return ArquivoOut(
        **dados, nome_original=item.nome_original, origem=item.origem, observacao=item.observacao,
        enviado_por_nome=item.enviado_por.nome if item.enviado_por else None, criado_em=item.criado_em,
        obsoleto_em=item.obsoleto_em, substitui_id=item.substitui_id,
        documento_titulo=item.documento.titulo if item.documento else None,
        versoes=[VersaoResumo.model_validate(v) for v in regras.versoes(db, item)],
        copias=[CopiaResumo(id=c.id, pasta_caminho=caminhos.get(c.pasta_id) if c.pasta_id else None)
                for c in regras.copias(db, item)],
        pode_editar=regras.pode_editar(item, usuario), pode_excluir=regras.eh_admin(usuario) and not item.documento_id,
        construcao_motivo=linha.forma.motivo if linha else None, construcao_modelo=linha.forma.modelo if linha else None,
        mesmo_que_id=linha.mesmo_que if linha else None,
        construido_titulo=f"{feito.titulo} · {feito.assunto}"[:300] if feito is not None else None,
    )


def _pasta(db: Session, pasta_id: int | None) -> int | None:
    if pasta_id is None:
        return None
    pasta = db.get(PastaDocumento, pasta_id)
    if pasta is None or not pasta.ativo:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Pasta não encontrada ou desativada")
    return pasta.id


def _texto(valor: str | None) -> str | None:
    return valor.strip() or None if isinstance(valor, str) else valor


def _exigir_edicao(item: ArquivoAcervo, usuario: Usuario) -> None:
    if not regras.pode_editar(item, usuario):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só quem enviou o arquivo ou o administrador do módulo muda")


# ---------- consulta ----------


@dataclass
class _Consulta:
    pasta_id: int | None = None
    subpastas: bool = True
    busca: str | None = None
    tipo: str | None = None
    setor: str | None = None
    situacao: str = "VIGENTE"
    revisao: str | None = None
    conferir: bool = False
    construcao: str | None = None


def _consulta(
    pasta_id: Annotated[int | None, Query(description="0: sem pasta")] = None,
    subpastas: Annotated[bool, Query(description="Inclui o que está dentro das subpastas")] = True,
    busca: Annotated[str | None, Query(max_length=120, description="Título, código, setor e o texto do arquivo")] = None,
    tipo: Annotated[str | None, Query(max_length=60)] = None,
    setor: Annotated[str | None, Query(max_length=80)] = None,
    situacao: Annotated[str, Query(pattern="^(VIGENTE|OBSOLETO|TODOS)$")] = "VIGENTE",
    revisao: Annotated[str | None, Query(pattern="^(vencidas|chegando|alerta|sem_validade)$")] = None,
    conferir: Annotated[bool, Query(description="Só os importados ainda não conferidos")] = False,
    construcao: Annotated[str | None, Query(pattern="^(construidos|a_construir|ficam)$",
                                            description="Já construídos no app, a construir ou que ficam como arquivo")]
    = None,
) -> _Consulta:
    return _Consulta(pasta_id, subpastas, (busca or "").strip() or None, tipo, setor, situacao, revisao, conferir,
                     construcao)


ConsultaDep = Annotated[_Consulta, Depends(_consulta)]


def _filtros(db: Session, c: _Consulta, hoje: date, settings: Settings) -> list:
    filtros = []
    if c.pasta_id == 0:
        filtros.append(ArquivoAcervo.pasta_id.is_(None))
    elif c.pasta_id is not None:
        pastas = regras.descendentes(db, c.pasta_id) if c.subpastas else {c.pasta_id}
        filtros.append(ArquivoAcervo.pasta_id.in_(pastas))
    if c.situacao != "TODOS":
        filtros.append(ArquivoAcervo.situacao == SituacaoArquivo(c.situacao))
    if c.tipo:
        filtros.append(ArquivoAcervo.tipo == c.tipo)
    if c.setor:
        filtros.append(ArquivoAcervo.setor == c.setor)
    if c.revisao:
        filtros.append(regras.filtro_revisao(c.revisao, hoje, settings.acervo_dias_revisao))
    if c.conferir:
        filtros.append(ArquivoAcervo.conferido.is_(False))
    if c.busca:
        filtros += regras.busca_texto(c.busca)
    if c.construcao:
        filtros.append(ArquivoAcervo.id.in_(_ids_da_construcao(db, c.construcao)))
    return filtros


def _ids_da_construcao(db: Session, qual: str) -> set[int]:
    feitos = _construidos(db)
    if qual == "construidos":
        return set(feitos)
    mapa = _mapa(db)
    if qual == "a_construir":
        return {i for i, linha in mapa.items() if linha.forma.constroi and i not in feitos}
    return {i for i, linha in mapa.items() if not linha.forma.constroi and i not in feitos}


@router.get("", response_model=PaginaAcervo, summary="Arquivos do acervo (por pasta, busca, tipo, setor, revisão…)")
def listar(db: DbDep, settings: SettingsDep, hoje: HojeDep, c: ConsultaDep,
           ordem: Annotated[str, Query(pattern="^(titulo|codigo|recentes|revisao)$")] = "titulo",
           pagina: Annotated[int, Query(ge=1)] = 1, por_pagina: Annotated[int, Query(ge=1, le=200)] = 50):
    filtros = _filtros(db, c, hoje, settings)
    total = db.scalar(select(func.count()).select_from(ArquivoAcervo).where(*filtros))
    colunas = [ArquivoAcervo]
    if c.busca:  # o pedaço do texto em volta da palavra mais longa buscada, recortado no banco
        palavra = max(c.busca.split(), key=len).lower()
        posicao = func.instr(func.lower(ArquivoAcervo.texto), palavra)
        inicio = case((posicao > 90, posicao - 90), else_=1)
        colunas.append(case((posicao > 0, func.substr(ArquivoAcervo.texto, inicio, 240)), else_=None))
    linhas = db.execute(select(*colunas).where(*filtros).order_by(*ORDENS[ordem])
                        .offset((pagina - 1) * por_pagina).limit(por_pagina)).unique().all()
    caminhos = regras.caminhos(db)
    mapa, feitos = _mapa(db), _construidos(db)
    itens = []
    for linha in linhas:
        trecho = f"…{' '.join(linha[1].split())}…" if c.busca and linha[1] else None
        itens.append(_resumo(linha[0], hoje, settings, caminhos, trecho, mapa, feitos))
    return PaginaAcervo(itens=itens, total=total, pagina=pagina, por_pagina=por_pagina)


@router.get("/resumo", response_model=ResumoAcervo, summary="Totais do acervo e as opções dos filtros")
def resumo(db: DbDep, settings: SettingsDep, hoje: HojeDep):
    vigente = ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE

    def contar(*filtros) -> int:
        return db.scalar(select(func.count()).select_from(ArquivoAcervo).where(*filtros)) or 0

    def distintos(coluna) -> list[str]:
        return [v for v in db.scalars(select(coluna).where(coluna.is_not(None)).distinct().order_by(coluna)) if v]

    mapa, feitos = _mapa(db), _construidos(db)
    constroem = {i for i, linha in mapa.items() if linha.forma.constroi}
    return ResumoAcervo(
        total=contar(), vigentes=contar(vigente), obsoletos=contar(~vigente),
        revisao_vencida=contar(regras.filtro_revisao("vencidas", hoje, settings.acervo_dias_revisao)),
        revisao_chegando=contar(regras.filtro_revisao("chegando", hoje, settings.acervo_dias_revisao)),
        a_conferir=contar(ArquivoAcervo.conferido.is_(False)), sem_texto=contar(ArquivoAcervo.pesquisavel.is_(False)),
        tipos=distintos(ArquivoAcervo.tipo), setores=distintos(ArquivoAcervo.setor),
        dias_revisao=settings.acervo_dias_revisao, lidos_por_ocr=contar(ArquivoAcervo.ocr.is_(True)),
        construidos=len(set(feitos) & set(mapa)), a_construir=len(constroem - set(feitos)),
        ficam_arquivo=len(set(mapa) - constroem - set(feitos)),
    )


def _linhas_mapa(db: Session) -> list[LinhaMapa]:
    caminhos, feitos = regras.caminhos(db), _construidos(db)
    saida = []
    for linha in construcao.mapear(db):
        item = linha.item
        if item.documento_id is not None:
            continue  # o documento emitido no app não é arquivo a construir
        saida.append(LinhaMapa(
            id=item.id, titulo=item.titulo, nome_original=item.nome_original,
            pasta_caminho=caminhos.get(item.pasta_id) if item.pasta_id else None, extensao=_extensao(item),
            texto="OCR" if item.ocr else "sim" if item.pesquisavel else "não", acao=linha.forma.acao,
            motivo=linha.forma.motivo, modelo=linha.forma.modelo, mesmo_que_id=linha.mesmo_que,
            construido_id=feitos.get(item.id),
        ))
    return sorted(saida, key=lambda x: ((x.pasta_caminho or "").casefold(), x.titulo.casefold()))


@router.get("/mapa", response_model=list[LinhaMapa],
            summary="O mapa do acervo: o que cada arquivo vigente vira no app (documento, formulário ou arquivo)")
def mapa(db: DbDep):
    return _linhas_mapa(db)


@router.get("/mapa.xlsx", summary="O mapa do acervo em Excel")
def mapa_excel(db: DbDep, hoje: HojeDep):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    acoes = {"DOCUMENTO": "Documento (capa, sumário e histórico)", "FORMULARIO": "Formulário",
             "ARQUIVO": "Fica como arquivo"}
    livro = Workbook()
    folha = livro.active
    folha.title = "Mapa do acervo"
    folha.append(["Pasta", "Arquivo", "Tipo", "Texto", "O que vira", "Modelo", "Por quê", "Documento no app"])
    for celula in folha[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="0F5F57")
    for linha in _linhas_mapa(db):
        folha.append([linha.pasta_caminho, linha.nome_original or linha.titulo, linha.extensao.lstrip(".").upper(),
                      linha.texto, acoes.get(linha.acao, linha.acao) if not linha.construido_id else "Construído",
                      linha.modelo, linha.motivo, f"nº {linha.construido_id}" if linha.construido_id else ""])
    for coluna, largura in zip("ABCDEFGH", (55, 60, 7, 7, 30, 26, 80, 16)):
        folha.column_dimensions[coluna].width = largura
    for linha in folha.iter_rows(min_row=2):
        for celula in linha:
            celula.alignment = Alignment(vertical="top", wrap_text=celula.column_letter in "ABG")
    folha.freeze_panes = "A2"
    folha.auto_filter.ref = folha.dimensions
    saida = BytesIO()
    livro.save(saida)
    return Response(saida.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="mapa-do-acervo-{hoje.isoformat()}.xlsx"'})


def _lista_mestra(db: Session, hoje: date, settings: Settings) -> list[LinhaListaMestra]:
    """Uma linha por código vigente; mais de um vigente com o mesmo código e versões diferentes é conflito."""
    vigentes = db.scalars(select(ArquivoAcervo).where(ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE,
                                                      ArquivoAcervo.codigo.is_not(None))
                          .order_by(ArquivoAcervo.codigo, ArquivoAcervo.emissao.desc(), ArquivoAcervo.id.desc())).all()
    grupos: dict[str, list[ArquivoAcervo]] = {}
    for item in vigentes:
        grupos.setdefault(item.codigo.upper(), []).append(item)
    caminhos = regras.caminhos(db)
    linhas = []
    for codigo, itens in grupos.items():
        atual = itens[0]
        # o mesmo documento em formatos diferentes (o .docx editável e o .pdf assinado) não é conflito: só versões
        diferentes = {(i.versao or "").lstrip("0") for i in itens}
        linhas.append(LinhaListaMestra(
            id=atual.id, codigo=codigo, titulo=atual.titulo, tipo=atual.tipo, setor=atual.setor, versao=atual.versao,
            emissao=atual.emissao, validade=atual.validade,
            alerta_revisao=regras.alerta_revisao(atual, hoje, settings.acervo_dias_revisao),
            dias_revisao=regras.dias_para_revisao(atual, hoje),
            pasta_caminho=caminhos.get(atual.pasta_id) if atual.pasta_id else None, documento_id=atual.documento_id,
            arquivos=len(itens), conflito=len(diferentes) > 1,
        ))
    return linhas


@router.get("/lista-mestra", response_model=list[LinhaListaMestra],
            summary="Lista mestra: os documentos vigentes com código (versão, emissão e próxima revisão)")
def lista_mestra(db: DbDep, settings: SettingsDep, hoje: HojeDep):
    return _lista_mestra(db, hoje, settings)


@router.get("/lista-mestra.xlsx", summary="A lista mestra em Excel (para a auditoria)")
def lista_mestra_excel(db: DbDep, settings: SettingsDep, hoje: HojeDep):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    situacao = {"ATRASADO": "Revisão vencida", "ATENCAO": "Revisão chegando", "EM_DIA": "Em dia"}
    livro = Workbook()
    folha = livro.active
    folha.title = "Lista mestra"
    folha.append(["Código", "Título", "Tipo", "Setor", "Versão", "Emissão", "Próxima revisão", "Situação", "Pasta"])
    for celula in folha[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="0F5F57")
        celula.alignment = Alignment(vertical="center")
    for linha in _lista_mestra(db, hoje, settings):
        texto = situacao.get(linha.alerta_revisao.value, "") if linha.alerta_revisao else "Sem data de revisão"
        folha.append([linha.codigo, linha.titulo, linha.tipo, linha.setor, linha.versao, linha.emissao, linha.validade,
                      texto + (" · conflito de versões" if linha.conflito else ""), linha.pasta_caminho])
    for coluna, largura in zip("ABCDEFGHI", (20, 60, 22, 26, 8, 12, 15, 22, 50)):
        folha.column_dimensions[coluna].width = largura
    for linha in folha.iter_rows(min_row=2, min_col=6, max_col=7):
        for celula in linha:
            celula.number_format = "DD/MM/YYYY"
    folha.freeze_panes = "A2"
    folha.auto_filter.ref = folha.dimensions
    saida = BytesIO()
    livro.save(saida)
    return Response(saida.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="lista-mestra-{hoje.isoformat()}.xlsx"'})


# ---------- envio, ficha, versões ----------

Texto10 = Annotated[str | None, Form(max_length=10)]
Texto60 = Annotated[str | None, Form(max_length=60)]
Texto80 = Annotated[str | None, Form(max_length=80)]
Texto255 = Annotated[str | None, Form(max_length=255)]
Texto500 = Annotated[str | None, Form(max_length=500)]
DataForm = Annotated[date | None, Form()]


@router.post("", response_model=ArquivoOut, status_code=status.HTTP_201_CREATED,
             summary="Envia um arquivo para o acervo (título, código, versão e datas saem do arquivo, se não vierem)")
def enviar(db: DbDep, usuario: UsuarioDep, settings: SettingsDep, hoje: HojeDep, arquivo: Annotated[UploadFile, File()],
           pasta_id: Annotated[int | None, Form()] = None, titulo: Texto255 = None, codigo: Texto60 = None,
           tipo: Texto60 = None, setor: Texto80 = None, versao: Texto10 = None, emissao: DataForm = None,
           validade: DataForm = None, observacao: Texto500 = None):
    nome = Path(arquivo.filename or "").name
    regras.extensao_aceita(nome, settings)
    pasta = _pasta(db, pasta_id)
    if emissao and validade and validade < emissao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A próxima revisão não pode ser antes da emissão")
    guardado = regras.guardar(arquivo.file, nome, settings, settings.acervo_max_mb)
    item = ArquivoAcervo(situacao=SituacaoArquivo.VIGENTE, pasta_id=pasta, conferido=True, enviado_por_id=usuario.id,
                         titulo=nome)
    lido = regras.ler_dados(nome, regras.aplicar_arquivo(item, guardado, settings))
    item.titulo = _texto(titulo) or lido.titulo
    item.codigo = regras.normalizar_codigo(codigo) or lido.codigo
    item.versao = regras.normalizar_versao(versao) or lido.versao
    item.emissao, item.validade = emissao or lido.emissao, validade or lido.validade
    if item.emissao and item.validade and item.validade < item.emissao:
        item.validade = None
    item.tipo, item.setor, item.observacao = _texto(tipo), _texto(setor), _texto(observacao)
    db.add(item)
    db.flush()
    registrar(db, usuario, Acao.ACERVO_ENVIADO, f"Enviou ao acervo {item.nome_original}", ref=_ref(item))
    db.commit()
    return _saida(db, item, usuario, hoje, settings)


@router.get("/{item_id}", response_model=ArquivoOut)
def detalhar(item_id: int, db: DbDep, usuario: UsuarioDep, settings: SettingsDep, hoje: HojeDep):
    return _saida(db, regras.buscar(db, item_id), usuario, hoje, settings)


@router.patch("/{item_id}", response_model=ArquivoOut, summary="Muda a ficha (e marca os dados como conferidos)")
def atualizar(item_id: int, dados: ArquivoAtualizar, db: DbDep, usuario: UsuarioDep, settings: SettingsDep,
              hoje: HojeDep):
    item = regras.buscar(db, item_id)
    _exigir_edicao(item, usuario)
    valores = dados.model_dump(exclude_unset=True)
    conferido = valores.pop("conferido", None)
    for campo in ("titulo", "tipo", "setor", "observacao"):
        if campo in valores:
            valores[campo] = _texto(valores[campo])
    if "titulo" in valores and not valores["titulo"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "O título não pode ficar vazio")
    if "codigo" in valores:
        valores["codigo"] = regras.normalizar_codigo(valores["codigo"])
    if "versao" in valores:
        valores["versao"] = regras.normalizar_versao(valores["versao"])
    if item.documento_id and DO_DOCUMENTO & {c for c, v in valores.items() if v != getattr(item, c)}:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Título, código, versão e datas vêm do documento emitido no app: faça uma versão nova dele")
    if "pasta_id" in valores and valores["pasta_id"] != item.pasta_id:
        valores["pasta_id"] = _pasta(db, valores["pasta_id"])
    emissao, validade = valores.get("emissao", item.emissao), valores.get("validade", item.validade)
    if emissao and validade and validade < emissao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A próxima revisão não pode ser antes da emissão")
    mudou = [c for c, v in valores.items() if getattr(item, c) != v]
    for campo in mudou:
        setattr(item, campo, valores[campo])
    agora_conferido = True if conferido is None else conferido
    if mudou or item.conferido != agora_conferido:
        descricao = ", ".join(CAMPOS[c] for c in mudou) or "dados conferidos"
        item.conferido = agora_conferido
        registrar(db, usuario, Acao.ACERVO_ALTERADO, f"Alterou a ficha de {item.titulo[:120]} ({descricao})",
                  ref=_ref(item))
        db.commit()
    return _saida(db, item, usuario, hoje, settings)


@router.post("/{item_id}/versao", response_model=ArquivoOut, status_code=status.HTTP_201_CREATED,
             summary="Põe uma versão nova (a atual fica obsoleta e vira a versão anterior)")
def nova_versao(item_id: int, db: DbDep, usuario: UsuarioDep, settings: SettingsDep, hoje: HojeDep, agora: AgoraDep,
                arquivo: Annotated[UploadFile, File()], versao: Texto10 = None, emissao: DataForm = None,
                validade: DataForm = None, observacao: Texto500 = None):
    anterior = regras.buscar(db, item_id)
    _exigir_edicao(anterior, usuario)
    if anterior.situacao != SituacaoArquivo.VIGENTE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta versão já é obsoleta: abra a vigente para pôr uma nova")
    nome = Path(arquivo.filename or "").name
    regras.extensao_aceita(nome, settings)
    emissao = emissao or hoje
    if validade is None and anterior.validade and anterior.emissao:  # o mesmo intervalo de revisão da anterior
        validade = emissao + (anterior.validade - anterior.emissao)
    if validade and validade < emissao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A próxima revisão não pode ser antes da emissão")
    guardado = regras.guardar(arquivo.file, nome, settings, settings.acervo_max_mb)
    if guardado.hash_sha256 == anterior.hash_sha256:
        raise HTTPException(status.HTTP_409_CONFLICT, "É o mesmo arquivo da versão atual")
    item = ArquivoAcervo(
        titulo=anterior.titulo, codigo=anterior.codigo, tipo=anterior.tipo, setor=anterior.setor,
        versao=regras.normalizar_versao(versao) or regras.proxima_versao(anterior.versao), emissao=emissao,
        validade=validade, situacao=SituacaoArquivo.VIGENTE, substitui_id=anterior.id, pasta_id=anterior.pasta_id,
        conferido=True, observacao=_texto(observacao), enviado_por_id=usuario.id,
    )
    regras.aplicar_arquivo(item, guardado, settings)
    regras.tornar_obsoleto(anterior, agora)
    db.add(item)
    db.flush()
    registrar(db, usuario, Acao.ACERVO_NOVA_VERSAO, f"Pôs a versão {item.versao or 'nova'} de {item.titulo[:120]} "
                                                   f"(a {anterior.versao or 'anterior'} ficou obsoleta)", ref=_ref(item))
    db.commit()
    return _saida(db, item, usuario, hoje, settings)


@router.post("/{item_id}/construir", response_model=Construcao, status_code=status.HTTP_201_CREATED,
             summary="Constrói o documento no app a partir do arquivo (rascunho da versão seguinte, na mesma pasta)")
def construir(item_id: int, db: DbDep, usuario: UsuarioDep, settings: SettingsDep, hoje: HojeDep):
    item = regras.buscar(db, item_id)
    feito = construcao.construir(db, item, usuario, settings, hoje)
    registrar(db, usuario, Acao.ACERVO_CONSTRUIDO,
              f"Construiu no app o documento de {item.nome_original or item.titulo} (rascunho nº {feito.documento.id})",
              ref=_ref(item), detalhes={"documento_id": feito.documento.id, "ocr": feito.lido.ocr})
    db.commit()
    return Construcao(documento_id=feito.documento.id, secoes=feito.lido.secoes, tabelas=feito.lido.tabelas,
                      imagens=feito.imagens, ocr=feito.lido.ocr, paginas_ocr=feito.lido.paginas_ocr)


@router.post("/{item_id}/obsoleto", response_model=ArquivoOut, summary="Tira de uso (sai da lista mestra)")
def tornar_obsoleto(item_id: int, dados: Situacao, db: DbDep, usuario: UsuarioDep, settings: SettingsDep,
                    hoje: HojeDep, agora: AgoraDep):
    item = regras.buscar(db, item_id)
    _exigir_edicao(item, usuario)
    if item.situacao != SituacaoArquivo.OBSOLETO:
        motivo = _texto(dados.motivo)
        regras.tornar_obsoleto(item, agora, motivo)
        registrar(db, usuario, Acao.ACERVO_SITUACAO,
                  f"Tornou obsoleto {item.titulo[:120]}" + (f" ({motivo[:200]})" if motivo else ""), ref=_ref(item))
        db.commit()
    return _saida(db, item, usuario, hoje, settings)


@router.post("/{item_id}/vigente", response_model=ArquivoOut, summary="Volta a valer (se não há outra versão vigente)")
def tornar_vigente(item_id: int, db: DbDep, usuario: UsuarioDep, settings: SettingsDep, hoje: HojeDep):
    item = regras.buscar(db, item_id)
    _exigir_edicao(item, usuario)
    if item.situacao == SituacaoArquivo.VIGENTE:
        return _saida(db, item, usuario, hoje, settings)
    if item.documento_id and item.documento and item.documento.cancelado_em:
        raise HTTPException(status.HTTP_409_CONFLICT, "O documento foi cancelado e não volta a valer")
    if item.codigo and (outros := regras.vigentes_com_codigo(db, item.codigo, exceto=item.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"O código {item.codigo} já tem uma versão vigente "
                                                      f"({outros[0].versao or 'sem número'}): torne-a obsoleta antes")
    item.situacao, item.obsoleto_em = SituacaoArquivo.VIGENTE, None
    registrar(db, usuario, Acao.ACERVO_SITUACAO, f"Tornou vigente de novo {item.titulo[:120]}", ref=_ref(item))
    db.commit()
    return _saida(db, item, usuario, hoje, settings)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Apaga do acervo (só o administrador; para tirar de uso, torne obsoleto)")
def excluir(item_id: int, db: DbDep, usuario: UsuarioDep, settings: SettingsDep):
    item = regras.buscar(db, item_id)
    if not regras.eh_admin(usuario):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o administrador do módulo apaga do acervo")
    if item.documento_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "É um documento emitido no app: cancele o documento")
    caminho = item.caminho
    registrar(db, usuario, Acao.ACERVO_EXCLUIDO, f"Apagou do acervo {item.nome_original or item.titulo}",
              ref=_ref(item))
    db.delete(item)
    db.commit()
    regras.remover_se_ninguem_usa(db, caminho, settings)


@router.get("/{item_id}/arquivo", summary="O arquivo (o PDF, no documento emitido no app)")
def arquivo(item_id: int, request: Request, db: DbDep, settings: SettingsDep, hoje: HojeDep,
            bruto: Annotated[bool, Query(description="application/octet-stream (usado pelo front-end)")] = False,
            baixar: Annotated[bool, Query(description="Para salvar (attachment) em vez de abrir")] = False):
    item = regras.buscar(db, item_id)
    nome = item.nome_original or f"{item.titulo}.pdf"
    simples = "".join(c if c.isascii() and (c.isalnum() or c in " ._-()") else "_" for c in nome)
    cabecalhos = {"Content-Disposition": f'{"attachment" if baixar else "inline"}; filename="{simples}"; '
                                         f"filename*=UTF-8''{quote(nome)}",
                  "X-Content-Type-Options": "nosniff"}
    if item.documento_id:
        doc = item.documento
        url = documentos_regras.url_publica(settings, str(request.base_url), doc.codigo) if doc.codigo else None
        return Response(documentos_regras.pdf_atual(doc, settings, hoje, url),
                        media_type="application/octet-stream" if bruto else "application/pdf", headers=cabecalhos)
    caminho = caminho_absoluto(item.caminho, settings) if item.caminho else None
    if caminho is None or not caminho.is_file():
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "O arquivo sumiu do disco: avise o administrador para recuperar do backup")
    return FileResponse(caminho, media_type="application/octet-stream" if bruto else item.mime_type,
                        headers=cabecalhos)
