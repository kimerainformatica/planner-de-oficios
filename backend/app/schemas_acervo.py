"""Esquemas do acervo: arquivos da instituição e controle de documentos (código, versão, emissão e próxima revisão)."""

from datetime import date, datetime

from pydantic import Field, model_validator

from app.models import AlertaPrazo, SituacaoArquivo
from app.schemas import Esquema


class ArquivoResumo(Esquema):
    id: int
    titulo: str
    codigo: str | None
    tipo: str | None
    setor: str | None
    versao: str | None
    emissao: date | None
    validade: date | None  # próxima revisão
    situacao: SituacaoArquivo
    alerta_revisao: AlertaPrazo | None = None  # ATENCAO: revisão chegando; ATRASADO: vencida (só os vigentes)
    dias_revisao: int | None = None
    pasta_id: int | None
    pasta_caminho: str | None = None  # "Qualidade / 10-POP / CME"
    extensao: str  # ".pdf", ".docx"…; ".pdf" também no documento emitido no app
    mime_type: str | None
    tamanho_bytes: int | None
    pesquisavel: bool  # tem texto: a busca acha pelo conteúdo
    conferido: bool  # importado: os dados ainda não foram conferidos por alguém
    documento_id: int | None  # documento controlado emitido no app
    atualizado_em: datetime
    trecho: str | None = None  # com busca: o pedaço do texto em que a palavra aparece
    ocr: bool = False  # o texto foi lido da imagem (digitalizado): a busca acha, mas pode haver letras trocadas
    # construção no app: DOCUMENTO ou FORMULARIO (dá para construir), ARQUIVO (fica como está); o rascunho construído
    construcao: str | None = None
    construido_id: int | None = None


class PaginaAcervo(Esquema):
    itens: list[ArquivoResumo]
    total: int
    pagina: int
    por_pagina: int


class VersaoResumo(Esquema):
    id: int
    versao: str | None
    emissao: date | None
    validade: date | None
    situacao: SituacaoArquivo
    criado_em: datetime


class CopiaResumo(Esquema):
    id: int
    pasta_caminho: str | None


class ArquivoOut(ArquivoResumo):
    nome_original: str | None
    origem: str | None  # de onde foi importado
    observacao: str | None
    enviado_por_nome: str | None = None
    criado_em: datetime
    obsoleto_em: datetime | None
    substitui_id: int | None
    documento_titulo: str | None = None
    versoes: list[VersaoResumo] = []  # da mais nova para a mais antiga (inclui esta)
    copias: list[CopiaResumo] = []  # o mesmo arquivo em outras pastas
    pode_editar: bool = False
    pode_excluir: bool = False
    construcao_motivo: str | None = None  # por que constrói (e com qual modelo) ou por que fica como arquivo
    construcao_modelo: str | None = None
    mesmo_que_id: int | None = None  # o arquivo do mesmo documento que é construído no lugar deste
    construido_titulo: str | None = None


class ArquivoAtualizar(Esquema):
    """Campos omitidos não mudam; null (ou texto vazio) apaga. Salvar marca os dados como conferidos."""

    titulo: str | None = Field(default=None, min_length=2, max_length=255)
    codigo: str | None = Field(default=None, max_length=60)
    tipo: str | None = Field(default=None, max_length=60)
    setor: str | None = Field(default=None, max_length=80)
    versao: str | None = Field(default=None, max_length=10)
    emissao: date | None = None
    validade: date | None = None
    pasta_id: int | None = None
    observacao: str | None = Field(default=None, max_length=500)
    conferido: bool | None = None

    @model_validator(mode="after")
    def _datas(self):
        if self.emissao and self.validade and self.validade < self.emissao:
            raise ValueError("A próxima revisão não pode ser antes da emissão")
        return self


class Situacao(Esquema):
    motivo: str | None = Field(default=None, max_length=500)


class ResumoAcervo(Esquema):
    total: int
    vigentes: int
    obsoletos: int
    revisao_vencida: int
    revisao_chegando: int
    a_conferir: int
    sem_texto: int  # PDF digitalizado e outros sem texto: a busca não olha o conteúdo
    tipos: list[str]
    setores: list[str]
    dias_revisao: int  # "chegando": até N dias (ACERVO_DIAS_REVISAO)
    lidos_por_ocr: int = 0
    construidos: int = 0  # vigentes que já têm o documento construído no app
    a_construir: int = 0  # vigentes que dá para construir e ainda não foram
    ficam_arquivo: int = 0  # desenhos, apresentações, registros, cópias e outros formatos do mesmo documento


class LinhaMapa(Esquema):
    """O que um arquivo vira no app (o mapa do acervo)."""

    id: int
    titulo: str
    nome_original: str | None
    pasta_caminho: str | None
    extensao: str
    texto: str  # "sim", "OCR" ou "não"
    acao: str  # DOCUMENTO, FORMULARIO ou ARQUIVO
    motivo: str
    modelo: str | None = None
    mesmo_que_id: int | None = None
    construido_id: int | None = None


class Construcao(Esquema):
    documento_id: int
    secoes: int
    tabelas: int
    imagens: int
    ocr: bool  # o texto veio do OCR: conferir com mais cuidado
    paginas_ocr: int = 0


class LinhaListaMestra(Esquema):
    id: int  # o item vigente (o mais recente, se houver mais de um com o código)
    codigo: str
    titulo: str
    tipo: str | None
    setor: str | None
    versao: str | None
    emissao: date | None
    validade: date | None
    alerta_revisao: AlertaPrazo | None = None
    dias_revisao: int | None = None
    pasta_caminho: str | None = None
    documento_id: int | None = None
    arquivos: int = 1  # itens vigentes com este código (cópias em outras pastas contam)
    conflito: bool = False  # vigentes com o mesmo código e versões diferentes (Word e PDF da mesma versão não é)
