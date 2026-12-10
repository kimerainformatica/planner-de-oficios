"""Documentos redigidos no app: numeração, travamento (hash), permissões, etapas, prazos e o PDF no modelo da unidade.

O PDF segue os modelos .docx da unidade (Ofício e Memorando modelo padrão), e os outros modelos da instituição
seguem o mesmo padrão, mudando só o cabeçalho (`EstruturaDocumento`), a numeração e o recuo:
- A4; margens de 3 cm nas laterais e 2,5 cm em cima e embaixo; timbrado no topo e marca-d'água em página inteira;
- cabeçalho do documento (número, data, destinatário/De-Para, assunto) e blocos de assinatura em Arial 12;
- corpo (vocativo, parágrafos e fecho) em Times New Roman 12, justificado, espaçamento 1,5, recuo na 1ª linha
  do modelo (1,75 cm no ofício, 1,25 cm no memorando);
- páginas numeradas a partir da 2ª;
- assinatura de quem elaborou, o "De acordo" de quem valida e a "Aprovação da Direção" (2.8; 2.9: um ou mais
  diretores, em todo documento), com espaço para assinar à mão e, se houver, o carimbo da assinatura eletrônica.

Assinatura eletrônica: cada documento escolhe (o modelo sugere) entre o app, com a senha, e o GOV.BR. No GOV.BR o PDF
da emissão fica guardado e o arquivo assinado que volta do portal é conferido (`assinatura_govbr.py`).
"""

import hashlib
import json
import re
import secrets
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from io import BytesIO
from pathlib import Path, PurePosixPath
from uuid import uuid4
from xml.sax.saxutils import escape

from fastapi import HTTPException, status
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)
from reportlab.platypus import Image as ImagemPdf
from reportlab.platypus.doctemplate import LayoutError
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, object_session

from app.config import Settings
from app.models import (
    TIPO_OFICIO,
    AlertaPrazo,
    AprovadorDocumento,
    AssinaturaDocumento,
    Documento,
    EstruturaDocumento,
    EtapaDocumento,
    FormaAssinatura,
    ImagemDocumento,
    Modulo,
    Oficio,
    PapelAssinatura,
    StatusDocumento,
    Usuario,
)
from app.services import hierarquia
from app.services import modelos_documento as modelos
from app.services.armazenamento import caminho_absoluto
from app.services.assinatura_govbr import AssinaturaLida, normalizar_nome

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
PARTES_TIMBRADO = ("cabecalho", "fundo")  # imagem do topo e marca-d'água de página inteira
EXTENSOES_TIMBRADO = (".png", ".jpg", ".jpeg")
ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I: o código pode ser digitado à mão


# ---------- regras ----------


def eh_admin(usuario: Usuario) -> bool:
    """Administrador do módulo Documentos (ou o MASTER): vê todos, cancela e cuida do timbrado."""
    return usuario.eh_admin_no(Modulo.DOCUMENTOS)


def aprova(doc: Documento, usuario: Usuario) -> bool:
    """O usuário é um dos diretores da Aprovação da Direção do documento."""
    return any(a.usuario_id == usuario.id for a in doc.aprovadores)


def pode_ver(doc: Documento, usuario: Usuario) -> bool:
    """Quem elaborou, quem assina (De acordo e Direção), quem chefia o setor de quem elaborou (supervisor para cima,
    services/hierarquia.py) e o administrador."""
    return (usuario.id in (doc.autor_id, doc.validador_id) or aprova(doc, usuario) or eh_admin(usuario)
            or hierarquia.ve_pessoa(usuario, doc.autor))


def aprovador_e(usuario_id: int):
    """Condição SQL: o usuário está na Aprovação da Direção do documento."""
    return exists().where(AprovadorDocumento.documento_id == Documento.id, AprovadorDocumento.usuario_id == usuario_id)


def filtro_visiveis(usuario: Usuario):
    """Os documentos que o usuário vê (o mesmo que `pode_ver`, para as consultas)."""
    if eh_admin(usuario):
        return Documento.id.is_not(None)
    return or_(Documento.autor_id == usuario.id, Documento.validador_id == usuario.id, aprovador_e(usuario.id),
               hierarquia.da_equipe(Documento.autor_id, usuario))


def pode_organizar(doc: Documento, usuario: Usuario) -> bool:
    """Pasta, prazo e conclusão: quem elaborou ou o administrador."""
    return doc.autor_id == usuario.id or eh_admin(usuario)


def buscar(db: Session, documento_id: int, usuario: Usuario) -> Documento:
    doc = db.get(Documento, documento_id)
    if doc is None or not pode_ver(doc, usuario):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não encontrado")
    return doc


def exigir_rascunho_do_autor(doc: Documento, usuario: Usuario) -> None:
    if doc.autor_id != usuario.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só quem elaborou pode alterar o rascunho")
    if doc.status != StatusDocumento.RASCUNHO:
        raise HTTPException(status.HTTP_409_CONFLICT, "O documento já foi emitido e não pode mais ser alterado")


# ---------- assinaturas: cada bloco do documento é uma vaga ----------


@dataclass(frozen=True)
class Vaga:
    """Um bloco de assinatura: quem elaborou, o De acordo ou um dos diretores da Aprovação da Direção."""

    papel: PapelAssinatura
    usuario_id: int | None
    nome: str
    cargo: str | None
    usuario: Usuario | None = field(default=None, compare=False, hash=False)

    @property
    def chave(self) -> tuple:
        # quem elaborou e o De acordo têm uma assinatura só; na Direção, uma por diretor
        return (self.papel, self.usuario_id if self.papel == PapelAssinatura.APROVADOR else None)


def _chave(a: AssinaturaDocumento) -> tuple:
    return (a.papel, a.usuario_id if a.papel == PapelAssinatura.APROVADOR else None)


def vagas(doc: Documento) -> list[Vaga]:
    """As assinaturas do documento, na ordem: quem elaborou, o De acordo e os diretores (que assinam por último)."""
    saida = [Vaga(PapelAssinatura.ELABORADOR, doc.autor_id, doc.elaborador_nome, doc.elaborador_cargo, doc.autor)]
    if doc.validador_nome:
        saida.append(Vaga(PapelAssinatura.VALIDADOR, doc.validador_id, doc.validador_nome, doc.validador_cargo,
                          doc.validador))
    saida += [Vaga(PapelAssinatura.APROVADOR, a.usuario_id, a.nome, a.cargo, a.usuario) for a in doc.aprovadores]
    return saida


def assinatura_da_vaga(doc: Documento, vaga: Vaga) -> AssinaturaDocumento | None:
    return next((a for a in doc.assinaturas if _chave(a) == vaga.chave), None)


def vagas_pendentes(doc: Documento) -> list[Vaga]:
    """As assinaturas que ainda faltam no documento emitido."""
    if doc.status != StatusDocumento.EMITIDO:
        return []
    feitas = {_chave(a) for a in doc.assinaturas}
    return [v for v in vagas(doc) if v.chave not in feitas]


def falta_antes_da_direcao(pendentes: list[Vaga]) -> bool:
    """A Direção assina por último: falta quem elaborou ou o De acordo."""
    return any(v.papel != PapelAssinatura.APROVADOR for v in pendentes)


def vaga_para_assinar(doc: Documento, usuario: Usuario) -> Vaga | None:
    """A assinatura que o usuário pode fazer agora neste documento (None se nenhuma). A Direção só depois dos outros."""
    pendentes = vagas_pendentes(doc)
    for vaga in pendentes:
        if vaga.usuario_id != usuario.id:
            continue
        if vaga.papel == PapelAssinatura.APROVADOR and falta_antes_da_direcao(pendentes):
            continue
        return vaga
    return None


def papel_para_assinar(doc: Documento, usuario: Usuario) -> PapelAssinatura | None:
    vaga = vaga_para_assinar(doc, usuario)
    return vaga.papel if vaga else None


def pode_enviar_assinado(doc: Documento, usuario: Usuario) -> bool:
    """Quem participa (ou o administrador) envia o PDF assinado; a pessoa conferida é a do certificado, não a que envia."""
    return doc.forma_assinatura == FormaAssinatura.GOVBR and pode_ver(doc, usuario) and bool(vagas_pendentes(doc))


def vaga_da_assinatura(doc: Documento, lida: AssinaturaLida) -> Vaga | None:
    """De quem é a assinatura do certificado: pelo CPF (se o certificado e o cadastro têm) ou pelo nome completo."""
    for vaga in vagas(doc):
        usuario = vaga.usuario
        if usuario is not None and usuario.cpf and lida.cpf:
            if usuario.cpf == lida.cpf:
                return vaga
        elif normalizar_nome(vaga.nome) and normalizar_nome(vaga.nome) == normalizar_nome(lida.nome):
            return vaga
    return None


def etapa(doc: Documento) -> EtapaDocumento:
    if doc.status == StatusDocumento.RASCUNHO:
        return EtapaDocumento.RASCUNHO
    if doc.status == StatusDocumento.CANCELADO:
        return EtapaDocumento.CANCELADO
    if doc.concluido_em is not None:
        return EtapaDocumento.CONCLUIDO
    return EtapaDocumento.AGUARDANDO if vagas_pendentes(doc) else EtapaDocumento.ASSINADO


def em_aberto(doc: Documento) -> bool:
    """O prazo conta enquanto o documento não for concluído nem cancelado (o rascunho também conta)."""
    return doc.status != StatusDocumento.CANCELADO and doc.concluido_em is None


def dias_para_o_prazo(doc: Documento, hoje: date) -> int | None:
    """Dias até o prazo (negativo: atrasado), só para o documento em aberto."""
    return (doc.prazo - hoje).days if doc.prazo is not None and em_aberto(doc) else None


def alerta_prazo(doc: Documento, hoje: date, dias_atencao: int) -> AlertaPrazo | None:
    falta = dias_para_o_prazo(doc, hoje)
    if falta is None:
        return None
    if falta < 0:
        return AlertaPrazo.ATRASADO
    return AlertaPrazo.ATENCAO if falta <= dias_atencao else AlertaPrazo.EM_DIA


def formato_de(doc: Documento) -> dict:
    """O formato que vale para o documento: o copiado na emissão ou, no rascunho, o do modelo hoje."""
    return doc.formato if doc.formato else modelos.formato(doc.modelo)


def estrutura_de(doc: Documento) -> EstruturaDocumento:
    return EstruturaDocumento(formato_de(doc)["estrutura"])


def pendencias_para_emitir(doc: Documento) -> list[str]:
    faltas = []
    estrutura = estrutura_de(doc)
    if estrutura == EstruturaDocumento.CONTROLADO:
        controle = doc.controle or {}
        if not doc.assunto.strip():
            faltas.append("o título do documento")
        if not doc.corpo.strip():
            faltas.append("o texto")
        for campo, nome in (("codigo", "o código do documento"), ("versao", "a versão"),
                            ("validade", "a data da próxima revisão"), ("alteracao", "o que muda nesta versão")):
            if not str(controle.get(campo) or "").strip():
                faltas.append(nome)
        if not (doc.elaborador_cargo or "").strip():
            faltas.append("o cargo de quem elaborou")
        if doc.validador_nome and not (doc.validador_cargo or "").strip():
            faltas.append("o cargo de quem revisa")
        return faltas + pendencias_direcao(doc)
    if not doc.assunto.strip():
        faltas.append("o assunto")
    if not doc.corpo.strip():
        faltas.append("o texto")
    if estrutura == EstruturaDocumento.EXTERNO and not (doc.dest_nome or "").strip():
        faltas.append("o nome do destinatário")
    if doc.tipo == TIPO_OFICIO and doc.registrar_no_planner and not doc.oficio_tipo:
        faltas.append("o tipo de ofício (para o cadastro nos Ofícios)")
    if estrutura == EstruturaDocumento.INTERNO:
        if not (doc.de or "").strip():
            faltas.append("o setor de origem (De)")
        if not (doc.para or "").strip():
            faltas.append("o setor de destino (Para)")
    if not (doc.elaborador_cargo or "").strip():
        faltas.append("o cargo de quem elaborou")
    if doc.validador_nome and not (doc.validador_cargo or "").strip():
        faltas.append('o cargo de quem dá o "De acordo"')
    return faltas + pendencias_hierarquia(doc) + pendencias_direcao(doc)


# ---------- hierarquia: De acordo do chefe e assinatura do diretor (services/hierarquia.py) ----------


@dataclass
class Exigencias:
    """O que a hierarquia pede para o documento sair."""

    de_acordo: bool = False  # o De acordo de quem está acima do autor
    superiores: list[Usuario] = field(default_factory=list)  # o chefe imediato primeiro
    diretor: bool = False  # a Aprovação da Direção (2.9: todo documento, se houver diretor)
    diretores: list[Usuario] = field(default_factory=list)


def exigencias(doc: Documento) -> Exigencias:
    """Memorando interno e ofício externo: o De acordo de quem está acima do autor (supervisor ou coordenador, se
    houver). Todo documento (2.9): a aprovação de um ou mais diretores, quaisquer, que assinam por último. Só fica
    dispensada se não houver nenhum diretor cadastrado no módulo Documentos além do autor."""
    db = object_session(doc)
    if db is None or doc.autor is None:
        return Exigencias()
    saida = Exigencias()
    if estrutura_de(doc) in (EstruturaDocumento.EXTERNO, EstruturaDocumento.INTERNO):
        saida.superiores = hierarquia.superiores(db, doc.autor, hierarquia.carregar_arvore(db))
        saida.de_acordo = bool(saida.superiores)
    saida.diretores = hierarquia.diretores_para(db, doc.autor)
    saida.diretor = bool(saida.diretores)
    return saida


def pendencias_hierarquia(doc: Documento) -> list[str]:
    e = exigencias(doc)
    faltas = []
    if e.de_acordo:
        if not doc.validador_nome or doc.validador_id is None:
            faltas.append(f'o "De acordo" do seu chefe imediato ({e.superiores[0].nome})')
        elif doc.validador_id not in {p.id for p in e.superiores}:
            faltas.append(f'o "De acordo" de quem está acima de você no setor (como {e.superiores[0].nome})')
    return faltas


def pendencias_direcao(doc: Documento) -> list[str]:
    """A Aprovação da Direção: ao menos um diretor (se houver), todos ainda diretores e com o cargo no bloco."""
    e = exigencias(doc)
    faltas = []
    validos = {p.id for p in e.diretores}
    if e.diretor and not doc.aprovadores:
        faltas.append("ao menos um diretor na Aprovação da Direção")
    for a in doc.aprovadores:
        if a.usuario_id not in validos:
            faltas.append(f"trocar {a.nome} na Aprovação da Direção (não é mais um diretor ativo)")
        elif not (a.cargo or "").strip():
            faltas.append(f"o cargo de {a.nome} na Aprovação da Direção")
    return faltas


def _numero_inicial(texto: str) -> int | None:
    m = re.match(r"\s*0*(\d{1,6})", texto or "")
    return int(m.group(1)) if m else None


def proximo_numero(db: Session, tipo: str, autor_id: int, ano: int) -> int:
    """Sequência por autor, modelo e ano. O ofício continua a numeração que o autor já usa no Planner."""
    maior = db.scalar(select(func.max(Documento.numero)).where(
        Documento.tipo == tipo, Documento.autor_id == autor_id, Documento.ano == ano)) or 0
    if tipo == TIPO_OFICIO:
        for numero in db.scalars(select(Oficio.numero).where(Oficio.dono_id == autor_id, Oficio.ano == ano)):
            maior = max(maior, _numero_inicial(numero) or 0)
    return maior + 1


def novo_codigo(db: Session) -> str:
    while True:
        bruto = "".join(secrets.choice(ALFABETO) for _ in range(8))
        codigo = f"{bruto[:4]}-{bruto[4:]}"
        if db.scalar(select(Documento.id).where(Documento.codigo == codigo)) is None:
            return codigo


def normalizar_codigo(codigo: str) -> str:
    bruto = re.sub(r"[^A-Za-z0-9]", "", codigo).upper()
    return f"{bruto[:4]}-{bruto[4:]}" if len(bruto) == 8 else bruto


def conteudo(doc: Documento) -> dict:
    """O que o documento diz. O hash disso fica gravado na emissão e é conferido na verificação."""
    campos = ["numero", "ano", "assunto", "vocativo", "corpo", "fecho", "dest_tratamento", "dest_nome", "dest_cargo",
              "dest_endereco", "de", "para", "elaborador_nome", "elaborador_cargo", "elaborador_ident",
              "validador_nome", "validador_cargo", "validador_ident"]
    valores = {c: getattr(doc, c) for c in campos}
    direcao = [(a.nome, a.cargo, a.ident) for a in doc.aprovadores]
    if len(direcao) == 1:  # um diretor: os mesmos campos da 2.8 (o hash dos emitidos antes continua o mesmo)
        valores.update(zip(("aprovador_nome", "aprovador_cargo", "aprovador_ident"), direcao[0], strict=True))
    elif direcao:  # só com a Direção: os documentos emitidos sem ela mantêm o hash
        valores["aprovadores"] = [list(d) for d in direcao]
    valores["tipo"] = doc.tipo
    valores["data_documento"] = doc.data_documento.isoformat() if doc.data_documento else None
    if doc.controle:  # só no controlado: o hash dos documentos emitidos antes da 2.5 continua o mesmo
        valores["controle"] = doc.controle
        figuras = imagens_do_texto(doc)
        if figuras:  # a figura faz parte do que o documento diz: entra pelo SHA-256 do arquivo
            valores["imagens"] = {str(i): (f.hash_sha256 if f else None) for i, f in figuras.items()}
    return valores


RX_IMAGEM = re.compile(r"^\[imagem\s+(\d{1,9})(?:\s*[:|]\s*(.*?))?\s*\]$", re.I)


def ids_imagens(corpo: str | None) -> list[int]:
    """As imagens que o texto usa ("[imagem 12]" ou "[imagem 12: legenda]", cada uma numa linha)."""
    vistos: list[int] = []
    for linha in (corpo or "").splitlines():
        achado = RX_IMAGEM.match(linha.strip())
        if achado and int(achado.group(1)) not in vistos:
            vistos.append(int(achado.group(1)))
    return vistos


def imagens_do_texto(doc: Documento) -> dict[int, ImagemDocumento | None]:
    """As imagens do texto (None: a imagem não existe). Sem sessão (a prévia do modelo), nenhuma."""
    ids = ids_imagens(doc.corpo)
    sessao = object_session(doc)
    if not ids or sessao is None:
        return {}
    achadas = {i.id: i for i in sessao.scalars(select(ImagemDocumento).where(ImagemDocumento.id.in_(ids)))}
    return {i: achadas.get(i) for i in ids}


def calcular_hash(doc: Documento) -> str:
    texto = json.dumps(conteudo(doc), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


# ---------- imagens do texto ----------

LIMITE_IMAGEM_MB = 15
MAIOR_LADO_IMAGEM = 4000  # px: maior que isso é reduzida (o PDF não precisa de mais)


def guardar_imagem(db: Session, dados: bytes, usuario: Usuario | None, settings: Settings) -> ImagemDocumento:
    """Guarda a imagem (PNG ou JPEG; os outros formatos viram PNG) pelo SHA-256: a mesma imagem é guardada uma vez só.
    A linha "[imagem N]" do texto do documento mostra a imagem N."""
    from PIL import Image, UnidentifiedImageError

    if len(dados) > LIMITE_IMAGEM_MB * 1024 * 1024:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"Imagem maior que {LIMITE_IMAGEM_MB} MB")
    try:
        with Image.open(BytesIO(dados)) as imagem:
            imagem.load()
            formato = imagem.format
            if formato not in ("PNG", "JPEG") or max(imagem.size) > MAIOR_LADO_IMAGEM:
                if max(imagem.size) > MAIOR_LADO_IMAGEM:
                    imagem.thumbnail((MAIOR_LADO_IMAGEM, MAIOR_LADO_IMAGEM))
                saida = BytesIO()
                if formato == "JPEG":
                    imagem.convert("RGB").save(saida, "JPEG", quality=88)
                else:
                    formato = "PNG"
                    (imagem if imagem.mode in ("RGB", "RGBA", "L", "LA", "P") else imagem.convert("RGBA")).save(
                        saida, "PNG", optimize=True)
                dados = saida.getvalue()
            largura, altura = imagem.size
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Envie uma imagem PNG ou JPG") from None
    resumo = hashlib.sha256(dados).hexdigest()
    existente = db.scalar(select(ImagemDocumento).where(ImagemDocumento.hash_sha256 == resumo))
    if existente is not None:
        return existente
    extensao = ".jpg" if formato == "JPEG" else ".png"
    relativo = str(PurePosixPath("documentos", "imagens", resumo[:2], f"{resumo}{extensao}"))
    destino = caminho_absoluto(relativo, settings)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.is_file():
        destino.write_bytes(dados)
    imagem = ImagemDocumento(caminho=relativo, hash_sha256=resumo, mime_type=f"image/{'jpeg' if extensao == '.jpg' else 'png'}",
                             largura_px=largura, altura_px=altura, tamanho_bytes=len(dados),
                             enviado_por_id=usuario.id if usuario is not None else None)
    db.add(imagem)
    db.flush()
    return imagem


# ---------- arquivos guardados (GOV.BR) ----------


def guardar_pdf(conteudo: bytes, ano: int, settings: Settings) -> tuple[str, str]:
    """Grava um PDF novo (os anteriores nunca são trocados) e devolve o caminho relativo e o SHA-256."""
    relativo = str(PurePosixPath("documentos", str(ano), f"{uuid4().hex}.pdf"))
    destino = caminho_absoluto(relativo, settings)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(conteudo)
    return relativo, hashlib.sha256(conteudo).hexdigest()


def _ler_guardado(relativo: str, esperado: str | None, settings: Settings) -> bytes | None:
    """O arquivo guardado, ou None se ele sumiu ou não é mais o mesmo."""
    caminho = caminho_absoluto(relativo, settings)
    if not caminho.is_file():
        return None
    conteudo = caminho.read_bytes()
    return conteudo if hashlib.sha256(conteudo).hexdigest() == esperado else None


def arquivo_vigente(doc: Documento, settings: Settings) -> bytes | None:
    """A última versão assinada ou, sem assinatura, o PDF da emissão (None se o documento não guarda arquivo)."""
    if doc.arquivo_assinado:
        conteudo = _ler_guardado(doc.arquivo_assinado, doc.arquivo_assinado_hash, settings)
    elif doc.arquivo_original:
        conteudo = _ler_guardado(doc.arquivo_original, doc.arquivo_original_hash, settings)
    else:
        return None
    if conteudo is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "O arquivo guardado deste documento sumiu ou foi alterado. "
                                                      "Avise o administrador para recuperar do backup.")
    return conteudo


def arquivos_integros(doc: Documento, settings: Settings) -> bool:
    return all(
        _ler_guardado(relativo, esperado, settings) is not None
        for relativo, esperado in ((doc.arquivo_original, doc.arquivo_original_hash),
                                   (doc.arquivo_assinado, doc.arquivo_assinado_hash)) if relativo
    )


def pdf_atual(doc: Documento, settings: Settings, hoje: date, url_verificacao: str | None = None) -> bytes:
    """O PDF que vale: o guardado (GOV.BR) ou o gerado na hora. O cancelado sai sempre marcado."""
    if doc.status == StatusDocumento.EMITIDO:
        guardado = arquivo_vigente(doc, settings)
        if guardado is not None:
            return guardado
    return gerar_pdf(doc, settings, hoje, url_verificacao)


# ---------- datas ----------


def data_por_extenso(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def local_e_data(estrutura: EstruturaDocumento, d: date, settings: Settings) -> str:
    """Externo (ofício): "São Luís, 20 de novembro de 2026." Interno (memorando): "São Luís - MA, 20 de novembro de
    2026". Simples (declaração…): "São Luís - MA, 20 de novembro de 2026."."""
    cidade, uf = settings.documentos_cidade.strip(), settings.documentos_uf.strip()
    if estrutura == EstruturaDocumento.EXTERNO:
        return f"{cidade}, {data_por_extenso(d)}." if cidade else f"{data_por_extenso(d)}."
    local = f"{cidade} - {uf}" if cidade and uf else cidade
    texto = f"{local}, {data_por_extenso(d)}" if local else data_por_extenso(d)
    return f"{texto}." if estrutura == EstruturaDocumento.SIMPLES else texto


# ---------- timbrado ----------


def pasta_timbrado(settings: Settings) -> Path:
    return settings.storage_dir / "timbrado"


def arquivo_timbrado(settings: Settings, parte: str) -> Path | None:
    for ext in EXTENSOES_TIMBRADO:
        caminho = pasta_timbrado(settings) / f"{parte}{ext}"
        if caminho.is_file():
            return caminho
    return None


# ---------- PDF ----------


@lru_cache
def fontes_pdf() -> dict[str, str]:
    """Arial e Times New Roman do sistema; sem elas, as equivalentes embutidas do PDF (Helvetica e Times)."""
    pastas = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/msttcorefonts"),
              Path("/usr/share/fonts/truetype/ms-fonts")]
    nomes = {"arial": ("arial.ttf", "arialbd.ttf"), "times": ("times.ttf", "timesbd.ttf")}
    fontes = {"arial": "Helvetica", "arial-b": "Helvetica-Bold", "times": "Times-Roman", "times-b": "Times-Bold"}
    for familia, (normal, negrito) in nomes.items():
        for pasta in pastas:
            n, b = pasta / normal, pasta / negrito
            if not (n.is_file() and b.is_file()):
                n, b = pasta / normal.capitalize(), pasta / negrito.capitalize()
            if n.is_file() and b.is_file():
                rotulo = "Arial" if familia == "arial" else "TimesNewRoman"
                pdfmetrics.registerFont(TTFont(rotulo, str(n)))
                pdfmetrics.registerFont(TTFont(f"{rotulo}-Bold", str(b)))
                pdfmetrics.registerFontFamily(rotulo, normal=rotulo, bold=f"{rotulo}-Bold", italic=rotulo,
                                              boldItalic=f"{rotulo}-Bold")
                fontes[familia], fontes[f"{familia}-b"] = rotulo, f"{rotulo}-Bold"
                break
    return fontes


def _t(texto: str | None) -> str:
    return escape(texto or "")


L, A = A4
MARGEM_LAT, MARGEM_INF = 3 * cm, 2.5 * cm


class _Estilos:
    def __init__(self, recuo_cm: float):
        f = fontes_pdf()
        self.simples = ParagraphStyle("simples", fontName=f["arial"], fontSize=12, leading=14)
        self.cab = ParagraphStyle("cab", parent=self.simples, leading=18, alignment=TA_JUSTIFY)  # 1,5
        self.direita = ParagraphStyle("direita", parent=self.simples, alignment=TA_RIGHT)
        self.centro = ParagraphStyle("centro", parent=self.simples, alignment=TA_CENTER)
        self.centro_neg = ParagraphStyle("centro_neg", parent=self.centro, fontName=f["arial-b"])
        self.titulo = ParagraphStyle("titulo", parent=self.centro_neg, leading=18)
        self.corpo = ParagraphStyle("corpo", fontName=f["times"], fontSize=12, leading=18, alignment=TA_JUSTIFY)
        self.fecho = ParagraphStyle("fecho", parent=self.corpo, alignment=TA_LEFT)
        self.paragrafo = ParagraphStyle("paragrafo", parent=self.corpo, firstLineIndent=recuo_cm * cm)
        self.secao = ParagraphStyle("secao", parent=self.corpo, fontName=f["times-b"], alignment=TA_LEFT)
        self.item = ParagraphStyle("item", parent=self.corpo, leftIndent=recuo_cm * cm + 0.5 * cm,
                                   bulletIndent=recuo_cm * cm)
        self.carimbo = ParagraphStyle("carimbo", fontName=f["arial"], fontSize=7.5, leading=9.5, alignment=TA_CENTER,
                                      textColor=colors.HexColor("#0f5f57"))
        # documento controlado: capa, títulos das seções, sumário, tabelas e o cabeçalho de controle
        self.capa_tipo = ParagraphStyle("capa_tipo", fontName=f["arial-b"], fontSize=18, leading=24, alignment=TA_CENTER)
        self.capa_titulo = ParagraphStyle("capa_titulo", fontName=f["arial-b"], fontSize=14, leading=19,
                                          alignment=TA_CENTER)
        self.capa_rotulo = ParagraphStyle("capa_rotulo", fontName=f["arial-b"], fontSize=10, leading=13,
                                          alignment=TA_CENTER)
        self.capa_linha = ParagraphStyle("capa_linha", fontName=f["arial"], fontSize=9, leading=11, alignment=TA_CENTER)
        self.capa_nome = ParagraphStyle("capa_nome", parent=self.capa_rotulo, leading=12)
        self.capa_cargo = ParagraphStyle("capa_cargo", parent=self.capa_linha)
        self.secao_ctrl = ParagraphStyle("secao_ctrl", fontName=f["arial-b"], fontSize=12, leading=18, spaceBefore=8,
                                         spaceAfter=4)
        self.subsecao_ctrl = ParagraphStyle("subsecao_ctrl", fontName=f["arial-b"], fontSize=11, leading=16,
                                            spaceBefore=6, spaceAfter=2)
        self.titulo_form = ParagraphStyle("titulo_form", fontName=f["arial-b"], fontSize=12, leading=16,
                                          alignment=TA_CENTER, spaceAfter=8)
        # itens com rótulo ("1.", "a)") e o 2º nível da lista ("  - " no texto)
        self.item_rotulo = ParagraphStyle("item_rotulo", parent=self.corpo, leftIndent=recuo_cm * cm + 0.8 * cm,
                                          bulletIndent=recuo_cm * cm, bulletFontName=f["times"], bulletFontSize=12)
        self.item2 = ParagraphStyle("item2", parent=self.corpo, leftIndent=recuo_cm * cm + 1.3 * cm,
                                    bulletIndent=recuo_cm * cm + 0.8 * cm)
        self.legenda = ParagraphStyle("legenda", fontName=f["arial"], fontSize=9, leading=11, alignment=TA_CENTER,
                                      textColor=colors.HexColor("#444444"), spaceAfter=6)
        self.sumario = ParagraphStyle("sumario", fontName=f["arial"], fontSize=11, leading=15)
        self.sumario_pag = ParagraphStyle("sumario_pag", parent=self.sumario, alignment=TA_RIGHT)
        self.tabela = ParagraphStyle("tabela", fontName=f["arial"], fontSize=8.5, leading=10.5)
        self.tabela_neg = ParagraphStyle("tabela_neg", parent=self.tabela, fontName=f["arial-b"])
        self.controle = ParagraphStyle("controle", fontName=f["arial"], fontSize=7.5, leading=9)
        self.controle_neg = ParagraphStyle("controle_neg", parent=self.controle, fontName=f["arial-b"], fontSize=8.5,
                                           leading=10)


def _bloco_assinatura(e: _Estilos, nome: str, cargo: str | None, ident: str | None, ident_rotulo: str,
                      assinatura, rotulo: str | None = None):
    """Espaço para assinar à mão; com assinatura eletrônica, o carimbo dela ocupa esse espaço."""
    bloco = []
    if rotulo:
        bloco.append(Paragraph(_t(rotulo), e.centro_neg))
    if assinatura is not None:
        texto = (f"Documento assinado eletronicamente por <b>{_t(assinatura.nome)}</b>"
                 f"{', ' + _t(assinatura.cargo) if assinatura.cargo else ''}, em "
                 f"{assinatura.assinado_em:%d/%m/%Y}, às {assinatura.assinado_em:%H:%M}.")
        carimbo = Table([[Paragraph(texto, e.carimbo)]], colWidths=[8.6 * cm], rowHeights=[1.05 * cm])
        carimbo.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#0f7c72")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2faf9")),
        ]))
        bloco += [Spacer(1, 0.2 * cm), carimbo, Spacer(1, 0.15 * cm)]
    else:
        bloco.append(Spacer(1, 1.4 * cm))
    bloco += [Paragraph("_" * 38, e.centro), Paragraph(_t(nome), e.centro_neg)]
    if cargo:
        bloco.append(Paragraph(_t(cargo), e.centro))
    if ident:
        bloco.append(Paragraph(_t(f"{ident_rotulo} {ident}".strip()), e.centro))
    return KeepTogether(bloco)


def _corpo(e: _Estilos, corpo: str, marcacao: bool) -> list:
    """Cada linha é um parágrafo. Com marcação, "# " abre um título de seção e "- " um item de lista."""
    h: list = []
    for linha in corpo.splitlines():
        texto = linha.strip()
        if not texto:
            continue
        if marcacao and texto.startswith("# ") and texto[2:].strip():
            h += [Spacer(1, 6), Paragraph(_t(texto[2:].strip()), e.secao)]
        elif marcacao and texto[:2] in ("- ", "• ") and texto[2:].strip():
            h.append(Paragraph(_t(texto[2:].strip()), e.item, bulletText="•"))
        else:
            h.append(Paragraph(_t(texto), e.paragrafo))
    return h


# ---------- documento controlado (POP, protocolo, política, regimento, manual…) ----------

# Seções que saem sem número, como nos modelos da Qualidade (comparadas sem acento e em maiúsculas)
SEM_NUMERO = ("REFERENCIA", "ANEXO", "APENDICE", "SIGLAS", "GLOSSARIO")
CARIMBO = [("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#0f7c72")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
           ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2faf9"))]


def _maiusculo_sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).upper()


def _data_curta(valor) -> str:
    if not valor:
        return "—"
    d = date.fromisoformat(valor) if isinstance(valor, str) else valor
    return f"{d:%d/%m/%Y}"


class _Marca(Flowable):
    """Marca invisível junto do título da seção: anota a página em que ele saiu (o sumário usa na 2ª passada)."""

    def __init__(self, chave: str, paginas: dict):
        super().__init__()
        self.chave, self.paginas = chave, paginas

    def wrap(self, *_):
        return 0, 0

    def draw(self):
        self.paginas[self.chave] = self.canv.getPageNumber()


def aprovadores(texto: str | None) -> list[tuple[str, str]]:
    """"Nome | Cargo", uma pessoa por linha (no máximo 9)."""
    saida = []
    for linha in (texto or "").splitlines():
        if linha.strip():
            nome, _, cargo = linha.partition("|")
            saida.append((nome.strip(), cargo.strip()))
    return saida[:9]


def _bloco_capa(e: _Estilos, titulo: str, nome: str | None, cargo: str | None, assinatura, traco: int = 34) -> list:
    """Bloco da capa: espaço para assinar à mão e, com assinatura eletrônica, o carimbo dela (`traco`: o tamanho da
    linha de assinatura, menor nas colunas estreitas)."""
    bloco = [Paragraph(_t(titulo), e.capa_rotulo)] if titulo else []
    if assinatura is not None:
        texto = (f"Assinado eletronicamente por <b>{_t(assinatura.nome)}</b> em {assinatura.assinado_em:%d/%m/%Y}, "
                 f"às {assinatura.assinado_em:%H:%M}.")
        carimbo = Table([[Paragraph(texto, e.carimbo)]], colWidths=[6.4 * cm], rowHeights=[0.95 * cm])
        carimbo.setStyle(TableStyle(CARIMBO))
        bloco += [Spacer(1, 0.15 * cm), carimbo, Spacer(1, 0.1 * cm)]
    else:
        bloco.append(Spacer(1, 1.1 * cm))
    bloco += [Paragraph("_" * traco, e.capa_linha), Paragraph(_t(nome) or "&nbsp;", e.capa_nome)]
    if cargo:
        bloco.append(Paragraph(_t(cargo), e.capa_cargo))
    return bloco


RX_ITEM_ROTULO = re.compile(r"^((?:\d{1,2}|[a-zA-Z]|[ivxIVX]{2,5})[.)])\s+(\S.*)$")
RX_NEGRITO = re.compile(r"\*\*(.+?)\*\*")
RX_SEPARADOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?$")


def _rico(texto: str) -> str:
    """Texto para o Paragraph: escapado, com **negrito** e a quebra de linha <br> (das células de tabela)."""
    return RX_NEGRITO.sub(r"<b>\1</b>", _t(texto)).replace("&lt;br&gt;", "<br/>")


def _sem_numero_inicial(texto: str) -> str:
    return re.sub(r"^\d+(?:\.\d+)*\s*[-.)–]?\s+", "", texto) or texto


def ler_corpo_controlado(corpo: str | None, numerar: bool = True) -> tuple[list[tuple[str, str, int]], list]:
    """Divide o texto do controlado em partes:
    - "# OBJETIVO": seção ("1 OBJETIVO"; referências, anexos, apêndice, siglas e glossário saem sem número);
    - "## Definições": subseção ("1.1 Definições");
    - "- item", "  - subitem", "1. passo", "a) opção": itens de lista (o rótulo sai como foi escrito);
    - linhas seguidas que começam com "|": uma tabela ("| a | b |"; "|---|---|" separa o cabeçalho);
    - "[imagem 12]" ou "[imagem 12: legenda]": a imagem 12;
    - o resto: parágrafos, com **negrito**.
    `numerar` False (formulário): as seções saem sem número. Devolve as seções (para o sumário) e as partes."""
    partes, secoes = [], []
    secao = sub = 0
    numerada = False
    linhas = (corpo or "").splitlines()
    i = 0
    while i < len(linhas):
        bruta = linhas[i].rstrip()
        texto = bruta.strip()
        i += 1
        if not texto:
            continue
        if texto.startswith("|"):
            tabela = [texto]
            while i < len(linhas) and linhas[i].strip().startswith("|"):
                tabela.append(linhas[i].strip())
                i += 1
            partes.append(("tabela", tabela))
            continue
        if achado := RX_IMAGEM.match(texto):
            partes.append(("imagem", int(achado.group(1)), (achado.group(2) or "").strip()))
            continue
        if texto.startswith("## ") and texto[3:].strip():
            nome = _sem_numero_inicial(texto[3:].strip())
            if numerada:
                sub += 1
                nome = f"{secao}.{sub} {nome}"
            chave = f"s{len(secoes)}"
            secoes.append((chave, nome, 2))
            partes.append(("sub", chave, nome))
            continue
        if texto.startswith("# ") and texto[2:].strip():
            nome = _sem_numero_inicial(texto[2:].strip()).upper()
            numerada = numerar and not _maiusculo_sem_acento(nome).startswith(SEM_NUMERO)
            if numerada:
                secao, sub = secao + 1, 0
                nome = f"{secao} {nome}"
            chave = f"s{len(secoes)}"
            secoes.append((chave, nome, 1))
            partes.append(("secao", chave, nome))
            continue
        nivel = 2 if len(bruta) - len(bruta.lstrip()) >= 2 else 1
        if texto[:2] in ("- ", "• ") and texto[2:].strip():
            partes.append(("item", texto[2:].strip(), "•", nivel))
        elif achado := RX_ITEM_ROTULO.match(texto):
            partes.append(("item", achado.group(2), achado.group(1), nivel))
        else:
            partes.append(("par", texto))
    return secoes, partes


JUNTA_NO_MAXIMO = 6  # linhas de uma célula junta na vertical (mais que isso, a tabela não tem onde quebrar de página)


def _tabela(e: _Estilos, linhas: list[str], largura: float, juntar: bool = True) -> Table:
    """Linhas "| a | b |"; as que vêm antes de "|---|---|" são o cabeçalho (negrito, repetido em cada página).
    Célula "<" junta com a da esquerda e "^" com a de cima; a linha com menos células estica a última. `juntar`
    False: nenhuma célula junta (a última tentativa, quando a tabela não cabe na página de outro jeito)."""
    grade, cabecalho = [], 0
    for linha in linhas:
        if RX_SEPARADOR.match(linha):
            if len(grade) <= 3:  # o cabeçalho é o começo da tabela (mais que isso não cabe repetido nas páginas)
                cabecalho = len(grade)
            continue
        grade.append([c.strip() for c in linha.strip().strip("|").split("|")])
    grade = grade or [[""]]
    ncol = max(len(r) for r in grade)
    # células juntas: blocos retangulares (canto de cima à esquerda -> [última linha, última coluna])
    blocos: dict[tuple[int, int], list[int]] = {}
    dono: dict[tuple[int, int], tuple[int, int]] = {}
    dados = []
    for r, linha in enumerate(grade):
        celulas = list(linha) + ["<"] * (ncol - len(linha))  # a linha curta: a última célula estica
        if celulas[0] == "<":
            celulas[0] = ""
        if not juntar:
            celulas = ["" if c in ("<", "^") else c for c in celulas]
        j = 0
        while j < ncol:
            k = j
            while k + 1 < ncol and celulas[k + 1] == "<":
                k += 1
            canto = dono.get((r - 1, j)) if celulas[j] == "^" else None
            if (canto is not None and canto[1] == j and blocos[canto][1] == k
                    and r - canto[0] < JUNTA_NO_MAXIMO):
                blocos[canto][0] = r  # continua o bloco de cima (mesma largura)
            else:
                canto = (r, j)
                blocos[canto] = [r, k]
            for x in range(j, k + 1):
                dono[(r, x)] = canto
                if (r, x) != canto:
                    celulas[x] = ""
            if celulas[j] == "^":
                celulas[j] = ""
            j = k + 1
        dados.append(celulas)
    spans = [((c, r), (fim_c, fim_r)) for (r, c), (fim_r, fim_c) in blocos.items() if fim_r > r or fim_c > c]
    tamanho = 7.0 if ncol >= 9 else 7.8 if ncol >= 6 else 8.5
    normal = ParagraphStyle("tab", parent=e.tabela, fontSize=tamanho, leading=tamanho * 1.25)
    negrito = ParagraphStyle("tab_n", parent=normal, fontName=e.tabela_neg.fontName)
    # largura de cada coluna: pela palavra mais longa e pelo tamanho dos textos (com um mínimo)
    pesos = []
    for j in range(ncol):
        textos = [linha[j].replace("<br>", " ") for linha in dados if linha[j]]
        longa = max((len(p) for t in textos for p in t.split()), default=3)
        media = max((min(len(t), 60) for t in textos), default=3)
        pesos.append(max(longa * 1.1, media ** 0.85, 3.0))
    larguras = [largura * p / sum(pesos) for p in pesos]
    # cada coluna com ao menos a largura da sua palavra mais longa (senão a palavra quebra no meio: "Observ ação")
    minimos = []
    for j in range(ncol):
        palavras = [p for linha in dados for p in linha[j].replace("<br>", " ").replace("**", "").split()]
        maior = max(palavras, key=len, default="")
        minimos.append(min(pdfmetrics.stringWidth(maior, negrito.fontName, tamanho) + 7, largura / 3))
    if sum(minimos) > largura:
        minimos = [m * largura / sum(minimos) * 0.98 for m in minimos]
    for _ in range(4):
        falta = sum(max(0.0, m - w) for w, m in zip(larguras, minimos))
        folga = sum(max(0.0, w - m) for w, m in zip(larguras, minimos))
        if falta <= 0.01 or folga <= 0:
            break
        larguras = [m if w < m else w - falta * (w - m) / folga for w, m in zip(larguras, minimos)]
    # um fio abaixo da largura: o reportlab só quebra a tabela de página se ela couber (o arredondamento passava)
    larguras = [w * (largura - 0.5) / sum(larguras) for w in larguras]
    celulas = [[Paragraph(_rico(texto), negrito if r < cabecalho else normal) for texto in linha]
               for r, linha in enumerate(dados)]
    tabela = Table(celulas, colWidths=larguras, repeatRows=cabecalho, hAlign="CENTER")
    comandos = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#8a9a98")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if cabecalho:
        comandos.append(("BACKGROUND", (0, 0), (-1, cabecalho - 1), colors.HexColor("#eef3f2")))
    comandos += [("SPAN", a, b) for a, b in spans]
    tabela.setStyle(TableStyle(comandos))
    return tabela


def _figura(e: _Estilos, numero: int, legenda: str, figuras: dict, settings: Settings | None, largura: float,
            altura: float) -> list:
    """A imagem no tamanho natural (150 dpi), sem passar da largura do texto nem de 70% da altura da página."""
    imagem = figuras.get(numero)
    caminho = caminho_absoluto(imagem.caminho, settings) if imagem is not None and settings is not None else None
    if caminho is None or not caminho.is_file():
        return [Paragraph(f"[imagem {numero} não encontrada]", e.legenda)]
    w = imagem.largura_px / 150 * 2.54 * cm
    h = imagem.altura_px / 150 * 2.54 * cm
    fator = min(1.0, largura / w, altura * 0.7 / h)
    figura = ImagemPdf(str(caminho), width=w * fator, height=h * fator)
    figura.hAlign = "CENTER"
    bloco = [Spacer(1, 4), figura]
    bloco.append(Paragraph(_rico(legenda), e.legenda) if legenda else Spacer(1, 6))
    return [KeepTogether(bloco)]


def _corpo_controlado(e: _Estilos, corpo: str, paginas: dict, largura: float = 15 * cm, altura: float = 18 * cm,
                      numerar: bool = True, figuras: dict | None = None, settings: Settings | None = None,
                      juntar: bool = True) -> tuple[list[tuple[str, str, int]], list]:
    """O texto do controlado (ver `ler_corpo_controlado`). O título da seção vai junto com o primeiro parágrafo
    dela, para não ficar sozinho no pé da página."""
    secoes, partes = ler_corpo_controlado(corpo, numerar)

    def fluxo(parte) -> list:
        if parte[0] == "item":
            _, texto, rotulo, nivel = parte
            if nivel == 2:
                return [Paragraph(_rico(texto), e.item2, bulletText="–" if rotulo == "•" else rotulo)]
            return [Paragraph(_rico(texto), e.item if rotulo == "•" else e.item_rotulo, bulletText=rotulo)]
        if parte[0] == "tabela":
            return [Spacer(1, 4), _tabela(e, parte[1], largura, juntar), Spacer(1, 6)]
        if parte[0] == "imagem":
            return _figura(e, parte[1], parte[2], figuras or {}, settings, largura, altura)
        return [Paragraph(_rico(parte[1]), e.paragrafo)]

    h, i = [], 0
    while i < len(partes):
        tipo = partes[i][0]
        if tipo in ("secao", "sub"):
            _, chave, nome = partes[i]
            grupo = [_Marca(chave, paginas), Paragraph(_t(nome), e.secao_ctrl if tipo == "secao" else e.subsecao_ctrl)]
            if i + 1 < len(partes) and partes[i + 1][0] in ("par", "item"):
                grupo += fluxo(partes[i + 1])
                i += 1
            h.append(KeepTogether(grupo))
        else:
            h += fluxo(partes[i])
        i += 1
    return secoes, h


def _local(settings: Settings) -> str:
    cidade, uf = settings.documentos_cidade.strip(), settings.documentos_uf.strip()
    return f"{cidade} - {uf}" if cidade and uf else cidade


def _historia_controlado(doc: Documento, settings: Settings, hoje: date, paginas: dict,
                         largura: float = L - 2 * MARGEM_LAT, altura: float = A - 9.5 * cm, juntar: bool = True) -> list:
    """Capa (tipo, título, elaboração, revisão e aprovação), sumário, seções numeradas e histórico de revisões, como
    nos modelos da Qualidade. O modelo sem capa (formulário: checklist, ficha, matriz…) sai só com o título e o texto.
    O cabeçalho de controle é desenhado em todas as páginas (`_desenhar_pagina`). `largura` e `altura`: as do texto
    (a página deitada é mais larga)."""
    f = formato_de(doc)
    e = _Estilos(float(f["recuo_cm"]))
    c = doc.controle or {}
    figuras = imagens_do_texto(doc)
    if f.get("capa", True) is False:
        _, corpo = _corpo_controlado(e, doc.corpo, paginas, largura, altura, numerar=False, figuras=figuras,
                                     settings=settings, juntar=juntar)
        return [Paragraph(_t((doc.assunto or "Título do documento").upper()), e.titulo_form), *corpo]
    feitas = {a.papel: a for a in doc.assinaturas}
    data = doc.data_documento or hoje
    rotulo = (f.get("rotulo_tipo") or f["nome"]).upper()
    h: list = [Spacer(1, 1.0 * cm), Paragraph(_t(rotulo), e.capa_tipo), Spacer(1, 0.5 * cm),
               Paragraph(_t((doc.assunto or "Título do documento").upper()), e.capa_titulo), Spacer(1, 1.4 * cm)]
    blocos = Table([[_bloco_capa(e, "ELABORAÇÃO", doc.elaborador_nome, doc.elaborador_cargo,
                                 feitas.get(PapelAssinatura.ELABORADOR)),
                     _bloco_capa(e, "REVISÃO", doc.validador_nome, doc.validador_cargo,
                                 feitas.get(PapelAssinatura.VALIDADOR))]], colWidths=[largura / 2] * 2)
    blocos.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    h.append(blocos)
    if doc.aprovadores:  # 2.9: os diretores da Aprovação da Direção, com a assinatura de cada um
        pessoas = [(a.nome, a.cargo, assinatura_da_vaga(doc, Vaga(PapelAssinatura.APROVADOR, a.usuario_id, a.nome,
                                                                  a.cargo)))
                   for a in doc.aprovadores]
    else:  # o documento pode ter os seus
        pessoas = [(nome, cargo, None) for nome, cargo in aprovadores(c.get("aprovadores") or f.get("aprovadores"))]
    if pessoas:
        por_linha = min(3, len(pessoas))
        traco = {1: 34, 2: 30}.get(por_linha, 22)
        linhas = [[_bloco_capa(e, "", nome, cargo, assinou, traco) for nome, cargo, assinou in pessoas[i:i + por_linha]]
                  for i in range(0, len(pessoas), por_linha)]
        for linha in linhas:
            linha += [""] * (por_linha - len(linha))
        tabela = Table(linhas, colWidths=[largura / por_linha] * por_linha)
        tabela.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        h += [Spacer(1, 0.8 * cm), Paragraph("APROVAÇÃO", e.capa_rotulo), tabela]
    h.append(Spacer(1, 1.2 * cm))
    if (c.get("distribuido_para") or "").strip():
        h.append(Paragraph(f"Distribuído para: {_t(c['distribuido_para'])}", e.centro))
    if _local(settings):
        h.append(Paragraph(_t(_local(settings)), e.centro))
    h += [Paragraph(str(data.year), e.centro), PageBreak()]

    secoes, corpo = _corpo_controlado(e, doc.corpo, paginas, largura, altura, figuras=figuras, settings=settings,
                                      juntar=juntar)
    if secoes:
        entradas = [*secoes, ("historico", "HISTÓRICO DE REVISÕES", 1)]
        sumario = Table([[Paragraph(("&nbsp;" * 5 if nivel == 2 else "") + _t(nome), e.sumario),
                          Paragraph(str(paginas.get(chave, "")), e.sumario_pag)]
                         for chave, nome, nivel in entradas], colWidths=[largura - 1.5 * cm, 1.5 * cm])
        sumario.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#c8c8c8")),
                                     ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                                     ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        h += [Paragraph("SUMÁRIO", e.titulo), Spacer(1, 12), sumario, PageBreak()]
    h += corpo

    linhas = [[Paragraph(t, e.tabela_neg) for t in ("DATA", "REVISOR", "VERSÃO", "ITEM ALTERADO",
                                                   "DESCRIÇÃO DA ALTERAÇÃO")]]
    for r in c.get("historico") or []:
        linhas.append([Paragraph(_t(v), e.tabela) for v in (_data_curta(r.get("data")), r.get("revisor"),
                                                             r.get("versao"), r.get("item"), r.get("descricao"))])
    revisor = doc.validador_nome or doc.elaborador_nome
    linhas.append([Paragraph(_t(v), e.tabela) for v in (_data_curta(doc.data_documento), revisor, c.get("versao"),
                                                         c.get("item_alterado") or "—", c.get("alteracao"))])
    historico = Table(linhas, colWidths=[2.1 * cm, 3.4 * cm, 1.9 * cm, 2.9 * cm, largura - 10.3 * cm], repeatRows=1)
    historico.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#8a9a98")),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f2")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    h += [KeepTogether([_Marca("historico", paginas), Spacer(1, 10),
                        Paragraph("HISTÓRICO DE REVISÕES", e.secao_ctrl), historico])]
    return h


def _cabecalho_controle(doc: Documento, f: dict, pagina: int, total: int | None, e: _Estilos,
                        largura: float = 15 * cm) -> Table:
    """Tipo, código, título, versão, página, emissão e próxima revisão (o cabeçalho dos modelos da Qualidade)."""
    c = doc.controle or {}
    pag = f"Página {pagina} de {total}" if total else f"Página {pagina}"
    linhas = [
        [Paragraph("Tipo de documento", e.controle), Paragraph(_t(f["nome"].upper()), e.controle_neg),
         Paragraph(f"Código: <b>{_t(c.get('codigo') or '—')}</b>", e.controle)],
        [Paragraph("Título do documento", e.controle), Paragraph(_t(doc.assunto or "—"), e.controle_neg),
         Paragraph(f"Versão: <b>{_t(c.get('versao') or '—')}</b> · {pag}", e.controle)],
        ["", "", Paragraph(f"Emissão: <b>{_data_curta(doc.data_documento)}</b>", e.controle)],
        ["", "", Paragraph(f"Próxima revisão: <b>{_data_curta(c.get('validade'))}</b>", e.controle)],
    ]
    tabela = Table(linhas, colWidths=[largura * 3.0 / 15, largura * 7.4 / 15, largura * 4.6 / 15])
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#7a8a88")), ("SPAN", (0, 1), (0, 3)), ("SPAN", (1, 1), (1, 3)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef3f2")),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return tabela


def _historia(doc: Documento, settings: Settings, hoje: date) -> list:
    f = formato_de(doc)
    estrutura = EstruturaDocumento(f["estrutura"])
    if estrutura == EstruturaDocumento.CONTROLADO:
        return _historia_controlado(doc, settings, hoje, {})
    e = _Estilos(float(f["recuo_cm"]))
    externo = estrutura == EstruturaDocumento.EXTERNO
    data = doc.data_documento or hoje
    numero = doc.numero_formatado or f"___/{data.year}"
    quando = local_e_data(estrutura, data, settings)
    nome, data_no_topo = f["nome"], not f["data_no_fim"]
    h: list = []
    if externo:
        h += [Paragraph(f"{_t(nome)} nº {_t(numero)}", e.simples), Spacer(1, 14)]
        if data_no_topo:
            h += [Paragraph(_t(quando), e.direita), Spacer(1, 14)]
        if doc.dest_tratamento:
            h.append(Paragraph(_t(doc.dest_tratamento), e.simples))
        h.append(Paragraph(f"<b>{_t(doc.dest_nome)}</b>", e.simples))
        h += [Paragraph(_t(linha), e.simples) for linha in (doc.dest_cargo, doc.dest_endereco) if linha]
        h.append(Spacer(1, 14))
        if f["mostrar_assunto"]:
            h.append(Paragraph(f"Assunto: <b>{_t(doc.assunto)}</b>", e.cab))
        h.append(Spacer(1, 18))
    elif estrutura == EstruturaDocumento.INTERNO:
        largura = (L - 2 * MARGEM_LAT) / 2
        topo = Table([[Paragraph(f"<b>{_t(nome.upper())}</b>", e.simples),
                       Paragraph(f"<b>NÚMERO Nº: {_t(numero)}</b>", e.direita)]], colWidths=[largura, largura])
        topo.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        h += [topo, Spacer(1, 14)]
        h += [Paragraph(f"<b>{_t(quando)}</b>", e.direita), Spacer(1, 28)] if data_no_topo else [Spacer(1, 14)]
        h += [Paragraph(f"<b>De:</b> {_t(doc.de)}", e.cab), Paragraph(f"<b>Para:</b> {_t(doc.para)}", e.cab)]
        if f["mostrar_assunto"]:
            h.append(Paragraph(f"<b>Assunto:</b> {_t(doc.assunto)}", e.cab))
        h.append(Spacer(1, 18))
    else:  # simples: título centralizado, sem destinatário
        h += [Paragraph(f"{_t(nome.upper())} Nº {_t(numero)}", e.titulo), Spacer(1, 18)]
        if data_no_topo:
            h += [Paragraph(_t(quando), e.direita), Spacer(1, 18)]
        if f["mostrar_assunto"]:
            h += [Paragraph(f"<b>Assunto:</b> {_t(doc.assunto)}", e.cab), Spacer(1, 18)]
    if doc.vocativo.strip():
        h.append(Paragraph(_t(doc.vocativo), e.corpo))
        if not externo:
            h.append(Spacer(1, 18))
    h += _corpo(e, doc.corpo, bool(f.get("marcacao")))
    h.append(Spacer(1, 18 if externo else 28))
    if not data_no_topo:
        h += [Paragraph(_t(quando), e.direita), Spacer(1, 18)]
    if doc.fecho.strip():
        h += [Paragraph(_t(doc.fecho), e.fecho), Spacer(1, 0.6 * cm)]

    feitas = {a.papel: a for a in doc.assinaturas}
    rotulo_ident = f["rotulo_ident"]
    h.append(_bloco_assinatura(e, doc.elaborador_nome, doc.elaborador_cargo, doc.elaborador_ident, rotulo_ident,
                               feitas.get(PapelAssinatura.ELABORADOR)))
    if doc.validador_nome:
        h += [Spacer(1, 0.8 * cm),
              _bloco_assinatura(e, doc.validador_nome, doc.validador_cargo, doc.validador_ident, rotulo_ident,
                                feitas.get(PapelAssinatura.VALIDADOR), rotulo="De acordo" if externo else "De acordo:")]
    for a in doc.aprovadores:  # a Direção, por último
        vaga = Vaga(PapelAssinatura.APROVADOR, a.usuario_id, a.nome, a.cargo)
        h += [Spacer(1, 0.8 * cm),
              _bloco_assinatura(e, a.nome, a.cargo, a.ident, rotulo_ident, assinatura_da_vaga(doc, vaga),
                                rotulo="Aprovação da Direção")]
    return h


def _desenhar_pagina(doc: Documento, settings: Settings, url_verificacao: str | None, controle: tuple | None = None,
                     tamanho: tuple[float, float] = A4, margem: float = MARGEM_LAT):
    """`controle`: (formato, estado da geração, altura do topo do cabeçalho de controle), no documento controlado.
    `tamanho` e `margem`: os da página (a deitada, do controlado, tem margem lateral menor)."""
    cabecalho = arquivo_timbrado(settings, "cabecalho")
    fundo = arquivo_timbrado(settings, "fundo")
    f = fontes_pdf()
    estilos = _Estilos(0) if controle else None
    largura_p, altura_p = tamanho
    marca = {StatusDocumento.RASCUNHO: ("RASCUNHO", colors.Color(0.55, 0.55, 0.55, alpha=0.16)),
             StatusDocumento.CANCELADO: ("CANCELADO", colors.Color(0.8, 0.1, 0.1, alpha=0.16))}.get(doc.status)

    def desenhar(c, pdf):
        c.saveState()
        if fundo:
            leitor = ImageReader(str(fundo))
            if tamanho == A4:  # como sempre foi: a página inteira
                c.drawImage(leitor, 0, 0, width=L, height=A, mask="auto")
            else:  # página deitada: a marca-d'água inteira, centralizada, sem deformar
                fw, fh = leitor.getSize()
                escala = min(largura_p / fw, altura_p / fh)
                c.drawImage(leitor, (largura_p - fw * escala) / 2, (altura_p - fh * escala) / 2, width=fw * escala,
                            height=fh * escala, mask="auto")
        if cabecalho:
            leitor = ImageReader(str(cabecalho))
            lw, lh = leitor.getSize()
            larg = min(21.96 * cm, largura_p)
            c.drawImage(leitor, (largura_p - larg) / 2, altura_p - larg * lh / lw, width=larg, height=larg * lh / lw,
                        mask="auto")
        if marca:
            c.saveState()
            c.translate(largura_p / 2, altura_p / 2)
            c.rotate(45)
            c.setFont(f["arial-b"], 86)
            c.setFillColor(marca[1])
            c.drawCentredString(0, -30, marca[0])
            c.restoreState()
        if controle:  # controlado: o cabeçalho de controle (com "Página X de Y") em todas as páginas
            formato, estado, topo_tabela = controle
            tabela = _cabecalho_controle(doc, formato, pdf.page, estado["total"], estilos, largura_p - 2 * margem)
            _, altura = tabela.wrapOn(c, largura_p - 2 * margem, 5 * cm)
            tabela.drawOn(c, margem, topo_tabela - altura)
        elif pdf.page >= 2:  # regra do modelo: numerar a partir da 2ª página
            c.setFont(f["arial"], 10)
            c.drawRightString(largura_p - margem, 1.25 * cm, str(pdf.page))
        c.setFont(f["arial"], 7)
        c.setFillGray(0.4)
        if doc.status == StatusDocumento.RASCUNHO:
            c.drawString(margem, 1.25 * cm, "Rascunho: sem número e sem validade.")
        elif doc.codigo:
            x = margem
            if url_verificacao:
                qr = QrCodeWidget(url_verificacao, barLevel="M")
                x0, y0, x1, y1 = qr.getBounds()
                lado = 1.55 * cm
                desenho = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
                desenho.add(qr)
                renderPDF.draw(desenho, c, margem - 0.15 * cm, 0.55 * cm)
                x += 1.6 * cm
            linhas = [f"Documento emitido pelo PLANNER ACQUA em {doc.emitido_em:%d/%m/%Y às %H:%M}.",
                      f"Código de verificação: {doc.codigo}"]
            if url_verificacao:
                linhas.append(f"Confira a autenticidade em {url_verificacao}")
            if doc.status == StatusDocumento.CANCELADO:
                linhas.append("DOCUMENTO CANCELADO: sem validade.")
            elif doc.forma_assinatura == FormaAssinatura.GOVBR:
                linhas.append("Assinado pelo GOV.BR: confira o arquivo em https://validar.iti.gov.br")
            for i, linha in enumerate(linhas):
                c.drawString(x, 1.75 * cm - i * 0.33 * cm, linha)
        c.restoreState()

    return desenhar


def _gerar_controlado(doc: Documento, settings: Settings, hoje: date, url_verificacao: str | None,
                      topo: float) -> bytes:
    """Duas passadas: a 1ª descobre o total de páginas e em que página cai cada seção (para o "Página X de Y" e o
    sumário); a 2ª é o PDF de verdade. As duas têm o mesmo tamanho de texto, então as páginas não mudam."""
    f = formato_de(doc)
    paisagem = bool((doc.controle or {}).get("paisagem"))  # página deitada: tabela larga (matriz, planilha)
    tamanho = landscape(A4) if paisagem else A4
    margem = 2.0 * cm if paisagem else MARGEM_LAT
    largura_p, altura_p = tamanho
    altura_texto = altura_p - topo - 2.0 * cm - MARGEM_INF
    def montar(juntar: bool) -> bytes:
        estado = {"paginas": {}, "total": None}
        saida = BytesIO()
        for _ in range(2):
            saida = BytesIO()
            pdf = BaseDocTemplate(saida, pagesize=tamanho, title=doc.titulo, author=doc.elaborador_nome,
                                  subject=doc.assunto, creator="PLANNER ACQUA")
            quadro = Frame(margem, MARGEM_INF, largura_p - 2 * margem, altura_texto, id="texto",
                           leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
            desenho = _desenhar_pagina(doc, settings, url_verificacao, (f, estado, altura_p - topo + 0.35 * cm),
                                       tamanho, margem)
            pdf.addPageTemplates([PageTemplate(id="p", frames=[quadro], onPage=desenho)])
            pdf.build(_historia_controlado(doc, settings, hoje, estado["paginas"], largura_p - 2 * margem,
                                           altura_texto, juntar))
            estado["total"] = pdf.page
        return saida.getvalue()

    try:
        return montar(juntar=True)
    except (LayoutError, TypeError):
        # uma tabela com células juntas que não cabe na página (o reportlab não tem onde quebrá-la): sai sem juntar
        return montar(juntar=False)


def gerar_pdf(doc: Documento, settings: Settings, hoje: date, url_verificacao: str | None = None) -> bytes:
    saida = BytesIO()
    topo = 5.0 * cm if arquivo_timbrado(settings, "cabecalho") else 2.5 * cm  # o texto começa abaixo do timbre
    if estrutura_de(doc) == EstruturaDocumento.CONTROLADO:
        return _gerar_controlado(doc, settings, hoje, url_verificacao, topo)
    pdf = BaseDocTemplate(saida, pagesize=A4, title=doc.titulo, author=doc.elaborador_nome, subject=doc.assunto,
                          creator="PLANNER ACQUA")
    quadro = Frame(MARGEM_LAT, MARGEM_INF, L - 2 * MARGEM_LAT, A - topo - MARGEM_INF, id="texto",
                   leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    pdf.addPageTemplates([PageTemplate(id="p", frames=[quadro],
                                       onPage=_desenhar_pagina(doc, settings, url_verificacao))])
    pdf.build(_historia(doc, settings, hoje))
    return saida.getvalue()


def url_publica(settings: Settings, base: str, codigo: str) -> str:
    """Endereço da página de verificação (o do .env, se houver; senão o endereço por onde o app foi aberto)."""
    raiz = (settings.documentos_url_publica.strip() or base).rstrip("/")
    return f"{raiz}/verificar/{codigo}"


def instante(agora: datetime) -> datetime:
    return agora.replace(microsecond=0)
