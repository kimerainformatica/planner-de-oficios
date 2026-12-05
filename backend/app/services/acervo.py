"""Acervo: os arquivos da instituição (enviados ou importados das pastas da Qualidade) e o controle de documentos.

Controle de documentos (acreditação ONA): cada documento tem código, versão, emissão e próxima revisão. A versão nova
entra como um item novo que aponta para a anterior, e a anterior fica obsoleta (continua consultável). A lista mestra
é a dos vigentes com código. O documento controlado emitido no app entra sozinho no acervo (`publicar_documento`).

Os arquivos ficam em `storage/acervo/<2 primeiros do SHA-256>/<SHA-256><extensão>`: o mesmo arquivo em pastas
diferentes ocupa o disco uma vez só, e só sai do disco quando nenhum item usa mais.
Para a busca, o texto do arquivo é lido na entrada (PDF com texto, Word, Excel, PowerPoint). O PDF digitalizado não
tem texto: é achado pelo título, código, tipo, setor e pasta.
"""

import hashlib
import logging
import mimetypes
import os
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from uuid import uuid4
from xml.etree import ElementTree as ET

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import AlertaPrazo, ArquivoAcervo, Documento, Modulo, PastaDocumento, SituacaoArquivo, Usuario
from app.services import ocr
from app.services.armazenamento import caminho_absoluto

log = logging.getLogger(__name__)
logging.getLogger("pypdf").setLevel(logging.ERROR)  # PDFs com pequenos defeitos geram avisos que não atrapalham a leitura

BLOCO = 1024 * 1024
LIMITE_TEXTO = 400_000  # caracteres guardados para a busca
LIMITE_PAGINAS = 300  # páginas lidas de um PDF
INICIO = 4000  # quanto do começo do texto (cabeçalho e 1ª página) é olhado para achar código, versão e datas
IGNORADOS = {"thumbs.db", "desktop.ini", ".ds_store"}  # arquivos do sistema que aparecem nas pastas


# ---------- permissões ----------


def eh_admin(usuario: Usuario) -> bool:
    return usuario.eh_admin_no(Modulo.DOCUMENTOS)


def pode_editar(item: ArquivoAcervo, usuario: Usuario) -> bool:
    """A ficha e as versões: quem enviou ou o administrador do módulo."""
    return eh_admin(usuario) or (item.enviado_por_id is not None and item.enviado_por_id == usuario.id)


def buscar(db: Session, item_id: int) -> ArquivoAcervo:
    item = db.get(ArquivoAcervo, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arquivo não encontrado no acervo")
    return item


# ---------- revisão (validade) ----------


def dias_para_revisao(item: ArquivoAcervo, hoje: date) -> int | None:
    """Dias até a próxima revisão (negativo: vencida), só para o vigente."""
    if item.validade is None or item.situacao != SituacaoArquivo.VIGENTE:
        return None
    return (item.validade - hoje).days


def alerta_revisao(item: ArquivoAcervo, hoje: date, dias: int) -> AlertaPrazo | None:
    falta = dias_para_revisao(item, hoje)
    if falta is None:
        return None
    if falta < 0:
        return AlertaPrazo.ATRASADO
    return AlertaPrazo.ATENCAO if falta <= dias else AlertaPrazo.EM_DIA


def filtro_revisao(qual: str, hoje: date, dias: int):
    """vencidas, chegando (até N dias), alerta (as duas) ou sem_validade, sempre entre os vigentes."""
    vigente = ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE
    limite = hoje + timedelta(days=dias)
    if qual == "vencidas":
        return vigente & (ArquivoAcervo.validade < hoje)
    if qual == "chegando":
        return vigente & (ArquivoAcervo.validade >= hoje) & (ArquivoAcervo.validade <= limite)
    if qual == "alerta":
        return vigente & (ArquivoAcervo.validade <= limite)
    return vigente & ArquivoAcervo.validade.is_(None)


def proxima_versao(versao: str | None) -> str | None:
    """"02" -> "03"; sem número, None (quem envia informa)."""
    if versao and versao.strip().isdigit():
        return str(int(versao) + 1).zfill(max(2, len(versao.strip())))
    return None


def normalizar_versao(versao: str | None) -> str | None:
    versao = (versao or "").strip()
    return versao.zfill(2) if versao.isdigit() and len(versao) < 2 else (versao[:10] or None)


def normalizar_codigo(codigo: str | None) -> str | None:
    """Tira espaços em volta dos pontos e deixa em maiúsculas ("PT.ODON.ASS. 011" -> "PT.ODON.ASS.011")."""
    if not codigo or not codigo.strip():
        return None
    return re.sub(r"\s*([./])\s*", r"\1", codigo.strip()).upper()[:60]


# ---------- pastas ----------


def caminhos(db: Session) -> dict[int, str]:
    """"Qualidade / 10-POP / CME" de cada pasta (as pastas são poucas: carrega todas de uma vez)."""
    pastas = {pid: (pai, nome) for pid, pai, nome in
              db.execute(select(PastaDocumento.id, PastaDocumento.pai_id, PastaDocumento.nome))}
    saida: dict[int, str] = {}
    for pid in pastas:
        partes, atual, vistos = [], pid, set()
        while atual in pastas and atual not in vistos:  # `vistos`: proteção contra ciclo
            vistos.add(atual)
            pai, nome = pastas[atual]
            partes.append(nome)
            atual = pai
        saida[pid] = " / ".join(reversed(partes))
    return saida


def descendentes(db: Session, pasta_id: int) -> set[int]:
    """A pasta e todas as que estão dentro dela."""
    filhos: dict[int | None, list[int]] = {}
    for pid, pai in db.execute(select(PastaDocumento.id, PastaDocumento.pai_id)):
        filhos.setdefault(pai, []).append(pid)
    saida, pilha = set(), [pasta_id]
    while pilha:
        atual = pilha.pop()
        if atual not in saida:
            saida.add(atual)
            pilha += filhos.get(atual, [])
    return saida


def pasta_filha(db: Session, pai_id: int | None, nome: str) -> PastaDocumento | None:
    """A pasta com esse nome dentro de `pai_id` (sem diferença de maiúsculas, também nas letras com acento: a
    comparação é feita aqui, porque o lower() do SQLite só converte A-Z)."""
    condicao = PastaDocumento.pai_id.is_(None) if pai_id is None else PastaDocumento.pai_id == pai_id
    alvo = nome.strip().casefold()
    return next((p for p in db.scalars(select(PastaDocumento).where(condicao)) if p.nome.casefold() == alvo), None)


# ---------- arquivos ----------


@dataclass(frozen=True)
class Guardado:
    caminho: str
    nome_original: str
    mime_type: str
    tamanho_bytes: int
    hash_sha256: str


def extensao_aceita(nome: str, settings: Settings) -> str:
    extensao = Path(nome).suffix.lower()
    if extensao not in settings.acervo_extensoes:
        aceitas = ", ".join(sorted(settings.acervo_extensoes))
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Tipo de arquivo não aceito no acervo. Use: {aceitas}")
    return extensao


def guardar(origem: BinaryIO, nome: str, settings: Settings, limite_mb: int | None = None) -> Guardado:
    """Copia o arquivo para o acervo (pelo SHA-256) e devolve onde ficou. Arquivo igual já guardado não é copiado de
    novo. `limite_mb` None: sem limite (importação)."""
    extensao = Path(nome).suffix.lower()
    temporario = caminho_absoluto(str(PurePosixPath("acervo", "tmp", f"{uuid4().hex}{extensao}")), settings)
    temporario.parent.mkdir(parents=True, exist_ok=True)
    limite = limite_mb * 1024 * 1024 if limite_mb else None
    sha, tamanho = hashlib.sha256(), 0
    try:
        with temporario.open("wb") as saida:
            while bloco := origem.read(BLOCO):
                tamanho += len(bloco)
                if limite and tamanho > limite:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Arquivo maior que {limite_mb} MB")
                sha.update(bloco)
                saida.write(bloco)
        if tamanho == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Arquivo vazio")
        resumo = sha.hexdigest()
        relativo = str(PurePosixPath("acervo", resumo[:2], f"{resumo}{extensao}"))
        destino = caminho_absoluto(relativo, settings)
        if destino.is_file():
            temporario.unlink()
        else:
            destino.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporario, destino)
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise
    mime = mimetypes.guess_type(nome)[0] or "application/octet-stream"
    return Guardado(relativo, Path(nome).name[:255], mime, tamanho, resumo)


def remover_se_ninguem_usa(db: Session, caminho: str | None, settings: Settings) -> None:
    """Apaga o arquivo do disco se nenhum item do acervo aponta mais para ele (chamar depois do commit)."""
    if not caminho:
        return
    if db.scalar(select(func.count()).select_from(ArquivoAcervo).where(ArquivoAcervo.caminho == caminho)) == 0:
        caminho_absoluto(caminho, settings).unlink(missing_ok=True)


def aplicar_arquivo(item: ArquivoAcervo, guardado: Guardado, settings: Settings) -> str:
    """Põe o arquivo guardado no item (com o texto para a busca) e devolve o texto lido."""
    item.caminho, item.nome_original, item.mime_type = guardado.caminho, guardado.nome_original, guardado.mime_type
    item.tamanho_bytes, item.hash_sha256 = guardado.tamanho_bytes, guardado.hash_sha256
    lido = ler_texto(caminho_absoluto(guardado.caminho, settings), settings.acervo_ocr)
    item.texto, item.pesquisavel, item.ocr = lido.texto or None, bool(lido.texto), lido.ocr
    return lido.texto


# ---------- texto dos arquivos (busca e dados do cabeçalho) ----------

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _xml_texto(conteudo: bytes, marca: str, separador_de: str | None = None) -> str:
    """Texto das tags `marca` (ex.: w:t), quebrando linha a cada `separador_de` (parágrafo, célula…)."""
    raiz = ET.fromstring(conteudo)
    if separador_de is None:
        return " ".join(t.text for t in raiz.iter(marca) if t.text)
    linhas = []
    for bloco in raiz.iter(separador_de):
        linha = "".join(t.text or "" for t in bloco.iter(marca)).strip()
        if linha:
            linhas.append(linha)
    return "\n".join(linhas)


def _texto_office(caminho: Path, extensao: str) -> str:
    with zipfile.ZipFile(caminho) as z:
        nomes = z.namelist()
        if extensao == ".docx":
            # o cabeçalho de controle (código, versão, datas) primeiro: é nele que `ler_dados` procura
            partes = sorted(n for n in nomes if re.fullmatch(r"word/header\d*\.xml", n))
            partes += ["word/document.xml"] + sorted(n for n in nomes if re.fullmatch(r"word/footer\d*\.xml", n))
            return "\n".join(_xml_texto(z.read(n), W + "t", W + "p") for n in partes if n in nomes)
        if extensao == ".xlsx":
            partes = [n for n in nomes if n == "xl/sharedStrings.xml" or re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
            return "\n".join(_xml_texto(z.read(n), S + "t", S + "si" if "shared" in n else None) for n in partes)
        if extensao == ".pptx":
            slides = sorted((n for n in nomes if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
            return "\n".join(_xml_texto(z.read(n), A + "t", A + "p") for n in slides)
    return ""


def _texto_pdf(caminho: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:  # sem a biblioteca, o PDF fica sem busca no conteúdo
        log.warning("pypdf não instalado: o texto dos PDFs não será lido")
        return ""
    leitor = PdfReader(str(caminho))
    if leitor.is_encrypted:
        try:
            leitor.decrypt("")
        except Exception:  # noqa: BLE001 - PDF protegido: fica sem texto
            return ""
    partes, total = [], 0
    for pagina in leitor.pages[:LIMITE_PAGINAS]:
        texto = pagina.extract_text() or ""
        partes.append(texto)
        total += len(texto)
        if total > LIMITE_TEXTO:
            break
    return "\n".join(partes)


def extrair_texto(caminho: Path) -> str:
    """O texto do arquivo, para a busca ("" se não há texto ou não dá para ler)."""
    extensao = caminho.suffix.lower()
    try:
        if extensao == ".pdf":
            bruto = _texto_pdf(caminho)
        elif extensao in (".docx", ".xlsx", ".pptx"):
            bruto = _texto_office(caminho, extensao)
        elif extensao in (".txt", ".csv"):
            dados = caminho.read_bytes()[: LIMITE_TEXTO * 2]
            try:
                bruto = dados.decode("utf-8")
            except UnicodeDecodeError:
                bruto = dados.decode("latin-1")
        else:
            return ""
    except Exception as erro:  # noqa: BLE001 - arquivo corrompido ou num formato diferente do da extensão
        log.info("Sem texto em %s: %s", caminho.name, erro)
        return ""
    return _limpar(bruto)


def _limpar(bruto: str) -> str:
    texto = re.sub(r"[ \t\r\f\v]+", " ", bruto.replace("\x00", ""))
    texto = re.sub(r"\n\s*\n+", "\n", texto).strip()
    return texto[:LIMITE_TEXTO] if len(re.sub(r"\W", "", texto)) >= 20 else ""


@dataclass(frozen=True)
class TextoLido:
    texto: str
    ocr: bool = False  # lido da imagem (PDF digitalizado, foto): pode ter erros de letras


def ler_texto(caminho: Path, usar_ocr: bool = True) -> TextoLido:
    """O texto do arquivo, para a busca. Sem texto, o PDF digitalizado e a imagem são lidos por OCR (o do Windows,
    na própria máquina; ver `services/ocr.py`)."""
    texto = extrair_texto(caminho)
    extensao = caminho.suffix.lower()
    if texto or not usar_ocr or extensao not in (".pdf", ".png", ".jpg", ".jpeg") or not ocr.disponivel():
        return TextoLido(texto)
    try:
        paginas = list(ocr.ler_pdf(caminho).values()) if extensao == ".pdf" else ocr.ler_imagem(caminho)
    except Exception as erro:  # noqa: BLE001 - arquivo que o OCR não abre: fica sem texto, como antes
        log.info("OCR não leu %s: %s", caminho.name, erro)
        return TextoLido("")
    texto = _limpar("\n".join(p.texto for p in paginas))
    return TextoLido(texto, bool(texto))


# ---------- dados do nome e do cabeçalho ----------

# Código no começo do nome: "RGT.SCIRAS.001- ...", "PT.ODON.ASS. 011- ...", "001. POP ...", "FCH.001. NSP - ..."
RX_CODIGO_NOME = re.compile(r"^\s*(?:\d{1,3}\.\s*)?([A-Z]{2,6}(?:\s*\.\s*[A-Z]{2,8}){0,3}\s*\.\s*\d{3,4})(?!\d)")
RX_CODIGO = re.compile(r"(?:c[óo]digo|doc\.?\s*n[º°o]?\.?)\s*:?\s*([A-Z][A-Z0-9]*(?:\s*[./]\s*[A-Z0-9]+){1,6})", re.I)
RX_VERSAO = re.compile(r"vers[ãa]o\s*:?\s*(\d{1,3})\b", re.I)
RX_EMISSAO = re.compile(r"(?:emiss[ãa]o|data\s+de\s+elabora[çc][ãa]o)\s*:?\s*(\d{2}/\d{2}/\d{4})", re.I)
RX_VALIDADE = re.compile(r"(?:pr[óo]xima\s+revis[ãa]o|data\s+de\s+validade|validade)\s*:?\s*(\d{2}/\d{2}/\d{4})", re.I)
RX_REVISAO = re.compile(r"(?<![Dd][Aa][Tt][Aa] [Dd][Ee] )revis[ãa]o\s*:?\s*(\d{2}/\d{2}/\d{4})", re.I)
RX_ANO = re.compile(r"^\d{4}$")


def _data(texto: str | None) -> date | None:
    if not texto:
        return None
    try:
        d = datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError:  # "00/00/0000" dos modelos
        return None
    return d if 1990 <= d.year <= 2100 else None


def _modelo_de_preenchimento(codigo: str) -> bool:
    """"XXX.XX.XX.XXX.001", "POL.HXXX.001": o código de exemplo dos modelos, não um código de verdade."""
    return "XX" in codigo.upper() or not re.search(r"\d", codigo)


@dataclass
class DadosLidos:
    titulo: str
    codigo: str | None = None
    versao: str | None = None
    emissao: date | None = None
    validade: date | None = None


def ler_dados(nome_arquivo: str, texto: str) -> DadosLidos:
    """Título e código do nome do arquivo; código, versão, emissão e próxima revisão do cabeçalho (o começo do texto).
    São sugestões: o item importado fica "a conferir"."""
    nome = Path(nome_arquivo).stem.strip()
    codigo = None
    achado = RX_CODIGO_NOME.match(nome)
    if achado:
        codigo = normalizar_codigo(achado.group(1))
        nome = nome[achado.end():].lstrip(" -–._").strip() or nome
    titulo = re.sub(r"\s+", " ", nome).strip(" -–_") or Path(nome_arquivo).name
    inicio = texto[:INICIO]
    if codigo is None:
        for achado in RX_CODIGO.finditer(inicio):
            candidato = normalizar_codigo(achado.group(1))
            if candidato and len(candidato) >= 5 and not _modelo_de_preenchimento(candidato):
                codigo = candidato
                break
    versao = normalizar_versao(m.group(1)) if (m := RX_VERSAO.search(inicio)) else None
    emissao = _data(m.group(1)) if (m := RX_EMISSAO.search(inicio)) else None
    validade = _data(m.group(1)) if (m := RX_VALIDADE.search(inicio)) else None
    if validade is None and (m := RX_REVISAO.search(inicio)):
        revisao = _data(m.group(1))
        if revisao and (emissao is None or revisao > emissao):  # "Revisão: 03/01/2027" depois da emissão: a próxima
            validade = revisao
    if validade and emissao and validade <= emissao:
        validade = None
    return DadosLidos(titulo=titulo[:255], codigo=codigo, versao=versao, emissao=emissao, validade=validade)


def sem_numeracao(nome: str) -> str:
    """"10-POP" -> "POP"; "02 - DOCUMENTOS INSTITUCIONAIS" -> "DOCUMENTOS INSTITUCIONAIS"."""
    return re.sub(r"^\s*\d{1,3}\s*[-–.]\s*", "", nome).strip() or nome.strip()


# ---------- versões, cópias e documento do app ----------


def versoes(db: Session, item: ArquivoAcervo) -> list[ArquivoAcervo]:
    """Todas as versões do documento, da mais nova para a mais antiga (segue `substitui_id` para trás e para a frente)."""
    primeiro, vistos = item, {item.id}
    while primeiro.substitui_id and primeiro.substitui_id not in vistos:
        anterior = db.get(ArquivoAcervo, primeiro.substitui_id)
        if anterior is None:
            break
        vistos.add(anterior.id)
        primeiro = anterior
    cadeia, atual, vistos = [primeiro], primeiro, {primeiro.id}
    while True:
        seguinte = db.scalar(select(ArquivoAcervo).where(ArquivoAcervo.substitui_id == atual.id)
                             .order_by(ArquivoAcervo.id))
        if seguinte is None or seguinte.id in vistos:
            break
        vistos.add(seguinte.id)
        cadeia.append(seguinte)
        atual = seguinte
    return list(reversed(cadeia))


def copias(db: Session, item: ArquivoAcervo) -> list[ArquivoAcervo]:
    """O mesmo arquivo (mesmo conteúdo) guardado em outras pastas."""
    if not item.hash_sha256:
        return []
    return list(db.scalars(select(ArquivoAcervo).where(ArquivoAcervo.hash_sha256 == item.hash_sha256,
                                                       ArquivoAcervo.id != item.id).order_by(ArquivoAcervo.id)))


def tornar_obsoleto(item: ArquivoAcervo, agora: datetime, motivo: str | None = None) -> None:
    item.situacao, item.obsoleto_em = SituacaoArquivo.OBSOLETO, agora
    if motivo:
        item.observacao = motivo[:500]


def vigentes_com_codigo(db: Session, codigo: str, exceto: int | None = None) -> list[ArquivoAcervo]:
    consulta = select(ArquivoAcervo).where(func.upper(ArquivoAcervo.codigo) == codigo.upper(),
                                           ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE)
    if exceto is not None:
        consulta = consulta.where(ArquivoAcervo.id != exceto)
    return list(db.scalars(consulta.order_by(ArquivoAcervo.emissao.desc(), ArquivoAcervo.id.desc())))


def publicar_documento(db: Session, doc: Documento, usuario: Usuario, agora: datetime) -> ArquivoAcervo:
    """O documento controlado emitido no app entra no acervo como a versão vigente do código; a que estava vigente
    (enviada, importada ou emitida antes) fica obsoleta e passa a ser a versão anterior desta."""
    controle = doc.controle or {}
    codigo = normalizar_codigo(controle.get("codigo"))
    validade = controle.get("validade")
    anteriores = vigentes_com_codigo(db, codigo) if codigo else []
    # construído a partir de um arquivo do acervo: ele é a versão anterior (mesmo que o código tenha mudado)
    origem = db.get(ArquivoAcervo, doc.acervo_origem_id) if doc.acervo_origem_id else None
    if origem is not None and origem.situacao == SituacaoArquivo.VIGENTE and origem not in anteriores:
        anteriores.insert(0, origem)
    corpo = (doc.corpo or "").strip()
    item = ArquivoAcervo(
        titulo=(doc.assunto or doc.titulo)[:255], codigo=codigo, tipo=doc.nome_tipo[:60],
        setor=(controle.get("distribuido_para") or "").strip()[:80] or None,
        versao=normalizar_versao(controle.get("versao")), emissao=doc.data_documento,
        validade=date.fromisoformat(validade) if validade else None, situacao=SituacaoArquivo.VIGENTE,
        substitui_id=anteriores[0].id if anteriores else None, pasta_id=doc.pasta_id, documento_id=doc.id,
        nome_original=f"{codigo or doc.titulo} - {doc.assunto}"[:251] + ".pdf", mime_type="application/pdf",
        texto=corpo[:LIMITE_TEXTO] or None, pesquisavel=bool(corpo), conferido=True, enviado_por_id=usuario.id,
    )
    for anterior in anteriores:
        tornar_obsoleto(anterior, agora)
    db.add(item)
    return item


def retirar_documento(db: Session, doc: Documento, agora: datetime, motivo: str) -> None:
    """Documento controlado cancelado: sai da lista mestra (fica obsoleto, com o motivo)."""
    item = db.scalar(select(ArquivoAcervo).where(ArquivoAcervo.documento_id == doc.id))
    if item is not None and item.situacao == SituacaoArquivo.VIGENTE:
        tornar_obsoleto(item, agora, f"Documento cancelado: {motivo}")


def busca_texto(busca: str) -> list:
    """Título, código, nome do arquivo, tipo, setor e o texto do arquivo (cada palavra precisa aparecer)."""
    condicoes = []
    for palavra in busca.split()[:8]:
        termo = f"%{palavra}%"
        condicoes.append(or_(ArquivoAcervo.titulo.ilike(termo), ArquivoAcervo.codigo.ilike(termo),
                             ArquivoAcervo.nome_original.ilike(termo), ArquivoAcervo.tipo.ilike(termo),
                             ArquivoAcervo.setor.ilike(termo), ArquivoAcervo.texto.ilike(termo)))
    return condicoes


def _sem_acento(texto: str) -> str:
    """Tira os acentos sem mudar o tamanho do texto (as posições do `trecho` continuam valendo)."""
    return "".join(unicodedata.normalize("NFKD", c)[0] if c.strip() else c for c in texto)


def trecho(texto: str | None, busca: str, largura: int = 90) -> str | None:
    """O pedaço do texto em volta da 1ª palavra buscada que aparece (sem diferença de acento e maiúsculas)."""
    if not texto or not busca.strip():
        return None
    plano = _sem_acento(texto).lower()
    for palavra in busca.split():
        pos = plano.find(_sem_acento(palavra).lower())
        if pos >= 0:
            inicio, fim = max(0, pos - largura), min(len(texto), pos + len(palavra) + largura)
            miolo = re.sub(r"\s+", " ", texto[inicio:fim]).strip()
            return ("…" if inicio else "") + miolo + ("…" if fim < len(texto) else "")
    return None


# ---------- importação de uma pasta (scripts/importar_acervo.py) ----------


@dataclass
class Relatorio:
    pastas_criadas: int = 0
    importados: int = 0
    copias: int = 0  # mesmo conteúdo de outro item (o disco guarda uma vez só)
    ja_no_acervo: int = 0  # mesmo arquivo na mesma pasta: importação repetida
    com_codigo: int = 0
    com_texto: int = 0
    com_revisao: int = 0
    bytes_novos: int = 0
    ignorados: list[str] = field(default_factory=list)
    erros: list[str] = field(default_factory=list)


def _ignorar(nome: str) -> bool:
    return nome.startswith("~$") or nome.lower() in IGNORADOS or nome.startswith(".")


def _sha256(caminho: Path) -> str:
    sha = hashlib.sha256()
    with caminho.open("rb") as f:
        while bloco := f.read(BLOCO):
            sha.update(bloco)
    return sha.hexdigest()


def importar_pasta(db: Session, raiz: Path, settings: Settings, usuario: Usuario, *, pasta_raiz: str | None,
                   aplicar: bool, agora: datetime, sem_setor: tuple[str, ...] = ("MODELOS", "INSTITUCIONAIS"),
                   aviso=print) -> Relatorio:
    """Traz a pasta inteira para o acervo, com as mesmas pastas e subpastas (dentro de `pasta_raiz`, se informada).

    Tipo = a pasta do 1º nível sem a numeração ("10-POP" -> "POP"); setor = a do 2º nível (menos ano e as categorias
    em `sem_setor`); título e código vêm do nome; versão e datas, do cabeçalho. Tudo entra "a conferir".
    Sem `aplicar`, só conta o que faria (nada é gravado). Cada arquivo é gravado na hora: repetir a importação continua
    de onde parou e não duplica (pula o mesmo arquivo na mesma pasta).
    """
    rel = Relatorio()
    raiz = raiz.resolve()
    vistos: set[str] = set()  # conteúdos já vistos nesta importação (na simulação nada vai para o banco)
    ids: dict[tuple[int | None, str], int] = {}
    falsos = iter(range(-1, -1_000_000, -1))  # na simulação, as pastas que seriam criadas ganham um id negativo

    def garantir_pasta(pai_id: int | None, nome: str) -> int:
        nome = nome.strip()[:80] or "Sem nome"
        chave = (pai_id, nome.lower())
        if chave not in ids:
            existente = pasta_filha(db, pai_id, nome) if pai_id is None or pai_id > 0 else None
            if existente is None:
                rel.pastas_criadas += 1
                if aplicar:
                    existente = PastaDocumento(nome=nome, pai_id=pai_id, ativo=True)
                    db.add(existente)
                    db.commit()
            ids[chave] = existente.id if existente is not None else next(falsos)
        return ids[chave]

    base = garantir_pasta(None, pasta_raiz) if pasta_raiz else None
    for pasta_atual, subpastas, arquivos in os.walk(raiz):
        subpastas.sort()
        partes = Path(pasta_atual).relative_to(raiz).parts
        pasta_id = base
        for parte in partes:
            pasta_id = garantir_pasta(pasta_id, parte)
        tipo = sem_numeracao(partes[0])[:60] if partes else None
        setor = None
        if len(partes) >= 2 and not RX_ANO.match(partes[1].strip()) and not any(
                s in partes[0].upper() for s in sem_setor):
            setor = sem_numeracao(partes[1])[:80]
        for nome in sorted(arquivos):
            if _ignorar(nome):
                continue  # travas do Word (~$…) e arquivos do sistema
            caminho = Path(pasta_atual) / nome
            relativo = "/".join((*partes, nome))
            if Path(nome).suffix.lower() not in settings.acervo_extensoes:
                rel.ignorados.append(f"{relativo} (tipo de arquivo não aceito)")
                continue
            try:
                resumo = _sha256(caminho)
                if pasta_id is not None and pasta_id > 0 and db.scalar(select(ArquivoAcervo.id).where(
                        ArquivoAcervo.hash_sha256 == resumo, ArquivoAcervo.pasta_id == pasta_id)):
                    rel.ja_no_acervo += 1
                    continue
                lido = ler_texto(caminho, settings.acervo_ocr)
                texto = lido.texto
                dados = ler_dados(nome, texto)
                ja_havia = resumo in vistos or db.scalar(
                    select(ArquivoAcervo.id).where(ArquivoAcervo.hash_sha256 == resumo)) is not None
                if aplicar:
                    with caminho.open("rb") as origem:
                        guardado = guardar(origem, nome, settings)
                    db.add(ArquivoAcervo(
                        titulo=dados.titulo, codigo=dados.codigo, tipo=tipo, setor=setor, versao=dados.versao,
                        emissao=dados.emissao, validade=dados.validade, situacao=SituacaoArquivo.VIGENTE,
                        pasta_id=pasta_id, caminho=guardado.caminho, nome_original=guardado.nome_original,
                        mime_type=guardado.mime_type, tamanho_bytes=guardado.tamanho_bytes,
                        hash_sha256=guardado.hash_sha256, texto=texto or None, pesquisavel=bool(texto), ocr=lido.ocr,
                        conferido=False, origem=relativo[:500], enviado_por_id=usuario.id,
                    ))
                    db.commit()
            except Exception as erro:  # noqa: BLE001 - um arquivo com problema não para a importação
                if aplicar:
                    db.rollback()
                rel.erros.append(f"{relativo}: {erro}")
                continue
            vistos.add(resumo)
            rel.importados += 1
            rel.copias += bool(ja_havia)
            rel.bytes_novos += 0 if ja_havia else caminho.stat().st_size
            rel.com_codigo += dados.codigo is not None
            rel.com_texto += bool(texto)
            rel.com_revisao += dados.validade is not None
            if rel.importados % 25 == 0:
                aviso(f"  … {rel.importados} arquivos")
    return rel
