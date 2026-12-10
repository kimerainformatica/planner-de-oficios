"""Base dos PDFs das Manutenções Integradas: mesma cara, cabeçalho, rodapé ("Página X de Y") e blocos.

Usada por relatorio_tecnico.py (chamados) e relatorio_preventivas.py (preventivas e cronograma).
"""

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as Foto
from PIL import ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import Settings
from app.services.documentos import fontes_pdf

PRIMARIA = colors.HexColor("#0f7c72")
TEXTO = colors.HexColor("#17363b")
SUAVE = colors.HexColor("#4f6c72")
BORDA = colors.HexColor("#d5e4e5")
FUNDO = colors.HexColor("#f5fafa")
# (texto, fundo) dos selos e das células
VERDE = (colors.HexColor("#14613f"), colors.HexColor("#daf3e7"))
AMARELO = (colors.HexColor("#7e4a00"), colors.HexColor("#fff0d1"))
VERMELHO = (colors.HexColor("#9e241d"), colors.HexColor("#fde3e0"))
CINZA = (colors.HexColor("#46575a"), colors.HexColor("#e9eeef"))

MARGEM = 16 * mm


def dia(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "—"


def dia_hora(d: datetime | None) -> str:
    return d.strftime("%d/%m/%Y %H:%M") if d else "—"


def seguro(v: str | None) -> str:
    """Texto livre seguro para o Paragraph (escapa < > & e mantém as quebras de linha)."""
    return escape((v or "—").strip()).replace("\n", "<br/>")


class _CanvasNumerado(Canvas):
    """Guarda as páginas para escrever "Página X de Y" no fim, quando o total é conhecido."""

    rodape = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._paginas = []

    def showPage(self):
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        normal = fontes_pdf()["arial"]
        for estado in self._paginas:
            self.__dict__.update(estado)
            largura = self._pagesize[0]
            self.setStrokeColor(BORDA)
            self.line(MARGEM, 12 * mm, largura - MARGEM, 12 * mm)
            self.setFont(normal, 7.5)
            self.setFillColor(SUAVE)
            self.drawString(MARGEM, 8 * mm, self.rodape)
            self.drawRightString(largura - MARGEM, 8 * mm, f"Página {self._pageNumber} de {len(self._paginas)}")
            super().showPage()
        super().save()


class Folha:
    """Um PDF em montagem: acrescente blocos e chame `gerar()`."""

    def __init__(self, titulo: str, settings: Settings, rodape: str, deitada: bool = False, autor: str = ""):
        self.titulo, self.rodape, self.autor = titulo, rodape, autor
        self.unidade = settings.unidade_nome.strip()
        self.tamanho = landscape(A4) if deitada else A4
        self.largura = self.tamanho[0] - 2 * MARGEM
        self.conteudo: list = []
        f = fontes_pdf()
        self.fonte, self.negrito = f["arial"], f["arial-b"]

        def estilo(nome, tam, leading, negrito=False, cor=TEXTO, **extra):
            return ParagraphStyle(nome, fontName=self.negrito if negrito else self.fonte, fontSize=tam, leading=leading,
                                  textColor=cor, splitLongWords=1, **extra)

        self.e_titulo = estilo("titulo", 16, 20, True, PRIMARIA)
        self.e_sub = estilo("sub", 9, 12, cor=SUAVE)
        self.e_secao = estilo("secao", 10.5, 13, True, PRIMARIA, spaceBefore=9, spaceAfter=3, keepWithNext=1)
        self.e_item = estilo("item", 9.5, 13, True, spaceBefore=5, spaceAfter=1, keepWithNext=1)
        self.e_rotulo = estilo("rotulo", 7.5, 9.5, True, SUAVE)
        self.e_texto = estilo("texto", 9.5, 13)
        self.e_celula = estilo("celula", 8, 10)
        self.e_centro = estilo("centro", 8, 10, alignment=TA_CENTER)
        self.e_cabecalho = estilo("cabecalho", 8, 10, True, colors.white)
        self.e_cabecalho_centro = estilo("cabecalho_centro", 8, 10, True, colors.white, alignment=TA_CENTER)

    # ---------- blocos ----------

    def cabecalho(self, linha: str, selo: tuple[str, tuple] | None = None) -> None:
        """Título do documento, a unidade e, à direita, o selo com a situação."""
        origem = " · ".join(x for x in ("Manutenções Integradas", self.unidade) if x)
        esquerda = [Paragraph(escape(self.titulo), self.e_titulo), Paragraph(escape(origem), self.e_sub),
                    Paragraph(escape(linha), self.e_sub)]
        if selo:
            texto, (cor, fundo) = selo
            etiqueta = Table([[Paragraph(escape(texto), ParagraphStyle(
                "selo", fontName=self.negrito, fontSize=8.5, leading=11, textColor=cor, alignment=TA_CENTER))]],
                colWidths=[44 * mm])
            etiqueta.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fundo), ("ROUNDEDCORNERS", [4] * 4),
                                          ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        else:
            etiqueta = ""
        t = Table([[esquerda, etiqueta]], colWidths=[self.largura - 46 * mm, 46 * mm])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("LINEBELOW", (0, 0), (-1, -1), 1.2, PRIMARIA), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        self.conteudo += [t, Spacer(1, 3 * mm)]

    def secao(self, titulo: str) -> None:
        self.conteudo.append(Paragraph(escape(titulo), self.e_secao))

    def item(self, titulo: str) -> None:
        self.conteudo.append(Paragraph(escape(titulo), self.e_item))

    def texto(self, valor: str | None, estilo: ParagraphStyle | None = None) -> None:
        """Um parágrafo por linha: um texto longo quebra de página sem deixar buraco."""
        for linha in (valor or "—").strip().splitlines() or ["—"]:
            self.conteudo.append(Paragraph(escape(linha) or "&nbsp;", estilo or self.e_texto))

    def bloco(self, titulo: str, valor: str | None) -> None:
        """Título + texto, só quando há o que mostrar."""
        if valor and valor.strip():
            self.secao(titulo)
            self.texto(valor)

    def campo(self, titulo: str, valor: str | None) -> None:
        if valor and valor.strip():
            self.conteudo.append(Paragraph(escape(titulo).upper(), ParagraphStyle(
                "campo", parent=self.e_rotulo, spaceBefore=3, keepWithNext=1)))
            self.texto(valor)

    def grade(self, pares: Iterable[tuple[str, str | None]], colunas: int = 2) -> None:
        """Rótulo + valor em colunas. Pares sem valor não aparecem."""
        celulas = [[Paragraph(escape(r).upper(), self.e_rotulo), Paragraph(seguro(v), self.e_texto)]
                   for r, v in pares if v]
        if not celulas:
            return
        linhas = [celulas[i:i + colunas] for i in range(0, len(celulas), colunas)]
        linhas[-1] += [""] * (colunas - len(linhas[-1]))
        t = Table(linhas, colWidths=[self.largura / colunas] * colunas)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), FUNDO),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDA), ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDA),
            ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        self.conteudo += [t, Spacer(1, 1.5 * mm)]

    def indicadores(self, itens: Sequence[tuple[str, str, tuple | None]]) -> None:
        """Quadros com um número grande: (rótulo, valor, cor)."""
        linha = [[Paragraph(escape(v), ParagraphStyle("ind", fontName=self.negrito, fontSize=12.5, leading=15,
                                                      alignment=TA_CENTER, textColor=c[0] if c else TEXTO)),
                  Paragraph(escape(r), ParagraphStyle("ind_r", parent=self.e_sub, fontSize=7.5, leading=9.5,
                                                      alignment=TA_CENTER))] for r, v, c in itens]
        t = Table([linha], colWidths=[self.largura / len(linha)] * len(linha))
        t.setStyle(TableStyle(
            [("BOX", (0, 0), (-1, -1), 0.6, BORDA), ("INNERGRID", (0, 0), (-1, -1), 0.6, BORDA),
             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]
            + [("BACKGROUND", (i, 0), (i, 0), c[1]) for i, (_, _, c) in enumerate(itens) if c]))
        self.conteudo += [t, Spacer(1, 2 * mm)]

    def tabela(self, cabecalho: Sequence[str], linhas: Sequence[Sequence], larguras_mm: Sequence[float],
               cores: Iterable[tuple[int, int, tuple]] = (), centro: Iterable[int] = ()) -> None:
        """Tabela com cabeçalho repetido a cada página. `larguras_mm` é a proporção entre as colunas.
        `cores`: (linha de dados, coluna, par de cores). `centro`: colunas centralizadas."""
        centro = set(centro)

        def cel(valor, c):
            if not isinstance(valor, str):
                return valor
            return Paragraph(seguro(valor), self.e_centro if c in centro else self.e_celula)

        dados = [[Paragraph(escape(x), self.e_cabecalho_centro if c in centro else self.e_cabecalho)
                  for c, x in enumerate(cabecalho)]]
        dados += [[cel(v, c) for c, v in enumerate(linha)] for linha in linhas]
        total = sum(larguras_mm)
        t = Table(dados, colWidths=[self.largura * w / total for w in larguras_mm], repeatRows=1)
        estilo = [
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARIA), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDA), ("BOX", (0, 0), (-1, -1), 0.6, BORDA),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        estilo += [("BACKGROUND", (c, n + 1), (c, n + 1), par[1]) for n, c, par in cores]
        t.setStyle(TableStyle(estilo))
        # O título "gruda" no bloco seguinte, e uma tabela longa pularia inteira para a outra página. Aqui basta
        # caber o título com as primeiras linhas.
        anterior = self.conteudo[-1] if self.conteudo else None
        if isinstance(anterior, Paragraph) and anterior.style.keepWithNext:
            self.conteudo[-1:] = [CondPageBreak(35 * mm), Paragraph(
                anterior.text, ParagraphStyle("solto", parent=anterior.style, keepWithNext=0))]
        self.conteudo += [t, Spacer(1, 2 * mm)]

    def fotos(self, fotos: Sequence[tuple[Path, str]]) -> int:
        """Registro fotográfico, duas por linha. A imagem ilegível fica de fora. Devolve quantas entraram."""
        largura = self.largura / 2 - 4 * mm
        celulas = []
        for caminho, legenda in fotos:
            imagem = _imagem(caminho, largura, 75 * mm)
            if imagem is not None:
                celulas.append([imagem, Paragraph(escape(legenda), self.e_sub)])
        if not celulas:
            return 0
        linhas = [celulas[i:i + 2] for i in range(0, len(celulas), 2)]
        linhas[-1] += [""] * (2 - len(linhas[-1]))
        t = Table(linhas, colWidths=[self.largura / 2] * 2)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        self.secao("Registro fotográfico")
        self.conteudo.append(t)
        return len(celulas)

    def assinaturas(self, pessoas: Sequence[tuple[str, str]]) -> None:
        """Linhas de assinatura, lado a lado: (nome, qualidade)."""
        n = len(pessoas)
        vao = 10 * mm
        largura = (self.largura - vao * (n - 1)) / n
        linha, larguras, estilo = [], [], []
        for i, (nome, qualidade) in enumerate(pessoas):
            if i:
                linha.append("")
                larguras.append(vao)
            linha.append(Paragraph(f"<b>{escape(nome) or '&nbsp;'}</b><br/>{escape(qualidade)}",
                                   ParagraphStyle("ass", parent=self.e_sub, alignment=TA_CENTER)))
            larguras.append(largura)
            estilo.append(("LINEABOVE", (len(linha) - 1, 1), (len(linha) - 1, 1), 0.8, colors.black))
        t = Table([[""] * len(linha), linha], colWidths=larguras, rowHeights=[18 * mm, None])
        t.setStyle(TableStyle(estilo))
        self.conteudo.append(KeepTogether([t]))

    def gerar(self) -> bytes:
        saida = BytesIO()
        doc = SimpleDocTemplate(saida, pagesize=self.tamanho, leftMargin=MARGEM, rightMargin=MARGEM,
                                topMargin=14 * mm, bottomMargin=17 * mm, title=self.titulo, author=self.autor,
                                creator="PLANNER ACQUA")
        # sem o recuo de 6 pt do quadro: as tabelas usam a largura toda
        for margem in ("leftMargin", "rightMargin"):
            setattr(doc, margem, getattr(doc, margem) - 6)
        doc._calc()
        canvas = type("CanvasManutencao", (_CanvasNumerado,), {"rodape": self.rodape})
        doc.build(self.conteudo, canvasmaker=canvas)
        return saida.getvalue()


def _imagem(caminho: Path, largura: float, altura: float) -> Image | None:
    """A foto reduzida (para o PDF não pesar) e na posição certa do celular; None se não der para ler."""
    try:
        with Foto.open(caminho) as original:
            foto = ImageOps.exif_transpose(original)
            foto.thumbnail((1400, 1400))
            if foto.mode not in ("RGB", "L"):
                fundo = Foto.new("RGB", foto.size, "white")
                com_alfa = foto.convert("RGBA")
                fundo.paste(com_alfa, mask=com_alfa.getchannel("A"))
                foto = fundo
            dados = BytesIO()
            foto.save(dados, "JPEG", quality=80)
            w, h = foto.size
    except (OSError, ValueError, Foto.DecompressionBombError):
        return None
    dados.seek(0)
    escala = min(largura / w, altura / h)
    return Image(dados, width=w * escala, height=h * escala)
