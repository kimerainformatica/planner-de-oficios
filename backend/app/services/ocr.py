"""Leitura do texto de imagens (OCR) com o reconhecedor do próprio Windows, em português.

Serve para os PDFs digitalizados e as imagens do acervo. A leitura é feita na máquina do servidor: nada sai dela.
É opcional: fora do Windows, sem o idioma português no Windows ou sem os pacotes `winrt-*` e `pypdfium2`,
`disponivel()` devolve False e esses arquivos continuam sem texto (achados pelo nome, código e pasta).
O OCR pode errar letras: o item do acervo fica marcado (`ocr`) e o documento construído a partir dele, "a conferir".
"""

import asyncio
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

DPI = 300
MAIOR_LADO = 3500  # px: a página digitalizada grande (ex.: 47 cm) é reduzida, o que não piora a leitura e é mais rápido
LIMITE_PAGINAS = 40  # páginas lidas por arquivo (o OCR leva cerca de 1 segundo por página)


@dataclass(frozen=True)
class Linha:
    texto: str
    x: float  # em pixels da imagem lida, a partir do canto de cima à esquerda
    y: float
    largura: float
    altura: float


@dataclass(frozen=True)
class Pagina:
    largura: int
    altura: int
    linhas: list[Linha]

    @property
    def texto(self) -> str:
        return "\n".join(linha.texto for linha in self.linhas)


@lru_cache(maxsize=1)
def _motor():
    if sys.platform != "win32":
        return None
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
    except ImportError:
        return None
    try:
        lingua = Language("pt-BR")
        if not OcrEngine.is_language_supported(lingua):
            log.warning("OCR do Windows sem o idioma português: os PDFs digitalizados ficam sem texto")
            return None
        return OcrEngine.try_create_from_language(lingua)
    except OSError as erro:  # Windows sem o recurso de OCR
        log.warning("OCR do Windows indisponível: %s", erro)
        return None


def disponivel() -> bool:
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return False
    return _motor() is not None


def _rodar(fabrica):
    """Executa a corrotina da leitura (o OCR do Windows é assíncrono), também se já houver um loop rodando."""
    try:
        asyncio.get_running_loop()
        com_loop = True
    except RuntimeError:
        com_loop = False
    if not com_loop:
        return asyncio.run(fabrica())
    with ThreadPoolExecutor(1) as executor:
        return executor.submit(lambda: asyncio.run(fabrica())).result()


def _limiar(imagem) -> int:
    """O tom de cinza que separa o texto do fundo (método de Otsu, pelo histograma)."""
    histograma = imagem.histogram()
    total, soma = sum(histograma), sum(i * n for i, n in enumerate(histograma))
    fundo = acumulado = 0
    melhor, limiar = -1.0, 128
    for tom in range(256):
        fundo += histograma[tom]
        if fundo == 0 or fundo == total:
            continue
        acumulado += tom * histograma[tom]
        media_escuro, media_claro = acumulado / fundo, (soma - acumulado) / (total - fundo)
        variancia = fundo * (total - fundo) * (media_escuro - media_claro) ** 2
        if variancia > melhor:
            melhor, limiar = variancia, tom
    return limiar


def preparar(imagem):
    """Preto e branco puro: as letras claras (de digitalização fraca ou sobre a marca-d'água) deixam de sumir."""
    cinza = imagem.convert("L")
    limiar = _limiar(cinza)
    return cinza.point(lambda v: 255 if v > limiar else 0)


def _ler(imagem) -> Pagina:
    """`imagem`: PIL.Image. Lê em preto e branco (recupera as letras claras); se assim sair pouco texto (fundo escuro
    ou colorido, como em folheto), lê também a imagem como veio e fica com a leitura que tiver mais texto."""
    pb = _reconhecer(preparar(imagem))
    texto_pb = sum(len(linha.texto) for linha in pb.linhas)
    if texto_pb >= 400:
        return pb
    original = _reconhecer(imagem)
    return original if sum(len(linha.texto) for linha in original.linhas) > texto_pb * 1.2 else pb


def _reconhecer(imagem) -> Pagina:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    maximo = OcrEngine.max_image_dimension
    if max(imagem.size) > maximo:
        fator = maximo / max(imagem.size)
        imagem = imagem.resize((int(imagem.width * fator), int(imagem.height * fator)))
    largura, altura = imagem.size
    dados = imagem.convert("RGBA").tobytes("raw", "BGRA")

    async def ler():
        escritor = DataWriter()
        escritor.write_bytes(dados)
        bitmap = SoftwareBitmap.create_copy_from_buffer(escritor.detach_buffer(), BitmapPixelFormat.BGRA8, largura,
                                                        altura)
        return await _motor().recognize_async(bitmap)

    resultado = _rodar(ler)
    linhas = []
    for linha in resultado.lines:
        caixas = [p.bounding_rect for p in linha.words]
        if not caixas or not linha.text.strip():
            continue
        x0, y0 = min(c.x for c in caixas), min(c.y for c in caixas)
        x1, y1 = max(c.x + c.width for c in caixas), max(c.y + c.height for c in caixas)
        linhas.append(Linha(linha.text.strip(), x0, y0, x1 - x0, y1 - y0))
    return Pagina(largura, altura, linhas)


def escala(largura_pt: float, altura_pt: float) -> float:
    """De pontos do PDF para pixels: 300 dpi, sem passar de MAIOR_LADO."""
    return min(DPI / 72, MAIOR_LADO / max(largura_pt, altura_pt, 1))


def ler_pagina_pdf(pagina) -> Pagina:
    """`pagina`: pypdfium2.PdfPage."""
    largura, altura = pagina.get_size()
    return _ler(pagina.render(scale=escala(largura, altura)).to_pil())


def ler_pdf(caminho: Path, limite: int = LIMITE_PAGINAS, paginas: list[int] | None = None) -> dict[int, Pagina]:
    """As páginas do PDF viram imagem (300 dpi) e são lidas (`paginas`: só estas, contando de 0). {} sem OCR."""
    if not disponivel():
        return {}
    import pypdfium2 as pdfium

    lidas = {}
    documento = pdfium.PdfDocument(str(caminho))
    try:
        quais = paginas if paginas is not None else range(len(documento))
        for i in [p for p in quais if 0 <= p < len(documento)][:limite]:
            lidas[i] = ler_pagina_pdf(documento[i])
    finally:
        documento.close()
    return lidas


def ler_imagem(caminho: Path) -> list[Pagina]:
    if not disponivel():
        return []
    from PIL import Image

    with Image.open(caminho) as imagem:
        imagem.load()
        return [_ler(imagem)]
