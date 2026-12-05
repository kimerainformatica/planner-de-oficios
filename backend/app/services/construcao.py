"""Construção: o arquivo do acervo vira um documento do app (rascunho controlado, na mesma pasta), pronto para ser
conferido e emitido como a versão seguinte.

Como cada tipo de arquivo é lido:
- Word (.docx): os parágrafos, com as seções (pela numeração automática e pelos estilos de título), as listas, o
  negrito, as tabelas (com as células mescladas) e as figuras. A tabela de controle do começo (código, versão,
  validade, elaboração, revisão, aprovação) e a do histórico de revisões viram o controle do documento: a capa, o
  cabeçalho e o histórico quem desenha é o app;
- Excel (.xlsx): cada planilha vira uma tabela, com as células mescladas juntas; as colunas de apoio das listas de
  seleção (longe da tabela) ficam de fora;
- PDF com texto: as linhas de cada página, com a posição. O cabeçalho e o rodapé repetidos saem, a capa e o sumário
  também; as figuras entram no lugar delas;
- PDF digitalizado: o mesmo, com o texto lido por OCR (`ocr.py`); a página que é quase só figura entra como imagem.

O que não se constrói fica como arquivo (com o código, a versão e a revisão controlados no acervo): desenhos
(fluxograma, mapa de risco, organograma, QR code, foto, etiqueta), apresentações, os registros do que já aconteceu
(atas de cada reunião, portarias publicadas, certificados, listas de presença, relatórios do mês) e os modelos que o
app já tem. O mesmo documento em Word e em PDF é construído uma vez só (do Word).

O documento construído é o rascunho da versão seguinte, com o histórico do arquivo. Emitido, entra no acervo como a
versão vigente e o arquivo fica obsoleto. Tudo é leitura automática: o rascunho deve ser conferido com o original.
"""

import hashlib
import logging
import posixpath
import re
import unicodedata
import warnings
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    ArquivoAcervo, Documento, EstruturaDocumento, FormaAssinatura, ModeloDocumento, SituacaoArquivo, StatusDocumento,
    Usuario,
)
from app.services import acervo, ocr
from app.services import documentos as regras
from app.services import modelos_documento as modelos
from app.services.armazenamento import caminho_absoluto

log = logging.getLogger(__name__)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
EMU_POR_CM = 360000
PT_POR_CM = 72 / 2.54
LIMITE_PAGINAS = 80  # páginas lidas de um PDF
LIMITE_CORPO = 400_000

DOCUMENTO, FORMULARIO, ARQUIVO = "DOCUMENTO", "FORMULARIO", "ARQUIVO"


# ---------- texto ----------


def _plano(texto: str) -> str:
    """Sem acento e em maiúsculas, do mesmo tamanho (as posições continuam valendo no texto original)."""
    return "".join(unicodedata.normalize("NFKD", c)[0] if c.strip() else c for c in texto).upper()


def _chave(texto: str) -> str:
    return re.sub(r"\s+", " ", _plano(texto.replace("_", " "))).strip()


def _espacos(texto: str) -> str:
    return re.sub(r"[ \t ]+", " ", texto).strip()


def _maiusculo(texto: str) -> bool:
    letras = [c for c in texto if c.isalpha()]
    return len(letras) >= 3 and sum(c.isupper() for c in letras) / len(letras) >= 0.8


def _celula(texto: str) -> str:
    """Texto de uma célula de tabela no formato do app (a barra separa as células; a quebra de linha vira <br>)."""
    texto = re.sub(r"\s*\n\s*", "<br>", texto.strip()).replace("|", "/")
    return texto if texto not in ("<", "^") else f"{texto} "


def _linha_tabela(celulas: list[str]) -> str:
    return "| " + " | ".join(c if c.strip() else " " for c in celulas) + " |"


def _nova_tabela(linhas: list[str]) -> None:
    """Uma linha em branco antes da tabela que vem logo depois de outra: senão as duas viram uma só no texto."""
    if linhas and linhas[-1].startswith("|"):
        linhas.append("")


# ---------- o que foi lido ----------


@dataclass
class Pessoa:
    nome: str = ""
    cargo: str = ""


@dataclass
class Lido:
    linhas: list[str] = field(default_factory=list)  # o texto no formato do app ("[figura N]": a figura N)
    figuras: list[bytes] = field(default_factory=list)
    codigo: str | None = None
    versao: str | None = None
    emissao: date | None = None
    validade: date | None = None
    distribuido: str = ""
    pessoas: dict[str, list[Pessoa]] = field(default_factory=dict)  # elaboracao, revisao, aprovacao
    historico: list[dict] = field(default_factory=list)
    paisagem: bool = False
    ocr: bool = False
    paginas: int = 0
    paginas_ocr: int = 0

    def figura(self, dados: bytes) -> None:
        self.linhas.append(f"[figura {len(self.figuras)}]")
        self.figuras.append(dados)

    @property
    def secoes(self) -> int:
        return sum(1 for linha in self.linhas if linha.startswith("# "))

    @property
    def tabelas(self) -> int:
        return sum(1 for i, linha in enumerate(self.linhas)
                   if linha.startswith("|") and (i == 0 or not self.linhas[i - 1].startswith("|")))


# ---------- rótulos de controle (capa e cabeçalho dos modelos da Qualidade) ----------

ROTULOS = [  # (campo, se é forte, regex no começo do texto sem acento e em maiúsculas)
    ("validade", True, r"(?:PROXIMA\s+REVISAO|DATA\s+DE\s+VALIDADE|VALIDADE|VALIDO\s+ATE)"),
    ("codigo", True, r"(?:DOC(?:UMENTO)?\.?\s*N\s*[O0º°.]*|CODIGO(?:\s+DO\s+DOCUMENTO)?)"),
    ("versao", True, r"(?:VERSAO|EDICAO|REVISAO\s+N[O0º°.]+)"),
    ("elaboracao", True, r"(?:ELABORACAO|ELABORADO\s+POR|ELABORADORES|ELABORADOR)"),
    ("revisao", True, r"(?:REVISAO|REVISADO\s+POR|REVISORES|REVISOR)"),
    ("aprovacao", True, r"(?:APROVACAO|APROVADO\s+POR)"),
    ("distribuido", True, r"(?:DISTRIBUIDO\s+PARA|DISTRIBUICAO)"),
    ("emissao", False, r"(?:DATA\s+DE\s+EMISSAO|EMISSAO|DATA\s+DE\s+ELABORACAO|DATA)"),
    ("cargo", False, r"(?:CARGO|FUNCAO)"),
    ("ignorar", False, r"(?:RESPONSAVEIS|RESPONSAVEL|ASSINATURA|TIPO\s+DE\s+DOCUMENTO|TITULO\s+DO\s+DOCUMENTO|ASSUNTO|"
                       r"PAGINA)"),
]
RX_ROTULOS = [(campo, forte, re.compile(rf"^\s*{rx}(?![A-Z])\s*[:\-–]?\s*")) for campo, forte, rx in ROTULOS]
RX_DATA = re.compile(r"([\dOoIl]{1,2})\s*[/.-]\s*([\dOoIl]{1,2})\s*[/.-]\s*([\dOoIl]{2,4})")
RX_PAGINA = re.compile(r"^\s*(P[ÁA]G(?:INA)?\.?\s*)?\d{1,3}\s*(DE|/)\s*\d{1,3}\s*$", re.I)


def _digitos(texto: str) -> str:
    return texto.translate(str.maketrans("OoIl", "0011"))


def _data_lida(texto: str | None) -> date | None:
    achado = RX_DATA.search(texto or "")
    if not achado:
        return None
    d, m, a = (int(_digitos(g)) for g in achado.groups())
    a += 2000 if a < 100 else 0
    try:
        valor = date(a, m, d)
    except ValueError:
        return None
    return valor if 1990 <= valor.year <= 2100 else None


def _rotulo(texto: str, fraco: bool) -> tuple[str | None, str]:
    plano = _plano(texto)
    for campo, forte, rx in RX_ROTULOS:
        if not forte and not fraco:
            continue
        achado = rx.match(plano)
        if achado:
            return campo, texto[achado.end():].strip(" :-–\t")
    return None, ""


class _Rotulos:
    """Lê os pares rótulo/valor ("VERSÃO" e "01", na mesma linha ou na seguinte) da capa e do cabeçalho de controle.
    `fraco`: aceita também DATA, CARGO… (só na tabela de controle e na capa, onde não são campos de formulário)."""

    def __init__(self, lido: Lido, fraco: bool = False):
        self.lido, self.fraco = lido, fraco
        self.pendente: str | None = None
        self.pessoas: list[tuple[str, str]] = []
        self.cargos: list[str] = []

    def ver(self, texto: str) -> bool:
        """True se o texto é um rótulo (ou o valor do rótulo anterior): ele não vai para o texto do documento."""
        texto = _espacos(texto)
        if not texto:
            return False
        campo, valor = _rotulo(texto, self.fraco)
        if campo is not None and valor and not re.search(r"[A-Za-zÀ-ÿ0-9]", valor):
            self.pendente = None
            return False  # "Elaborado por: ______": campo de formulário para preencher, fica no texto
        if campo is None:
            if self.pendente is None or len(texto) > 120 or "__" in texto:
                self.pendente = None
                return False
            campo, self.pendente = self.pendente, None
            self._aplicar(campo, texto)
            return True
        if valor:
            self._aplicar(campo, valor)
            self.pendente = None
        else:
            self.pendente = campo
        return True

    def _aplicar(self, campo: str, valor: str) -> None:
        lido = self.lido
        if campo == "codigo":
            bruto = re.sub(r"\s+", "", valor)
            if lido.codigo is None and re.search(r"[A-Z]", bruto, re.I) and not acervo._modelo_de_preenchimento(bruto):
                lido.codigo = acervo.normalizar_codigo(bruto)
            elif lido.codigo and lido.codigo.endswith(("/", ".")) and re.fullmatch(r"[\dOoIl]{2,4}", bruto):
                lido.codigo += _digitos(bruto)
        elif campo == "versao":
            achado = re.search(r"[\dOoIl]{1,3}", valor)
            if lido.versao is None and achado:
                lido.versao = acervo.normalizar_versao(_digitos(achado.group(0)))
        elif campo == "validade":
            lido.validade = lido.validade or _data_lida(valor)
        elif campo == "emissao":
            lido.emissao = lido.emissao or _data_lida(valor)
        elif campo in ("elaboracao", "revisao", "aprovacao"):
            if (not _data_lida(valor) and len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", valor)) >= 2
                    and not re.match(r"(?i)\s*(tipo|t[íi]tulo|p[áa]gina|data|vers)", valor)):
                self.pessoas.append((campo, valor[:160]))
        elif campo == "cargo":
            self.cargos.append(valor[:120])
        elif campo == "distribuido":
            lido.distribuido = lido.distribuido or valor[:160]

    def fim(self) -> None:
        for (papel, nome), cargo in zip(self.pessoas, self.cargos + [""] * len(self.pessoas)):
            partes = re.split(r"\s+[—–-]\s+", nome, maxsplit=1)  # "Késia Maia Sá – Enfermeira da Qualidade"
            if not cargo and len(partes) == 2:
                nome, cargo = partes
            self.lido.pessoas.setdefault(papel, []).append(Pessoa(nome.strip()[:120], cargo.strip()[:120]))
        self.pessoas, self.cargos = [], []


def _eh_controle(textos: list[str]) -> bool:
    """A tabela (ou página) de controle: tem ao menos dois rótulos fortes (código, versão, validade, elaboração…)."""
    campos = {_rotulo(t, False)[0] for t in textos}
    return len(campos - {None}) >= 2


def _historico(linhas: list[list[str]]) -> list[dict] | None:
    """A tabela do histórico de revisões (DATA | REVISOR | VERSÃO | ITEM ALTERADO | DESCRIÇÃO): as linhas preenchidas.
    None se não é essa tabela."""
    inicio = None
    for n, linha in enumerate(linhas):
        planos = [_plano(c) for c in linha]
        if any("DATA" in p for p in planos) and any("DESCRI" in p or "ALTERA" in p for p in planos):
            inicio = n
            break
    if inicio is None:
        return None
    colunas: dict[str, int] = {}
    for j, p in enumerate(_plano(c) for c in linhas[inicio]):
        for campo, palavras in (("data", ("DATA",)), ("revisor", ("REVISOR", "RESPONS", "ELABORA", "NOME")),
                                ("versao", ("VERS", "EDICAO", "REV.")), ("item", ("ITEM",)),
                                ("descricao", ("DESCRI", "ALTERA"))):
            if campo not in colunas and any(x in p for x in palavras):
                colunas[campo] = j
                break
    saida = []
    for linha in linhas[inicio + 1:]:
        if any("VALIDA" in _plano(c) for c in linha):
            break

        def valor(campo: str) -> str:
            j = colunas.get(campo)
            texto = linha[j].strip() if j is not None and j < len(linha) else ""
            return "" if texto.upper() in ("NA", "N/A", "-", "—", "N.A.") else texto

        quando = _data_lida(valor("data"))
        if quando is None and not valor("descricao"):
            continue
        saida.append({"data": quando.isoformat() if quando else None, "revisor": valor("revisor")[:160],
                      "versao": acervo.normalizar_versao(_digitos(valor("versao"))) or "",
                      "item": valor("item")[:160], "descricao": valor("descricao")[:500]})
    return saida


# ---------- seções e listas ----------

SECOES = {"OBJETIVO", "OBJETIVOS", "OBJETIVO GERAL", "OBJETIVOS ESPECIFICOS", "INTRODUCAO", "JUSTIFICATIVA", "APLICACAO",
          "ABRANGENCIA", "CAMPO DE APLICACAO", "AREA DE APLICACAO", "DEFINICOES", "DEFINICOES E SIGLAS", "SIGLAS",
          "SIGLAS E DEFINICOES", "SIGLAS E ABREVIATURAS", "RESPONSABILIDADES", "RESPONSAVEIS", "DESCRICAO",
          "DESCRICAO DO PROCEDIMENTO", "PROCEDIMENTO", "PROCEDIMENTOS", "MATERIAIS", "MATERIAIS NECESSARIOS",
          "MATERIAL", "REFERENCIAS", "REFERENCIAS BIBLIOGRAFICAS", "REFERENCIA", "ANEXO", "ANEXOS", "APENDICE",
          "APENDICES", "GLOSSARIO", "CONCLUSAO", "CONSIDERACOES FINAIS", "DIRETRIZES", "METAS", "INDICADORES",
          "MONITORAMENTO", "ESCOPO", "FINALIDADE", "PUBLICO ALVO", "DOCUMENTOS RELACIONADOS", "REGISTROS",
          "ATRIBUICOES", "COMPETENCIAS", "DISPOSICOES GERAIS", "DISPOSICOES FINAIS", "APRESENTACAO", "FLUXO",
          "CRITERIOS", "ORIENTACOES", "RECOMENDACOES", "ACOES", "PLANO DE ACAO", "CONTEXTO", "RISCOS",
          "COMPOSICAO", "COMPETENCIA", "DA COMPOSICAO", "DAS ATRIBUICOES", "DAS REUNIOES", "DA FINALIDADE"}
RX_SECAO_NUMERADA = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\s*[.)\-–]?\s+(\S.{1,110})$")
RX_MARCADOR = re.compile(r"^[•●▪◦►➢✓✔\-–*·]\s*(\S.*)$")
RX_ROTULO_ITEM = re.compile(r"^(\d{1,2}|[a-zA-Z])\s*([.)])\s+(\S.*)$")
RX_SUMARIO = re.compile(r"(\.{2,}|…|_{2,}|\s)\s*\d{1,3}\s*$")


def _secao_conhecida(texto: str) -> bool:
    plano = _chave(texto).strip(" :.-–")
    return plano in SECOES or bool(re.match(r"^(ANEXO|APENDICE|CAPITULO|SECAO)\b", plano))


def _titulo(texto: str) -> tuple[int, str] | None:
    """(nível, nome) se a linha é título de seção ("1. OBJETIVO", "3.1 Definições", "REFERÊNCIAS")."""
    texto = texto.strip()
    achado = RX_SECAO_NUMERADA.match(texto)
    if achado:
        numero, resto = achado.group(1), achado.group(2).strip()
        if resto.endswith((".", ";", ",")) or len(resto) > 90:
            return None
        if _maiusculo(resto):
            return (1 if "." not in numero else 2), resto
        if "." in numero and len(resto) <= 70 and resto[0].isupper():
            return 2, resto
        return None
    if len(texto) <= 60 and _maiusculo(texto) and _secao_conhecida(texto):
        return 1, texto.strip(" :")
    return None


def _item(texto: str) -> str | None:
    """A linha de lista no formato do app ("- texto", "a) texto"), ou None."""
    if achado := RX_MARCADOR.match(texto):
        return f"- {achado.group(1)}"
    if achado := RX_ROTULO_ITEM.match(texto):
        return f"{achado.group(1)}{achado.group(2)} {achado.group(3)}"
    return None


# ---------- Word (.docx) ----------


def _ligado(el) -> bool:
    return el is not None and el.get(W + "val", "true").lower() not in ("0", "false", "none")


def _numeracao(xml: bytes) -> dict[str, dict[int, tuple[str, str, int]]]:
    """numId -> {nível: (formato, texto do rótulo, início)} (do numbering.xml)."""
    raiz = ET.fromstring(xml)
    abstratos = {}
    for abstrato in raiz.findall(W + "abstractNum"):
        niveis = {}
        for lvl in abstrato.findall(W + "lvl"):
            fmt, txt, ini = lvl.find(W + "numFmt"), lvl.find(W + "lvlText"), lvl.find(W + "start")
            niveis[int(lvl.get(W + "ilvl", "0"))] = (
                fmt.get(W + "val") if fmt is not None else "decimal", txt.get(W + "val") if txt is not None else "%1.",
                int(ini.get(W + "val")) if ini is not None and (ini.get(W + "val") or "").isdigit() else 1)
        abstratos[abstrato.get(W + "abstractNumId")] = niveis
    saida = {}
    for num in raiz.findall(W + "num"):
        ref = num.find(W + "abstractNumId")
        if ref is not None:
            saida[num.get(W + "numId")] = abstratos.get(ref.get(W + "val"), {})
    return saida


def _estilos_docx(xml: bytes) -> dict[str, dict]:
    saida = {}
    for estilo in ET.fromstring(xml).findall(W + "style"):
        nome = estilo.find(W + "name")
        ppr, rpr = estilo.find(W + "pPr"), estilo.find(W + "rPr")
        num = ppr.find(W + "numPr") if ppr is not None else None
        num_id = num.find(W + "numId") if num is not None else None
        nivel = num.find(W + "ilvl") if num is not None else None
        saida[estilo.get(W + "styleId")] = {
            "nome": (nome.get(W + "val") if nome is not None else "").lower(),
            "num": (num_id.get(W + "val"), int(nivel.get(W + "val")) if nivel is not None else 0)
            if num_id is not None else None,
            "negrito": rpr is not None and _ligado(rpr.find(W + "b")),
        }
    return saida


def _nivel_de_titulo(nome_estilo: str) -> int | None:
    achado = re.match(r"^(?:heading|t[íi]tulo)\s*(\d)", nome_estilo)
    if achado:
        return 1 if achado.group(1) == "1" else 2
    return None


def _romano(n: int) -> str:
    valores = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
               (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    saida = ""
    for valor, letra in valores:
        while n >= valor:
            saida, n = saida + letra, n - valor
    return saida


def _formatar(numero: int, formato: str) -> str:
    if formato in ("lowerLetter", "upperLetter"):
        letra = chr(ord("a") + (numero - 1) % 26)
        return letra if formato == "lowerLetter" else letra.upper()
    if formato in ("lowerRoman", "upperRoman"):
        romano = _romano(numero)
        return romano.lower() if formato == "lowerRoman" else romano
    return str(numero)


def _runs(el):
    for filho in el:
        if filho.tag == W + "r":
            yield filho
        elif filho.tag in (W + "hyperlink", W + "ins", W + "smartTag", W + "fldSimple", W + "sdt", W + "sdtContent",
                           W + "customXml"):
            yield from _runs(filho)


class _LeitorDocx:
    def __init__(self, lido: Lido, z: zipfile.ZipFile, rels: dict, numeros: dict, estilos: dict):
        self.lido, self.z, self.rels, self.numeros, self.estilos = lido, z, rels, numeros, estilos
        self.contadores: dict[str, list[int]] = {}
        self.secoes = 0
        self.em_historico = self.em_sumario = False
        self.rotulos = _Rotulos(lido)
        self.vistas: set[str] = set()
        # a capa feita de parágrafos (título, nomes, ELABORAÇÃO, REVISÃO…): guardada até a quebra de página, o sumário
        # ou a 1ª seção; se tiver rótulos de controle, vira o controle e sai do texto
        self.capa_aberta = True
        self.guardado: list[tuple] = []

    def fechar_capa(self) -> None:
        if not self.capa_aberta:
            return
        self.capa_aberta = False
        textos = [g[1] for g in self.guardado if g[0] == "linha"]
        if _eh_controle([t.replace("**", "") for t in textos]):
            leitor = _Rotulos(self.lido, fraco=True)
            for texto in textos:
                leitor.ver(texto.replace("**", ""))
            leitor.fim()
        else:
            for guardado in self.guardado:
                if guardado[0] == "linha":
                    self.linha(*guardado[1:])
                else:
                    self.lido.figura(guardado[1])
        self.guardado = []

    def na_capa(self, texto: str) -> bool:
        """True enquanto o parágrafo ainda pode ser da capa (e foi guardado)."""
        if not self.capa_aberta:
            return False
        plano = _chave(texto.replace("**", ""))
        if (plano.strip(" :") in ("SUMARIO", "INDICE") or len(self.guardado) > 60
                or (_secao_conhecida(texto.replace("**", "")) and _rotulo(texto, False)[0] is None)):
            self.fechar_capa()
            return False
        return True

    # texto do parágrafo, com **negrito**
    def texto(self, p, negrito_estilo: bool) -> tuple[str, bool]:
        partes = []
        for r in _runs(p):
            rpr = r.find(W + "rPr")
            b = _ligado(rpr.find(W + "b")) if rpr is not None and rpr.find(W + "b") is not None else negrito_estilo
            pedaco = ""
            for x in r:
                if x.tag == W + "t":
                    pedaco += x.text or ""
                elif x.tag in (W + "tab", W + "br", W + "cr"):
                    pedaco += " "
                elif x.tag == W + "noBreakHyphen":
                    pedaco += "-"
            if pedaco:
                partes.append((pedaco, b))
        bruto = "".join(t for t, _ in partes)
        if not bruto.strip():
            return "", False
        if all(b for t, b in partes if t.strip()):
            return _espacos(bruto), True
        saida, aberto = "", False
        for pedaco, b in partes:
            if not pedaco.strip():
                saida += pedaco
            elif b and not aberto:
                miolo = pedaco.lstrip()
                saida += pedaco[:len(pedaco) - len(miolo)] + "**" + miolo
                aberto = True
            elif not b and aberto:
                fim = saida.rstrip()
                saida = fim + "**" + saida[len(fim):] + pedaco
                aberto = False
            else:
                saida += pedaco
        if aberto:
            fim = saida.rstrip()
            saida = fim + "**" + saida[len(fim):]
        saida = re.sub(r"\*\*([^\w*]{1,3})\*\*", r"\1", saida.replace("****", ""))  # negrito só num ponto
        return _espacos(saida), False

    def numero(self, ppr, estilo: dict) -> tuple[str, str, int] | None:
        """(formato, rótulo, nível) da numeração automática do parágrafo, ou None."""
        num = ppr.find(W + "numPr") if ppr is not None else None
        num_id, nivel = (estilo.get("num") or (None, 0))
        if num is not None:
            el_id, el_nivel = num.find(W + "numId"), num.find(W + "ilvl")
            num_id = el_id.get(W + "val") if el_id is not None else num_id
            nivel = int(el_nivel.get(W + "val")) if el_nivel is not None else nivel
        if not num_id or num_id == "0" or num_id not in self.numeros:
            return None
        niveis = self.numeros[num_id]
        formato, modelo, inicio = niveis.get(nivel, ("decimal", "%1.", 1))
        if formato in ("none",):
            return None
        contas = self.contadores.setdefault(num_id, [0] * 9)
        contas[nivel] = (contas[nivel] or niveis.get(nivel, ("", "", 1))[2] - 1) + 1
        for k in range(nivel + 1, 9):
            contas[k] = 0
        rotulo = modelo
        for k in range(nivel + 1):
            fmt_k = niveis.get(k, ("decimal", "", 1))[0]
            rotulo = rotulo.replace(f"%{k + 1}", _formatar(max(contas[k], 1), fmt_k))
        return formato, rotulo.strip(), nivel

    def figuras(self, el, minimo_cm: float = 2.5) -> list[bytes]:
        fora = {id(x) for fb in el.iter(MC + "Fallback") for x in fb.iter()}
        saida = []
        for caixa in [*el.iter(WP + "inline"), *el.iter(WP + "anchor")]:
            if id(caixa) in fora:
                continue
            extensao = caixa.find(WP + "extent")
            largura = int(extensao.get("cx", "0")) / EMU_POR_CM if extensao is not None else 0
            altura = int(extensao.get("cy", "0")) / EMU_POR_CM if extensao is not None else 0
            if largura < minimo_cm and altura < minimo_cm:
                continue  # ícone, logotipo
            blip = next(caixa.iter(A + "blip"), None)
            alvo = self.rels.get(blip.get(R + "embed")) if blip is not None else None
            if not alvo:
                continue
            caminho = posixpath.normpath(alvo.lstrip("/") if alvo.startswith("/") else posixpath.join("word", alvo))
            try:
                dados = _imagem_web(self.z.read(caminho))
            except (KeyError, OSError):
                continue
            if dados is None:
                continue
            resumo = hashlib.sha256(dados).hexdigest()
            if resumo not in self.vistas:
                self.vistas.add(resumo)
                saida.append(dados)
        return saida

    def corpo(self, corpo) -> None:
        for el in corpo:
            if el.tag == W + "p":
                self.paragrafo(el)
            elif el.tag == W + "tbl":
                self.tabela(el)
            elif el.tag == W + "sdt":
                galeria = el.find(f"{W}sdtPr/{W}docPartObj/{W}docPartGallery")
                if galeria is not None and "contents" in (galeria.get(W + "val") or "").lower():
                    continue  # sumário automático: o app faz o dele
                conteudo = el.find(W + "sdtContent")
                if conteudo is not None:
                    self.corpo(conteudo)

    def paragrafo(self, p, na_tabela: bool = False, pode_capa: bool | None = None) -> None:
        ppr = p.find(W + "pPr")
        estilo_id = ppr.find(W + "pStyle") if ppr is not None else None
        estilo = self.estilos.get(estilo_id.get(W + "val"), {}) if estilo_id is not None else {}
        nome_estilo = estilo.get("nome", "")
        if nome_estilo.startswith(("toc", "sumário", "sumario")):
            return
        texto, negrito = self.texto(p, estilo.get("negrito", False))
        numero = self.numero(ppr, estilo)
        figuras = [] if na_tabela else self.figuras(p, 2.5 if self.secoes else 6.0)
        fora = {id(x) for fb in p.iter(MC + "Fallback") for x in fb.iter()}
        caixas = [t for t in p.iter(W + "txbxContent") if id(t) not in fora]
        if texto:
            if (not na_tabela if pode_capa is None else pode_capa) and self.na_capa(texto):
                self.guardado.append(("linha", texto, negrito, numero, nome_estilo))
            else:
                self.linha(texto, negrito, numero, nome_estilo)
        for caixa in caixas:  # caixa de texto: os parágrafos dela vêm depois
            for sub in caixa.findall(W + "p"):
                self.paragrafo(sub, na_tabela=True, pode_capa=True)
        for dados in figuras:
            if self.capa_aberta:
                self.guardado.append(("figura", dados))
            else:
                self.lido.figura(dados)
        quebra = any(br.get(W + "type") == "page" for br in p.iter(W + "br")) or (
            ppr is not None and (ppr.find(W + "sectPr") is not None or _ligado(ppr.find(W + "pageBreakBefore"))))
        if quebra and not na_tabela and self.capa_aberta:
            # a capa pode ter duas páginas (o título; depois os nomes, a elaboração e a aprovação)
            self.quebras_na_capa = getattr(self, "quebras_na_capa", 0) + 1
            textos = [g[1].replace("**", "") for g in self.guardado if g[0] == "linha"]
            if self.quebras_na_capa >= 2 or _eh_controle(textos):
                self.fechar_capa()

    def linha(self, texto: str, negrito: bool, numero, nome_estilo: str) -> None:
        lido = self.lido
        plano = _chave(texto)
        if "HISTORICO DE REVIS" in plano and len(plano) < 40:
            self.em_historico = True
            return
        if plano.strip(" :") in ("SUMARIO", "INDICE"):
            self.em_sumario = True
            return
        if self.em_sumario:
            if RX_SUMARIO.search(texto):
                return
            self.em_sumario = False
        if not self.secoes and self.rotulos.ver(texto):
            return
        nivel = _nivel_de_titulo(nome_estilo)
        curto = len(texto.replace("**", "")) <= 90 and not texto.rstrip().endswith((".", ";", ","))
        limpo = texto.replace("**", "")
        if nivel is None and numero and numero[0] in ("decimal", "upperRoman", "upperLetter") and curto:
            if numero[2] == 0 and (negrito or _maiusculo(limpo)):
                nivel = 1
            elif numero[2] == 1 and re.match(r"^\d+\.\d+", numero[1]) and (negrito or len(limpo) <= 80):
                nivel = 2  # "2.1 Definições" (a numeração em vários níveis)
        if nivel is None and not numero and curto and (negrito or _maiusculo(limpo)):
            achado = _titulo(limpo)
            if achado:
                nivel, limpo = achado
            elif negrito and _maiusculo(limpo) and len(limpo) <= 80:
                nivel = 1
        if nivel is not None:
            self.secoes += 1
            self.em_historico = False
            lido.linhas.append(("# " if nivel == 1 else "## ") + limpo.strip(" :"))
            return
        if numero:
            recuo = "  " if numero[2] >= 1 else ""
            if numero[0] == "bullet":
                lido.linhas.append(f"{recuo}- {texto}")
            elif re.fullmatch(r"(\d{1,2}|[a-zA-Z])[.)]", numero[1]):
                lido.linhas.append(f"{recuo}{numero[1]} {texto}")
            else:
                lido.linhas.append(f"{recuo}- {numero[1]} {texto}".rstrip())
            return
        item = _item(texto)
        lido.linhas.append(item if item else (f"**{texto}**" if negrito and len(texto) <= 200 else texto))

    def celulas(self, tc) -> tuple[str, bool]:
        partes, negritos = [], []
        for p in tc.iter(W + "p"):
            ppr = p.find(W + "pPr")
            estilo_id = ppr.find(W + "pStyle") if ppr is not None else None
            estilo = self.estilos.get(estilo_id.get(W + "val"), {}) if estilo_id is not None else {}
            texto, negrito = self.texto(p, estilo.get("negrito", False))
            if not texto:
                continue
            numero = self.numero(ppr, estilo)
            if numero:
                texto = f"• {texto}" if numero[0] == "bullet" else f"{numero[1]} {texto}"
            partes.append(texto)
            negritos.append(negrito)
        return "\n".join(partes), bool(negritos) and all(negritos)

    def tabela(self, tbl) -> None:
        grade = []
        for tr in tbl.findall(W + "tr"):
            linha = []
            for tc in tr.findall(W + "tc"):
                tcpr = tc.find(W + "tcPr")
                span = tcpr.find(W + "gridSpan") if tcpr is not None else None
                vmerge = tcpr.find(W + "vMerge") if tcpr is not None else None
                texto, negrito = self.celulas(tc)
                linha.append((texto, int(span.get(W + "val", "1")) if span is not None else 1,
                              vmerge is not None and vmerge.get(W + "val") in (None, "continue"), negrito))
            if linha:
                grade.append(linha)
        textos = [c[0] for linha in grade for c in linha if c[0]]
        if not textos:
            return
        partes = [t for texto in textos for t in texto.split("\n")]
        if not self.secoes and _eh_controle(partes):  # a tabela de controle (a capa do modelo da Qualidade)
            leitor = _Rotulos(self.lido, fraco=True)
            for parte in partes:
                leitor.ver(parte.replace("**", ""))
            leitor.fim()
            return
        if all(len(linha) == 1 for linha in grade):  # caixa de texto feita com tabela: vira parágrafos
            for tr in tbl.findall(W + "tr"):
                for tc in tr.findall(W + "tc"):
                    for p in tc.findall(W + "p"):
                        self.paragrafo(p, na_tabela=True, pode_capa=True)
            return
        self.fechar_capa()
        simples = [[c[0].replace("**", "") for c in linha] for linha in grade]
        historico = _historico(simples) if (self.em_historico or any(
            "HISTORICO" in _plano(t) for t in textos[:2])) else None
        if historico is not None:
            self.lido.historico += historico
            self.em_historico = False
            return
        if self.em_historico or (any("VALIDAC" in _plano(t) for t in textos[:3]) and len(grade) <= 6):
            return  # a tabela de assinaturas das validações
        if all(len(linha) == 1 for linha in grade):  # caixa de texto feita com tabela: vira parágrafos
            for tr in tbl.findall(W + "tr"):
                for tc in tr.findall(W + "tc"):
                    for p in tc.findall(W + "p"):
                        self.paragrafo(p, na_tabela=True)
            return
        linhas = []
        for n, linha in enumerate(grade):
            celulas = []
            for texto, span, continua, _ in linha:
                celulas.append("^" if continua else _celula(texto))
                celulas += ["<"] * (span - 1)
            linhas.append(_linha_tabela(celulas))
            if n == 0 and len(grade) > 1 and all(c[3] for c in linha if c[0]):
                linhas.append("|" + "---|" * len(celulas))
        _nova_tabela(self.lido.linhas)
        self.lido.linhas += linhas


def _imagem_web(dados: bytes) -> bytes | None:
    """PNG ou JPEG como vieram; outros formatos (BMP, GIF, TIFF) viram PNG; o que não abre (WMF, EMF) fica de fora."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(BytesIO(dados)) as imagem:
            if imagem.format in ("PNG", "JPEG"):
                return dados
            saida = BytesIO()
            imagem.convert("RGBA").save(saida, "PNG")
            return saida.getvalue()
    except (UnidentifiedImageError, OSError, ValueError):
        return None


def ler_docx(caminho: Path) -> Lido:
    lido = Lido()
    with zipfile.ZipFile(caminho) as z:
        nomes = set(z.namelist())
        raiz = ET.fromstring(z.read("word/document.xml"))
        rels = {}
        if "word/_rels/document.xml.rels" in nomes:
            rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("word/_rels/document.xml.rels"))}
        numeros = _numeracao(z.read("word/numbering.xml")) if "word/numbering.xml" in nomes else {}
        estilos = _estilos_docx(z.read("word/styles.xml")) if "word/styles.xml" in nomes else {}
        lido.paisagem = any(pg.get(W + "orient") == "landscape" for pg in raiz.iter(W + "pgSz"))
        # o cabeçalho da página (header1.xml…): é nele que fica a tabela de controle de muitos modelos
        for nome in sorted(n for n in nomes if re.fullmatch(r"word/header\d*\.xml", n)):
            cabecalho = ET.fromstring(z.read(nome))
            partes = ["".join(t.text or "" for t in p.iter(W + "t")) for p in cabecalho.iter(W + "p")]
            leitor = _Rotulos(lido, fraco=_eh_controle(partes))
            for parte in partes:
                leitor.ver(parte)
            leitor.fim()
        docx = _LeitorDocx(lido, z, rels, numeros, estilos)
        docx.corpo(raiz.find(W + "body"))
        docx.fechar_capa()
        docx.rotulos.fim()
    return lido


# ---------- Excel (.xlsx) ----------


def _valor_planilha(valor) -> str:
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y") if (valor.hour, valor.minute) == (0, 0) else valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, float):
        return str(int(valor)) if valor.is_integer() else f"{valor:.4g}".replace(".", ",")
    return _celula(str(valor))


UNIDADE = re.compile(r"UNIDADE DE ESPECIALIDADES|INSTITUTO ACQUA|SORRIR PRAIA GRANDE")


def ler_xlsx(caminho: Path) -> Lido:
    import openpyxl
    from openpyxl.utils import column_index_from_string

    lido = Lido()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        livro = openpyxl.load_workbook(caminho, data_only=True)
    folhas = []
    for planilha in livro.worksheets:
        if planilha.sheet_state != "visible":
            continue
        cheias = {(c.row, c.column): c.value for linha in planilha.iter_rows() for c in linha
                  if c.value is not None and str(c.value).strip()}
        if len(cheias) >= 3:
            folhas.append((planilha, cheias))
    rotulos = _Rotulos(lido)
    for planilha, cheias in folhas:
        if len(folhas) > 1:
            lido.linhas.append(f"# {planilha.title.strip()}")
        if planilha.page_setup.orientation == "landscape":
            lido.paisagem = True
        # as colunas que são a lista de uma caixa de seleção (validação de dados) não são da tabela
        apoio: set[int] = set()
        for validacao in planilha.data_validations.dataValidation:
            formula = (validacao.formula1 or "").replace("$", "")
            achado = re.fullmatch(r"([A-Z]{1,3})\d+:([A-Z]{1,3})\d+", formula)
            if validacao.type == "list" and achado and achado.group(1) == achado.group(2):
                apoio.add(column_index_from_string(achado.group(1)))
        cheias = {k: v for k, v in cheias.items() if k[1] not in apoio}
        if len(cheias) < 3:
            continue
        topo, coberta = {}, {}
        for faixa in planilha.merged_cells.ranges:
            topo[(faixa.min_row, faixa.min_col)] = (faixa.max_row, faixa.max_col)
            for r in range(faixa.min_row, faixa.max_row + 1):
                for c in range(faixa.min_col, faixa.max_col + 1):
                    if (r, c) != (faixa.min_row, faixa.min_col):
                        coberta[(r, c)] = (faixa.min_row, faixa.min_col)
        por_linha = Counter(r for r, _ in cheias)
        com_conteudo = sorted(por_linha)
        # o cabeçalho: a primeira linha quase tão cheia quanto a mais cheia (as de baixo podem ter colunas de apoio)
        maior = max(por_linha[r] for r in com_conteudo[:40])
        minimo = max(2, 0.6 * maior) if maior >= 2 else 1  # planilha só com uma célula por linha: a primeira serve
        cabecalho = next(r for r in com_conteudo[:40] if por_linha[r] >= minimo)
        # um vão de 3 ou mais colunas vazias separa a tabela das listas de apoio (que às vezes começam na mesma linha);
        # a célula mesclada ocupa todas as colunas dela
        ocupadas = sorted({x for r, c in cheias if r == cabecalho
                           for x in range(c, (topo[(r, c)][1] if (r, c) in topo else c) + 1)})
        blocos = [[ocupadas[0]]]
        for c in ocupadas[1:]:
            if c - blocos[-1][-1] > 3:
                blocos.append([c])
            else:
                blocos[-1].append(c)
        bloco = max(blocos, key=len)
        colunas_cab = [c for r, c in sorted(cheias) if r == cabecalho and bloco[0] <= c <= bloco[-1]]
        cmin = colunas_cab[0]
        cmax = max([colunas_cab[-1]] + [topo[(cabecalho, c)][1] for c in colunas_cab if (cabecalho, c) in topo])
        if len(colunas_cab) == 1:  # sem linha de cabeçalho clara: a faixa das colunas mais usadas
            usadas_todas = Counter(c for _, c in cheias)
            cmin, cmax = min(usadas_todas), max(usadas_todas)
            cabecalho = com_conteudo[0]
        # as linhas de título (acima do cabeçalho): parágrafos (o nome da unidade sai: o timbrado já tem)
        for r in [x for x in com_conteudo if x < cabecalho]:
            texto = _espacos(" ".join(str(cheias[(r, c)]) for c in sorted(c for rr, c in cheias if rr == r)))
            if texto and not UNIDADE.search(_plano(texto)) and not rotulos.ver(texto):
                lido.linhas.append(f"**{texto}**")
        usadas = sorted({c for r, c in cheias if cmin <= c <= cmax and r >= cabecalho}
                        | {c for (r, c) in topo if cmin <= c <= cmax and r >= cabecalho})
        if not usadas:
            continue
        ultima = max(r for r, c in cheias if cmin <= c <= cmax and r >= cabecalho)
        linhas, vazias = [], 0
        for r in range(cabecalho, ultima + 1):
            celulas = []
            for c in usadas:
                if (r, c) in coberta:
                    r0, c0 = coberta[(r, c)]
                    primeira = min(x for x in usadas if x >= c0) if any(x >= c0 for x in usadas) else c
                    celulas.append("^" if r0 < r and c == primeira else "<" if c != primeira or r0 == r else "^")
                elif (r, c) in cheias:
                    celulas.append(_valor_planilha(cheias[(r, c)]))
                else:
                    celulas.append("")
            if celulas and celulas[0] == "<":
                celulas[0] = ""
            if not any(x.strip() and x not in ("<", "^") for x in celulas):
                vazias += 1
                if vazias > 25:
                    continue
            else:
                vazias = 0
            linhas.append(_linha_tabela(celulas))
            if r == cabecalho and ultima > cabecalho:
                linhas.append("|" + "---|" * len(celulas))
        _nova_tabela(lido.linhas)
        lido.linhas += linhas
        if len(usadas) >= 6:
            lido.paisagem = True
    rotulos.fim()
    return lido


# ---------- PDF (com texto ou digitalizado) ----------


@dataclass
class _Seg:
    texto: str
    x0: float
    y0: float  # de cima para baixo, em pontos
    x1: float
    y1: float


@dataclass
class _Linha:
    celulas: list[_Seg]
    pagina: int = 0

    @property
    def y0(self) -> float:
        return min(s.y0 for s in self.celulas)

    @property
    def y1(self) -> float:
        return max(s.y1 for s in self.celulas)

    @property
    def x0(self) -> float:
        return min(s.x0 for s in self.celulas)

    @property
    def x1(self) -> float:
        return max(s.x1 for s in self.celulas)

    @property
    def altura(self) -> float:
        return max(self.y1 - self.y0, 1.0)

    @property
    def centro(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def texto(self) -> str:
        return _espacos(" ".join(s.texto for s in self.celulas))


def _juntar(segs: list[_Seg]) -> list[_Seg]:
    """Junta os pedaços de texto vizinhos da mesma linha; um espaço grande separa células (colunas de tabela)."""
    saida: list[_Seg] = []
    for s in sorted(segs, key=lambda s: s.x0):
        if saida:
            anterior = saida[-1]
            letra = max((anterior.x1 - anterior.x0) / max(len(anterior.texto), 1), (s.y1 - s.y0) * 0.45, 2.0)
            espaco = s.x0 - anterior.x1
            if espaco < max(2.2 * letra, 0.6 * PT_POR_CM):
                junta = "" if espaco < 0.15 * letra else " "
                saida[-1] = _Seg(anterior.texto + junta + s.texto, anterior.x0, min(anterior.y0, s.y0), max(anterior.x1, s.x1),
                                 max(anterior.y1, s.y1))
                continue
        saida.append(s)
    return saida


def _em_linhas(segs: list[_Seg], pagina: int) -> list[_Linha]:
    linhas: list[_Linha] = []
    for s in sorted(segs, key=lambda s: ((s.y0 + s.y1) / 2, s.x0)):
        centro, altura = (s.y0 + s.y1) / 2, max(s.y1 - s.y0, 1.0)
        if linhas and abs(centro - linhas[-1].centro) <= 0.45 * max(altura, linhas[-1].altura):
            linhas[-1].celulas.append(s)
        else:
            linhas.append(_Linha([s], pagina))
    for linha in linhas:
        linha.celulas = _juntar(linha.celulas)
    return linhas


def _segmentos_pdf(pagina, altura: float) -> list[_Seg]:
    texto = pagina.get_textpage()
    try:
        segs = []
        for i in range(texto.count_rects()):
            esquerda, baixo, direita, cima = texto.get_rect(i)
            conteudo = texto.get_text_bounded(esquerda, baixo, direita, cima)
            conteudo = _espacos(conteudo.replace("\r", " ").replace("\n", " ").replace("\x02", ""))
            if conteudo:
                segs.append(_Seg(conteudo, esquerda, altura - cima, direita, altura - baixo))
        return segs
    finally:
        texto.close()


def _png(imagem) -> bytes:
    saida = BytesIO()
    if imagem.width * imagem.height > 450_000:
        imagem.convert("RGB").save(saida, "JPEG", quality=85)
    else:
        imagem.save(saida, "PNG", optimize=True)
    return saida.getvalue()


def _figuras_pdf(pagina, largura: float, altura: float) -> list[tuple[float, tuple, bytes]]:
    """As figuras da página (y, posição, imagem): sem logotipos do cabeçalho e do rodapé, ícones e o fundo."""
    import pypdfium2.raw as raw

    saida = []
    for obj in pagina.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=3):
        esquerda, baixo, direita, cima = obj.get_bounds()
        w, h = direita - esquerda, cima - baixo
        topo = altura - cima
        if w < 2.5 * PT_POR_CM or h < 1.5 * PT_POR_CM or w * h > 0.8 * largura * altura:
            continue
        if topo < 0.12 * altura or (altura - baixo) > 0.93 * altura:
            continue
        try:
            corte = (max(esquerda, 0), max(baixo, 0), max(largura - direita, 0), max(altura - cima, 0))
            imagem = pagina.render(scale=150 / 72, crop=corte).to_pil()
        except Exception:  # noqa: BLE001 - figura que não renderiza fica de fora
            continue
        saida.append((topo, (round(esquerda), round(baixo), round(w), round(h)), _png(imagem)))
    return saida


def _ruido(linha: _Linha, mediana: float) -> bool:
    """Linha do OCR que é sujeira (letra miúda de figura, rabisco, carimbo)."""
    texto = linha.texto
    if linha.altura < 0.5 * mediana:
        return True
    palavras = re.findall(r"[A-Za-zÀ-ÿ0-9]+", texto)
    if not palavras:
        return True
    boas = [p for p in palavras if len(p) >= 3 or p.isdigit()]
    return len(texto) <= 3 or len(boas) / len(palavras) < 0.4


@dataclass
class _Pagina:
    numero: int
    largura: float
    altura: float
    linhas: list[_Linha]
    figuras: list[tuple[float, tuple, bytes]]
    ocr: bool = False


def _chave_repetida(texto: str) -> str:
    return re.sub(r"[\d\s]+", "", _plano(texto))[:80]


def ler_pdf(caminho: Path, usar_ocr: bool = True) -> Lido:
    import pypdfium2 as pdfium
    from PIL import ImageStat

    lido = Lido()
    documento = pdfium.PdfDocument(str(caminho))
    paginas: list[_Pagina] = []
    try:
        lido.paginas = len(documento)
        for n in range(min(len(documento), LIMITE_PAGINAS)):
            pagina = documento[n]
            largura, altura = pagina.get_size()
            if n == 0:
                lido.paisagem = largura > altura
            segs = _segmentos_pdf(pagina, altura)
            figuras = []
            com_ocr = False
            if sum(len(s.texto) for s in segs) < 60 and usar_ocr and ocr.disponivel():
                lida = ocr.ler_pagina_pdf(pagina)
                escala = ocr.escala(largura, altura)
                segs = [_Seg(l.texto, l.x / escala, l.y / escala, (l.x + l.largura) / escala,
                             (l.y + l.altura) / escala) for l in lida.linhas]
                com_ocr = True
                lido.ocr, lido.paginas_ocr = True, lido.paginas_ocr + 1
            linhas = _em_linhas(segs, n)
            if com_ocr and linhas:
                mediana = sorted(l.altura for l in linhas)[len(linhas) // 2]
                linhas = [l for l in linhas if not _ruido(l, mediana)]
            if not com_ocr:
                figuras = _figuras_pdf(pagina, largura, altura)
            elif sum(len(l.texto) for l in linhas) < 250:  # página que é quase só figura: entra a página inteira
                imagem = pagina.render(scale=150 / 72, crop=(0, 0, 0, altura * 0.12)).to_pil()
                if ImageStat.Stat(imagem.convert("L")).mean[0] < 250:
                    figuras = [(altura * 0.2, ("pagina", n), _png(imagem))]
                    linhas = [l for l in linhas if l.y0 < altura * 0.12]  # só o cabeçalho (sai depois)
            paginas.append(_Pagina(n, largura, altura, linhas, figuras, com_ocr))
    finally:
        documento.close()
    _limpar_paginas(lido, paginas)
    _montar(lido, paginas)
    return lido


def _limpar_paginas(lido: Lido, paginas: list[_Pagina]) -> None:
    """Tira o cabeçalho e o rodapé repetidos, o número da página e a capa (lendo o controle deles)."""
    total = len(paginas)
    contagem = Counter()
    for pg in paginas:
        vistos = {_chave_repetida(l.texto) for l in pg.linhas if l.y0 < 0.16 * pg.altura or l.y1 > 0.9 * pg.altura}
        contagem.update(vistos)
    repetidas = {k for k, n in contagem.items() if k and n >= max(2, 0.4 * total)}
    # a mesma figura (mesmo lugar e tamanho) em várias páginas é logotipo ou marca-d'água
    lugares = Counter(lugar for pg in paginas for _, lugar, _ in pg.figuras if lugar[0] != "pagina")
    rotulos = _Rotulos(lido)
    capa = _Rotulos(lido, fraco=True)
    # a capa: a primeira página com texto, se tiver dois ou mais rótulos fortes (elaboração, revisão, versão…)
    com_texto = [pg for pg in paginas if pg.linhas]
    primeira = com_texto[0] if com_texto else None
    if primeira is not None and not _eh_controle([c.texto for l in primeira.linhas for c in l.celulas]):
        primeira = None
    for pg in paginas:
        if pg.ocr and pg.numero == 0 and any(f[1][0] == "pagina" for f in pg.figuras):
            pg.figuras = []  # a 1ª página digitalizada que é só arte (a capa com o logotipo)
        pg.figuras = [f for f in pg.figuras if f[1][0] == "pagina" or lugares[f[1]] < 2]
        mantidas = []
        for linha in pg.linhas:
            texto = linha.texto
            regiao = linha.y0 < 0.22 * pg.altura or linha.y1 > 0.9 * pg.altura
            if regiao and (_chave_repetida(texto) in repetidas or RX_PAGINA.match(texto)):
                if pg is not primeira:
                    for celula in linha.celulas:
                        rotulos.ver(celula.texto)
                continue
            if (pg is not primeira and regiao and linha.y0 < 0.22 * pg.altura
                    and any(_rotulo(c.texto, False)[0] for c in linha.celulas)):
                for celula in linha.celulas:
                    rotulos.ver(celula.texto)
                continue
            if len(linha.celulas) == 1 and re.fullmatch(r"[\d/.\s-]{4,}", texto):
                continue  # só datas ou números soltos (do cabeçalho de controle)
            if linha.y0 < 0.22 * pg.altura and UNIDADE.search(_plano(texto)) and len(texto) < 120:
                continue  # o nome da unidade no topo: o timbrado já tem
            if linha.y1 > 0.92 * pg.altura and RX_PAGINA.search(texto):
                continue
            mantidas.append(linha)
        pg.linhas = mantidas
    if primeira is not None:
        if True:
            resto, da_capa = [], []
            achou_secao = False
            for linha in primeira.linhas:
                if not achou_secao and _titulo(linha.texto):
                    achou_secao = True
                if achou_secao:
                    resto.append(linha)
                else:
                    da_capa.append(linha)
            # a capa é uma tabela: o rótulo em cima e o valor embaixo, coluna por coluna
            colunas = _colunas(da_capa) if da_capa else []
            celulas = sorted(((_na_coluna(c.x0, colunas), c.y0, c.texto) for l in da_capa for c in l.celulas))
            for _, _, texto in celulas:
                capa.ver(texto)
            primeira.linhas = resto
            if not achou_secao:
                primeira.figuras = []
    rotulos.fim()
    capa.fim()


def _colunas(linhas: list[_Linha]) -> list[float]:
    """As colunas de uma tabela (o começo de cada uma), pelo começo das células."""
    inicios = sorted(c.x0 for linha in linhas for c in linha.celulas)
    grupos: list[list[float]] = []
    for x in inicios:
        if grupos and x - grupos[-1][-1] < 0.8 * PT_POR_CM:
            grupos[-1].append(x)
        else:
            grupos.append([x])
    return [min(g) for g in grupos][:14]


def _na_coluna(x: float, colunas: list[float]) -> int:
    j = 0
    for k, inicio in enumerate(colunas):
        if x >= inicio - 0.4 * PT_POR_CM:
            j = k
    return j


def _tabela_pdf(linhas: list[_Linha]) -> list[list[str]]:
    """As linhas viram a grade da tabela. As linhas bem juntas (o espaço entre elas menor que meia linha) são o texto
    da mesma célula que quebrou de linha; as colunas só de pontuação somem."""
    colunas = _colunas(linhas)
    grade: list[list[str]] = []
    anterior: _Linha | None = None
    for linha in linhas:
        celulas = [""] * len(colunas)
        for c in linha.celulas:
            j = _na_coluna(c.x0, colunas)
            celulas[j] = f"{celulas[j]} {c.texto}".strip()
        junta = (anterior is not None and grade and linha.pagina == anterior.pagina
                 and linha.y0 - anterior.y1 < 0.5 * min(linha.altura, anterior.altura))
        if junta:
            grade[-1] = [f"{a} {b}".strip() for a, b in zip(grade[-1], celulas)]
        else:
            grade.append(celulas)
        anterior = linha
    # coluna só com vírgulas e pontos (do texto que quebrou): junta com a da esquerda
    j = len(colunas) - 1
    while j > 0:
        if all(len(re.sub(r"[\W_]", "", linha[j])) == 0 for linha in grade):
            for linha in grade:
                linha[j - 1] = f"{linha[j - 1]}{linha[j]}".strip()
                del linha[j]
        j -= 1
    return [linha for linha in grade if any(c.strip() for c in linha)]


def _multipla(linha: _Linha) -> bool:
    """Linha com duas ou mais células separadas por um espaço grande (uma linha de tabela)."""
    if len(linha.celulas) < 2:
        return False
    return all(b.x0 - a.x1 >= 0.5 * PT_POR_CM for a, b in zip(linha.celulas, linha.celulas[1:]))


def _montar(lido: Lido, paginas: list[_Pagina]) -> None:
    """As linhas das páginas viram o texto no formato do app: seções, listas, parágrafos, tabelas e figuras."""
    fluxo: list[tuple] = []
    for pg in paginas:
        itens = [(l.y0, 0, l) for l in pg.linhas] + [(y, 1, dados) for y, _, dados in pg.figuras]
        for _, tipo, coisa in sorted(itens, key=lambda x: (x[0], x[1])):
            fluxo.append(("figura", coisa) if tipo == 1 else ("linha", coisa, pg))
    margens: dict[int, float] = {}
    for pg in paginas:
        inicios = sorted(round(l.x0) for l in pg.linhas if len(l.celulas) == 1)
        margens[pg.numero] = Counter(inicios).most_common(1)[0][0] if inicios else 0
    saida = lido.linhas
    paragrafo: list[str] = []
    ultima: _Linha | None = None
    modo = None  # "sumario", "historico", "validacoes"
    historico: list[_Linha] = []

    def fechar():
        nonlocal paragrafo
        if paragrafo:
            texto = paragrafo[0]
            for parte in paragrafo[1:]:
                texto = texto[:-1] + parte if texto.endswith("-") and parte[:1].islower() else f"{texto} {parte}"
            item = _item(texto)
            saida.append(item if item else texto)
        paragrafo = []

    i = 0
    while i < len(fluxo):
        entrada = fluxo[i]
        if entrada[0] == "figura":
            fechar()
            lido.figura(entrada[1])
            i += 1
            continue
        _, linha, pg = entrada
        texto = linha.texto
        plano = _chave(texto)
        if modo == "historico":
            if _titulo(texto) and "HISTORICO" not in plano or "VALIDA" in plano:
                lido.historico += _historico(_tabela_pdf(historico)) or []
                historico, modo = [], ("validacoes" if "VALIDA" in plano else None)
                if modo:
                    i += 1
                    continue
            else:
                historico.append(linha)
                i += 1
                continue
        if modo == "validacoes":
            if _titulo(texto):
                modo = None
            else:
                i += 1
                continue
        if plano.strip(" :") in ("SUMARIO", "INDICE"):
            fechar()
            modo = "sumario"
            i += 1
            continue
        if modo == "sumario":
            if RX_SUMARIO.search(texto) or (ultima is not None and linha.pagina == ultima.pagina and _titulo(texto)
                                             and RX_SUMARIO.search(texto)):
                ultima = linha
                i += 1
                continue
            modo = None
        if "HISTORICO DE REVIS" in plano and len(plano) < 50:
            fechar()
            modo, historico = "historico", []
            i += 1
            continue
        if plano.strip(" :") in ("VALIDACOES", "VALIDACAO"):
            fechar()
            modo = "validacoes"
            i += 1
            continue
        # tabela: duas ou mais linhas seguidas com células separadas
        if _multipla(linha) and i + 1 < len(fluxo) and fluxo[i + 1][0] == "linha" and _multipla(fluxo[i + 1][1]):
            fechar()
            bloco = [linha]
            j = i + 1
            while j < len(fluxo) and fluxo[j][0] == "linha":
                proxima = fluxo[j][1]
                if _multipla(proxima) or (len(proxima.celulas) == 1 and not _titulo(proxima.texto)
                                          and proxima.y0 - bloco[-1].y1 < 0.8 * proxima.altura
                                          and proxima.pagina == bloco[-1].pagina):
                    bloco.append(proxima)
                    j += 1
                else:
                    break
            grade = _tabela_pdf(bloco)
            _nova_tabela(saida)
            for n, celulas in enumerate(grade):
                saida.append(_linha_tabela([_celula(c) for c in celulas]))
                if n == 0 and len(grade) > 1:
                    saida.append("|" + "---|" * len(celulas))
            ultima = bloco[-1]
            i = j
            continue
        titulo = _titulo(texto)
        if titulo:
            fechar()
            saida.append(("# " if titulo[0] == 1 else "## ") + titulo[1])
            ultima = linha
            i += 1
            continue
        item = _item(texto)
        novo = (item is not None or ultima is None or linha.pagina != ultima.pagina and not paragrafo
                or (linha.pagina == ultima.pagina and linha.y0 - ultima.y1 > 0.9 * linha.altura))
        if not novo and paragrafo and ultima is not None:
            fim = paragrafo[-1].rstrip()
            recuo = linha.x0 - margens.get(linha.pagina, 0) > 0.6 * PT_POR_CM
            curta = (ultima.x1 - margens.get(ultima.pagina, 0)) < 0.7 * (pg.largura - 2 * margens.get(ultima.pagina, 0))
            novo = fim.endswith((".", ":", ";", "!", "?")) and texto[:1].isupper() and (recuo or curta)
        if novo:
            fechar()
        paragrafo.append(texto)
        ultima = linha
        i += 1
    fechar()
    if modo == "historico" and historico:
        lido.historico += _historico(_tabela_pdf(historico)) or []
    lido.linhas[:] = _sem_sumario(lido.linhas)


def _parecido(a: str, b: str) -> bool:
    from difflib import SequenceMatcher

    a, b = re.sub(r"[^A-Z]", "", _plano(a)), re.sub(r"[^A-Z]", "", _plano(b))
    return bool(a) and bool(b) and SequenceMatcher(None, a, b).ratio() >= 0.75


def _sem_sumario(linhas: list[str]) -> list[str]:
    """O sumário que não foi reconhecido (digitalizado, sem os números de página): as primeiras seções aparecem de novo
    logo adiante. Sai o trecho do sumário (o app faz o dele)."""
    titulos = [i for i, linha in enumerate(linhas) if linha.startswith("# ")]
    if len(titulos) < 4:
        return linhas
    primeiro = titulos[0]
    for k in titulos[2:]:
        if _parecido(linhas[primeiro][2:], linhas[k][2:]):
            trecho = linhas[primeiro:k]
            curtas = sum(1 for linha in trecho if len(linha) < 70)
            if curtas >= 0.6 * len(trecho):
                return linhas[:primeiro] + linhas[k:]
            break
    return linhas


def ler(caminho: Path, usar_ocr: bool = True) -> Lido:
    extensao = caminho.suffix.lower()
    if extensao == ".docx":
        return ler_docx(caminho)
    if extensao == ".xlsx":
        return ler_xlsx(caminho)
    if extensao == ".pdf":
        return ler_pdf(caminho, usar_ocr)
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Este tipo de arquivo não se constrói no app")


# ---------- o que cada arquivo vira (o mapa) ----------


@dataclass(frozen=True)
class Forma:
    acao: str  # DOCUMENTO (com capa e sumário), FORMULARIO (sem capa) ou ARQUIVO (fica como está)
    motivo: str
    modelo: str | None = None  # o nome do modelo do app

    @property
    def constroi(self) -> bool:
        return self.acao != ARQUIVO


MESES = (r"(?:JANEIRO|FEVEREIRO|MARCO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO|JAN|FEV|MAR|"
         r"ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)")
DESENHOS = [("FLUXOGRAMA", "fluxograma"), ("MAPA DE RISCO", "mapa de risco"), ("MAPA DE PROCESSO", "mapa de processos"),
            ("FUNCIONOGRAMA", "funcionograma"), ("ORGANOGRAMA", "organograma"), ("QR CODE", "QR code"),
            ("FOTOGRAFIA", "fotografia"), ("CADEIA DE VALOR", "cadeia de valor"), ("ETIQUETA", "etiqueta"),
            ("ETQ", "etiqueta"), ("ISHIKAWA", "diagrama de Ishikawa")]
JA_NO_APP = [  # os modelos da pasta 01 que já são modelos do app
    (r"\bPOP\b", "POP"), (r"\bPOLITICA\b", "Política"), (r"\bPROTOCOLO CLINICO\b", "Protocolo clínico"),
    (r"\bPROTOCOLO TECNICO\b", "Protocolo técnico"), (r"\bREGIMENTO\b", "Regimento"), (r"\bMANUAL\b", "Manual"),
    (r"\bNORMAS E ROTINAS\b", "Normas e rotinas"), (r"\bPLANO DE TRABALHO\b", "Plano de trabalho"),
    (r"\bPLANO DE CONTI", "Plano de contingência"), (r"\bCIRCULAR\b", "Circular"), (r"\bMEMORANDO\b", "Memorando"),
    (r"\bOFICIO\b", "Ofício"), (r"\bPORTARIA\b", "Portaria interna"),
]
TIMBRADO = r"\b(CABECALHO|PAPEL TIMBRADO|PAPEL-TIMBRADO|CAPA DE RELATORIO)\b"
REGISTROS = [
    (r"\b(CERTIFICADO|DECLARACAO|DECALARACAO)\b", "certificado ou declaração recebido"),
    (r"\bLISTA DE PRESENCA\b", "lista de presença"),
    (r"\b(PORTARIA|PRTARIA|DOU)\b", "portaria publicada (as novas saem do modelo Portaria interna)"),
    (r"^SEI\b|\bOFICIO\b", "ofício"),
    (r"\b(ACOMPANHAMENTO|CONSOLIDADO|PRODUTIVIDADE|ADOBE SCAN|PESQUISA DE SATISFACAO)\b", "planilha de dados"),
    (r"\bASSINAD[OA]\b", "documento já assinado"),
    (rf"\b{MESES}\b|\bBIMESTRE\b|\bTRIMESTR", "registro de um período (do mês ou do trimestre)"),
    (r"\bCRONOGRAMA\b", "cronograma do ano"),
    (r"\bRELATORIO\b", "relatório"),
]
TIPOS = [  # (regex no nome ou na pasta, ação, modelo)
    (r"\bNORMA ZERO\b", DOCUMENTO, "Norma"),
    (r"\bPROTOCOLO DE LONDRES\b", FORMULARIO, "Ferramenta da qualidade"),
    (r"\bPOP\b", DOCUMENTO, "POP"),
    (r"\b(PROTOCOLOS?|PT)\b", DOCUMENTO, "Protocolo"),
    (r"\b(POLITICAS?|POL)\b", DOCUMENTO, "Política"),
    (r"\b(REGIMENTOS?|RGT)\b", DOCUMENTO, "Regimento"),
    (r"\bNORMAS? E ROTINAS\b", DOCUMENTO, "Normas e rotinas"),
    (r"\bMANUAL\b", DOCUMENTO, "Manual"),
    (r"\bPLANO DE CONTI", DOCUMENTO, "Plano de contingência"),
    (r"\bPLANO (ANUAL|DE TRABALHO)\b", DOCUMENTO, "Plano de trabalho"),
    (r"\b(5W2H|PLANO DE ACAO)\b", FORMULARIO, "Plano de ação"),
    (r"\b(CHECKLIST|CKL)\b", FORMULARIO, "Checklist"),
    (r"\b(F\.?\s?T\.?\s?I|FICHAS? TECNICAS?)\b", FORMULARIO, "Ficha técnica de indicador"),
    (r"\b(FICHAS?|FCH)\b", FORMULARIO, "Ficha"),
    (r"\b(FORMULARIOS?|FOR)\b", FORMULARIO, "Formulário"),
    (r"\bMATRIZ DE RISCO\b", FORMULARIO, "Matriz de risco"),
    (r"\bSWOT\b", FORMULARIO, "Ferramenta da qualidade"),
    (r"\bSIPOC\b", FORMULARIO, "SIPOC"),
    (r"\b(TERMOS?|CONSENTIMENTO|CONSERTIMENTO|ORIENTACAO POS)\b", FORMULARIO, "Termo"),
    (r"\bFREQUENCIA\b", FORMULARIO, "Lista de frequência"),
    (r"\bCRONOGRAMA\b", FORMULARIO, "Cronograma"),
    (r"\bATAS?\b", FORMULARIO, "Ata de reunião"),
    (r"\bRELATORIO\b", FORMULARIO, "Relatório"),
    (r"\bMISSAO\b", FORMULARIO, "Documento institucional"),
]


def classificar(item: ArquivoAcervo, pasta: str) -> Forma:
    """O que o arquivo vira (sem olhar os outros: as cópias e as outras versões são vistas em `mapear`)."""
    nome = _chave(Path(item.nome_original or item.titulo).stem)
    lugar = _chave(pasta)
    extensao = Path(item.nome_original or "").suffix.lower()
    if item.documento_id is not None:
        return Forma(ARQUIVO, "Já é um documento emitido no app")
    if extensao in (".pptx", ".ppt", ".odp"):
        return Forma(ARQUIVO, "Apresentação: fica como o arquivo do PowerPoint")
    if extensao in (".png", ".jpg", ".jpeg"):
        return Forma(ARQUIVO, "Imagem: fica como o arquivo")
    if extensao not in (".docx", ".xlsx", ".pdf"):
        return Forma(ARQUIVO, "Formato antigo: abra no Word ou no Excel, salve em .docx ou .xlsx e envie a versão nova")
    modelo_editavel = "MODELOS EDITAVEIS" in lugar or re.search(r"\bMODELO\b", nome)
    if "MODELOS EDITAVEIS" in lugar:
        if re.search(TIMBRADO, nome):
            return Forma(ARQUIVO, "O app já põe o timbrado e o cabeçalho de controle em todo documento")
        for rx, modelo in JA_NO_APP:
            if re.search(rx, nome) and not re.search(r"\bPROTOCOLO DE LONDRES\b", nome):
                return Forma(ARQUIVO, f"Já é o modelo «{modelo}» do app (Documentos > Modelos de documento)", modelo)
    for chave, desenho in DESENHOS:  # "FLUXOGRAMA" também acha "05-FLUXOGRAMAS" e "FLU.CME.001"
        if re.search(rf"\b{chave}", lugar) or re.search(rf"\b{chave}", nome) or (
                chave == "FLUXOGRAMA" and re.match(r"^FLU\b", nome)):
            return Forma(ARQUIVO, f"Desenho ({desenho}): fica como o arquivo original")
    if not item.pesquisavel and extensao == ".xlsx":
        return Forma(ARQUIVO, "Planilha sem texto (só imagem): fica como o arquivo")
    if not modelo_editavel and not re.search(r"\b(NORMA ZERO|RELATORIO DIARIO)\b", nome):
        for rx, motivo in REGISTROS:
            if re.search(rx, nome):
                return Forma(ARQUIVO, f"Registro ({motivo}): guarda-se como está, não se revisa")
        if re.search(r"\bATAS?\b", nome) and extensao == ".pdf":
            return Forma(ARQUIVO, "Registro (ata de reunião): guarda-se como está, não se revisa")
        if re.search(r"\b(ATAS?|ATA DE REUNIAO|RELATORIO TRIMESTRAL|PORTARIAS?|CERTIFICADO|DECLARACAO|"
                     r"LISTA DE PRESENCA|CRONOGRAMA DE REUNIOES|RELATORIO)\b", lugar) and extensao == ".pdf":
            return Forma(ARQUIVO, "Registro (da pasta de atas, portarias ou relatórios): guarda-se como está")
    for alvo in (nome, lugar):
        for rx, acao, modelo in TIPOS:
            if re.search(rx, alvo):
                if modelo == "Protocolo":
                    modelo = "Protocolo técnico" if re.search(r"\b(TECNIC|ADM)", nome) else "Protocolo clínico"
                rotulo = "documento com capa, sumário e histórico" if acao == DOCUMENTO else "formulário"
                return Forma(acao, f"Constrói como {rotulo} (modelo «{modelo}»)", modelo)
    return Forma(ARQUIVO, "Não reconheci o tipo do documento pelo nome nem pela pasta: fica como arquivo")


@dataclass
class LinhaMapa:
    item: ArquivoAcervo
    pasta: str
    forma: Forma
    mesmo_que: int | None = None  # o item que é construído no lugar deste (cópia, outro formato, outra versão)


def _ano(item: ArquivoAcervo) -> int:
    anos = [int(a) for a in re.findall(r"(?<!\d)(20\d{2})(?!\d)", item.nome_original or "")]
    return max(anos) if anos else (item.emissao.year if item.emissao else 0)


def _preferencia(linha: LinhaMapa) -> tuple:
    """O que é construído quando há mais de um arquivo do mesmo documento: o mais novo; no mesmo ano, o Word, depois
    a planilha, o PDF com texto e por último o digitalizado."""
    item = linha.item
    extensao = Path(item.nome_original or "").suffix.lower()
    formato = {".docx": 0, ".xlsx": 1}.get(extensao, 2 if item.pesquisavel and not item.ocr else 3)
    antigo = bool(re.search(r"\bANTIG", _chave(item.nome_original or "")))
    return (antigo, -_ano(item), formato, -(item.emissao.toordinal() if item.emissao else 0), -item.id)


def _grupo(linha: LinhaMapa) -> tuple:
    item = linha.item
    if item.codigo:
        return ("codigo", item.codigo.upper())
    nome = _chave(Path(item.nome_original or item.titulo).stem)
    nome = re.sub(r"\(\d+\)|(?<!\d)(19|20)\d{2}(?!\d)|\b(ATUALIZAD[OA]|ANTIGO|MODELO|VERSAO \d+|V\d+)\b", " ", nome)
    nome = re.sub(r"[^A-Z0-9]+", " ", nome).strip()
    return ("nome", linha.pasta, nome)


def _titulos_parecidos(a: ArquivoAcervo, b: ArquivoAcervo) -> bool:
    from difflib import SequenceMatcher

    def limpo(item: ArquivoAcervo) -> str:
        nome = _chave(Path(item.nome_original or item.titulo).stem)
        return re.sub(r"[^A-Z]+", "", re.sub(r"(?<!\d)(19|20)\d{2}(?!\d)|\b(MODELO|ATUALIZAD[OA]|ANTIGO)\b", "", nome))

    x, y = limpo(a), limpo(b)
    # o que muda entre os dois títulos (sem o começo e o fim iguais): "PLANO DE CONTINGÊNCIA ATENDIMENTO" e "… TI"
    # começam igual, mas são documentos diferentes
    inicio = 0
    while inicio < min(len(x), len(y)) and x[inicio] == y[inicio]:
        inicio += 1
    fim = 0
    while fim < min(len(x), len(y)) - inicio and x[-1 - fim] == y[-1 - fim]:
        fim += 1
    resto_x, resto_y = x[inicio:len(x) - fim], y[inicio:len(y) - fim]
    if len(resto_x) + len(resto_y) <= 0.35 * max(len(x), len(y), 1):
        return True
    return SequenceMatcher(None, resto_x, resto_y).ratio() >= 0.6


def mapear(db: Session) -> list[LinhaMapa]:
    """O mapa do acervo: o que cada arquivo vigente vira. O mesmo documento em mais de um arquivo (Word e PDF, a cópia
    em outra pasta, o de 2025 e o de 2026) é construído uma vez só."""
    caminhos = acervo.caminhos(db)
    itens = db.scalars(select(ArquivoAcervo).where(ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE)
                       .order_by(ArquivoAcervo.id)).all()
    linhas, grupos, por_hash = [], defaultdict(list), {}
    for item in itens:
        pasta = caminhos.get(item.pasta_id, "") if item.pasta_id else ""
        linha = LinhaMapa(item, pasta, classificar(item, pasta))
        linhas.append(linha)
        if not linha.forma.constroi:
            continue
        if item.hash_sha256 and item.hash_sha256 in por_hash:
            linha.mesmo_que = por_hash[item.hash_sha256]
            continue
        if item.hash_sha256:
            por_hash[item.hash_sha256] = item.id
        grupos[_grupo(linha)].append(linha)
    for chave, membros in grupos.items():
        if len(membros) > 1:
            melhor = min(membros, key=_preferencia)
            for linha in membros:
                # o mesmo código com títulos bem diferentes é erro de código (copiado de outro documento), não o
                # mesmo documento: cada um é construído
                if linha is not melhor and (chave[0] != "codigo" or _titulos_parecidos(linha.item, melhor.item)):
                    linha.mesmo_que = melhor.item.id
    nomes = {linha.item.id: linha.item.nome_original for linha in linhas}
    for linha in linhas:
        if linha.mesmo_que is not None:
            linha.forma = Forma(ARQUIVO, f"O mesmo documento de «{nomes.get(linha.mesmo_que)}», que é o construído "
                                         "(cópia, outro formato ou versão mais antiga)", linha.forma.modelo)
    return linhas


def forma_do_item(db: Session, item: ArquivoAcervo) -> LinhaMapa:
    for linha in mapear(db):
        if linha.item.id == item.id:
            return linha
    pasta = acervo.caminhos(db).get(item.pasta_id, "") if item.pasta_id else ""
    return LinhaMapa(item, pasta, Forma(ARQUIVO, "Só a versão vigente se constrói"))


# ---------- a construção ----------


def garantir_modelo(db: Session, nome: str, capa: bool) -> ModeloDocumento:
    """O modelo do app com esse nome (cria, controlado, se ainda não existe)."""
    for modelo in db.scalars(select(ModeloDocumento)):
        if modelo.nome.casefold() == nome.casefold():
            return modelo
    pop = next((m for m in db.scalars(select(ModeloDocumento).where(
        ModeloDocumento.estrutura == EstruturaDocumento.CONTROLADO)) if m.aprovadores), None)
    modelo = ModeloDocumento(
        codigo=modelos.gerar_codigo(db, nome), nome=nome[:80],
        descricao="Criado na construção do acervo da Qualidade: confira as opções.", estrutura=EstruturaDocumento.CONTROLADO,
        digitos=2, recuo_cm=1.25, forma_assinatura=FormaAssinatura.APP, mostrar_assunto=False, data_no_fim=False,
        rotulo_ident="Matrícula", vocativo="", fecho="", texto_modelo="", rotulo_tipo=nome.upper()[:120],
        aprovadores=pop.aprovadores if pop is not None and capa else "", validade_meses=24, capa=capa, sistema=False,
        ativo=True)
    db.add(modelo)
    db.flush()
    return modelo


RX_FIGURA = re.compile(r"^\[figura (\d+)\]$")


def _titulo_documento(item: ArquivoAcervo) -> str:
    titulo = re.sub(r"\(\d+\)|\b(ATUALIZAD[OA]|atualizad[oa])\b|_", " ", item.titulo or "")
    titulo = re.sub(r"^\s*\d{1,3}\s*[.)\-–]\s*", "", titulo)  # "001. POP DE …": a numeração da pasta
    titulo = re.sub(r"\s*[-–.]\s*(MODELO|modelo)\s*$|^\s*(MODELO|modelo)\s*(DE|DO|DA)?\s+", "", titulo)
    return _espacos(titulo).strip(" -–.") or (item.titulo or "Documento")


@dataclass
class Construido:
    documento: Documento
    lido: Lido
    imagens: int


def construir(db: Session, item: ArquivoAcervo, usuario: Usuario, settings: Settings, hoje: date) -> Construido:
    """Lê o arquivo e cria o rascunho (na mesma pasta, como a versão seguinte). Não faz commit."""
    if item.documento_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este já é um documento do app")
    if item.construido is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Este arquivo já foi construído no app (documento {item.construido.id})")
    linha = forma_do_item(db, item)
    if not linha.forma.constroi:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, linha.forma.motivo)
    caminho = caminho_absoluto(item.caminho, settings) if item.caminho else None
    if caminho is None or not caminho.is_file():
        raise HTTPException(status.HTTP_409_CONFLICT, "O arquivo sumiu do acervo (recupere do backup)")
    try:
        lido = ler(caminho, settings.acervo_ocr)
    except HTTPException:
        raise
    except Exception as erro:  # noqa: BLE001 - arquivo corrompido ou num formato que a leitura não entende
        log.warning("Não deu para ler %s: %s", item.nome_original, erro)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"Não deu para ler o arquivo ({type(erro).__name__}): ele fica como está") from None
    modelo = garantir_modelo(db, linha.forma.modelo or "Documento", capa=linha.forma.acao == DOCUMENTO)
    ids = [regras.guardar_imagem(db, dados, usuario, settings).id for dados in lido.figuras]
    linhas = []
    for texto in lido.linhas:
        achado = RX_FIGURA.match(texto)
        linhas.append(f"[imagem {ids[int(achado.group(1))]}]" if achado else texto)
    corpo = "\n".join(linhas)[:LIMITE_CORPO]
    atual = item.versao or lido.versao
    historico = [h for h in lido.historico if h.get("data") or h.get("descricao")]
    if atual and not any(h.get("versao") == atual for h in historico):
        quem = (lido.pessoas.get("revisao") or lido.pessoas.get("elaboracao") or [Pessoa()])[0].nome
        emissao = item.emissao or lido.emissao
        historico.append({"data": emissao.isoformat() if emissao else None, "revisor": quem[:160], "versao": atual,
                          "item": "", "descricao": "Versão em vigor no arquivo original."})
    aprovacao = [p for p in lido.pessoas.get("aprovacao", []) if p.nome]
    controle = {
        "codigo": item.codigo or lido.codigo or "",
        "versao": (acervo.proxima_versao(atual) or "") if atual else "01",
        "validade": modelos.somar_meses(hoje, modelo.validade_meses or 24).isoformat(),
        "distribuido_para": (lido.distribuido or item.setor or "")[:160],
        "item_alterado": "",
        "alteracao": f"Documento passado para o sistema a partir do arquivo «{item.nome_original}».",
        "historico": historico[-60:],
        "aprovadores": "\n".join(f"{p.nome} | {p.cargo}".rstrip(" |") for p in aprovacao)[:2000],
        "paisagem": lido.paisagem,
    }
    controle["alteracao"] = controle["alteracao"][:500]
    documento = Documento(
        tipo=modelo.codigo, status=StatusDocumento.RASCUNHO, autor_id=usuario.id, assunto=_titulo_documento(item)[:300],
        corpo=corpo, vocativo="", fecho="", controle=controle, forma_assinatura=modelo.forma_assinatura,
        registrar_no_planner=False, elaborador_nome=usuario.nome, elaborador_cargo=usuario.cargo_rotulo,
        elaborador_ident=usuario.matricula, pasta_id=item.pasta_id, acervo_origem_id=item.id,
    )
    db.add(documento)
    db.flush()
    return Construido(documento, lido, len(ids))
