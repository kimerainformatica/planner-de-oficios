"""Mapeia e constrói no app os documentos do acervo (a partir do Word, do Excel, do PDF e do digitalizado).

Uso (dentro de backend/):
    python -m scripts.construir_acervo --login joao.dantas                       # só o mapa (nada é gravado)
    python -m scripts.construir_acervo --login joao.dantas --ocr                 # lê os digitalizados (para a busca)
    python -m scripts.construir_acervo --login joao.dantas --aplicar --mapa mapa-do-acervo.xlsx

- `--ocr`: os PDFs digitalizados e as imagens sem texto são lidos pelo OCR do Windows, na própria máquina, e o texto
  passa a valer para a busca (cerca de 1 segundo por página). Os dados ainda não conferidos (código, versão, datas)
  são completados com o que o OCR leu.
- Sem `--aplicar`: mostra o que cada arquivo vira (documento com capa, formulário ou fica como arquivo) e por quê.
- `--aplicar`: cria os rascunhos que faltam, cada um na pasta do arquivo (o mesmo documento em Word e em PDF, uma vez
  só). Repetir não duplica. Cada rascunho é a versão seguinte do arquivo: emitido, o arquivo fica obsoleto.
- `--mapa`: grava o mapa em Excel (com o que foi construído). `--pasta "10-POP"`: só as pastas com esse texto.
- `--login`: um administrador do módulo Documentos (fica como quem elaborou os rascunhos).
"""

import argparse
import re
import time
from collections import Counter
from datetime import date
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models import ArquivoAcervo, Documento, SituacaoArquivo, Usuario
from app.services import acervo, construcao, ocr
from app.services.armazenamento import caminho_absoluto
from app.services.auditoria import Acao, registrar

ACOES = {construcao.DOCUMENTO: "Documento (capa, sumário e histórico)", construcao.FORMULARIO: "Formulário",
         construcao.ARQUIVO: "Fica como arquivo"}


def _ocr(db, settings, filtro: str | None, refazer: bool = False) -> None:
    if not ocr.disponivel():
        print("OCR indisponível nesta máquina (precisa do Windows com o idioma português e dos pacotes winrt).")
        return
    caminhos = acervo.caminhos(db)
    sem_texto = ArquivoAcervo.pesquisavel.is_(False)
    itens = [i for i in db.scalars(select(ArquivoAcervo).where(
        ArquivoAcervo.situacao == SituacaoArquivo.VIGENTE, sem_texto | ArquivoAcervo.ocr.is_(True) if refazer else sem_texto,
        ArquivoAcervo.caminho.is_not(None)).order_by(ArquivoAcervo.id))
        if Path(i.nome_original or "").suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg")
        and (not filtro or filtro.casefold() in caminhos.get(i.pasta_id, "").casefold())]
    print(f"Lendo por OCR {len(itens)} arquivo(s) sem texto…")
    inicio, lidos = time.time(), 0
    for n, item in enumerate(itens, 1):
        caminho = caminho_absoluto(item.caminho, settings)
        if refazer and item.ocr:  # o texto atual veio do OCR: lê de novo só pela imagem
            paginas = (list(ocr.ler_pdf(caminho).values()) if caminho.suffix.lower() == ".pdf"
                       else ocr.ler_imagem(caminho))
            texto = acervo._limpar("\n".join(p.texto for p in paginas))
            lido = acervo.TextoLido(texto, bool(texto))
        else:
            lido = acervo.ler_texto(caminho, True)
        if lido.texto:
            item.texto, item.pesquisavel, item.ocr = lido.texto, True, True
            if not item.conferido:  # completa o que o nome do arquivo não deu (o item continua "a conferir")
                dados = acervo.ler_dados(item.nome_original or item.titulo, lido.texto)
                item.codigo = item.codigo or dados.codigo
                item.versao = item.versao or dados.versao
                item.emissao = item.emissao or dados.emissao
                if item.validade is None and dados.validade and (item.emissao is None or dados.validade > item.emissao):
                    item.validade = dados.validade
            lidos += 1
        db.commit()
        if n % 10 == 0:
            print(f"  … {n}/{len(itens)} ({time.time() - inicio:.0f} s)")
    print(f"OCR: {lidos} de {len(itens)} arquivo(s) com texto agora ({time.time() - inicio:.0f} s)\n")


def _excel(destino: Path, linhas, caminhos, feitos: dict[int, int], estatisticas: dict) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    livro = Workbook()
    folha = livro.active
    folha.title = "Mapa do acervo"
    folha.append(["Pasta", "Arquivo", "Tipo", "Texto", "O que vira", "Modelo", "Por quê", "Documento no app",
                  "Seções", "Tabelas", "Imagens", "Páginas por OCR"])
    for celula in folha[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="0F5F57")
    ordenadas = sorted(linhas, key=lambda l: (caminhos.get(l.item.pasta_id, "").casefold(), l.item.titulo.casefold()))
    for linha in ordenadas:
        item = linha.item
        if item.documento_id is not None:
            continue
        doc = feitos.get(item.id)
        lido = estatisticas.get(item.id)
        folha.append([caminhos.get(item.pasta_id, ""), item.nome_original or item.titulo,
                      Path(item.nome_original or "").suffix.lstrip(".").upper(),
                      "OCR" if item.ocr else "sim" if item.pesquisavel else "não",
                      "Construído" if doc else ACOES.get(linha.forma.acao), linha.forma.modelo, linha.forma.motivo,
                      f"nº {doc}" if doc else "", lido.secoes if lido else None, lido.tabelas if lido else None,
                      len(lido.figuras) if lido else None, lido.paginas_ocr if lido else None])
    for coluna, largura in zip("ABCDEFGHIJKL", (55, 60, 7, 7, 30, 26, 80, 16, 8, 8, 8, 10)):
        folha.column_dimensions[coluna].width = largura
    for linha in folha.iter_rows(min_row=2):
        for celula in linha:
            celula.alignment = Alignment(vertical="top", wrap_text=celula.column_letter in "ABG")
    folha.freeze_panes = "A2"
    folha.auto_filter.ref = folha.dimensions
    livro.save(destino)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--login", required=True, help="Administrador do módulo Documentos")
    parser.add_argument("--ocr", action="store_true", help="Lê por OCR os PDFs digitalizados e as imagens sem texto")
    parser.add_argument("--refazer-ocr", action="store_true",
                        help="Com --ocr: lê de novo também os que já foram lidos por OCR (depois de melhorar o OCR)")
    parser.add_argument("--aplicar", action="store_true", help="Constrói os rascunhos (sem isto, só o mapa)")
    parser.add_argument("--mapa", help="Grava o mapa neste arquivo .xlsx")
    parser.add_argument("--pasta", help='Só as pastas cujo caminho tem este texto (ex.: "10-POP")')
    args = parser.parse_args()

    settings = get_settings()
    hoje = date.today()
    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.login == args.login))
        if usuario is None or not usuario.ativo or not acervo.eh_admin(usuario):
            raise SystemExit(f"'{args.login}' precisa ser um administrador ativo do módulo Documentos.")
        if args.ocr:
            _ocr(db, settings, args.pasta, args.refazer_ocr)
        caminhos = acervo.caminhos(db)
        linhas = [l for l in construcao.mapear(db) if l.item.documento_id is None
                  and (not args.pasta or args.pasta.casefold() in caminhos.get(l.item.pasta_id, "").casefold())]
        feitos = {origem: doc for origem, doc in db.execute(
            select(Documento.acervo_origem_id, Documento.id).where(Documento.acervo_origem_id.is_not(None)))}
        estatisticas, erros = {}, []
        if args.aplicar:
            faltam = [l for l in linhas if l.forma.constroi and l.item.id not in feitos]
            print(f"Construindo {len(faltam)} documento(s)…")
            inicio = time.time()
            for n, linha in enumerate(faltam, 1):
                item = linha.item
                try:
                    feito = construcao.construir(db, item, usuario, settings, hoje)
                    registrar(db, usuario, Acao.ACERVO_CONSTRUIDO,
                              f"Construiu no app o documento de {item.nome_original} (rascunho nº {feito.documento.id})",
                              ref=f"Acervo · {item.titulo[:80]}", detalhes={"documento_id": feito.documento.id})
                    db.commit()
                    feitos[item.id] = feito.documento.id
                    estatisticas[item.id] = feito.lido
                except HTTPException as erro:
                    db.rollback()
                    erros.append(f"{caminhos.get(item.pasta_id, '')} / {item.nome_original}: {erro.detail}")
                except Exception as erro:  # noqa: BLE001 - um arquivo com problema não para os outros
                    db.rollback()
                    erros.append(f"{caminhos.get(item.pasta_id, '')} / {item.nome_original}: "
                                 f"{type(erro).__name__}: {erro}")
                if n % 10 == 0:
                    print(f"  … {n}/{len(faltam)} ({time.time() - inicio:.0f} s)")
        if args.mapa:
            _excel(Path(args.mapa), linhas, caminhos, feitos, estatisticas)

    acoes = Counter(("CONSTRUIDO" if l.item.id in feitos else l.forma.acao) for l in linhas)
    print(f"\nArquivos vigentes no mapa: {len(linhas)}")
    print(f"  já construídos no app: {acoes['CONSTRUIDO']}")
    print(f"  a construir como documento (capa, sumário e histórico): {acoes[construcao.DOCUMENTO]}")
    print(f"  a construir como formulário: {acoes[construcao.FORMULARIO]}")
    print(f"  ficam como arquivo: {acoes[construcao.ARQUIVO]}")
    motivos = Counter(re.sub(r"«[^»]*»", "«…»", l.forma.motivo).split(":")[0].split("(")[0].strip() for l in linhas
                      if l.forma.acao == construcao.ARQUIVO and l.item.id not in feitos)
    for motivo, n in motivos.most_common():
        print(f"    {n:4}  {motivo}")
    if estatisticas:
        print(f"\nConstruídos agora: {len(estatisticas)} (com OCR: {sum(1 for l in estatisticas.values() if l.ocr)}; "
              f"seções: {sum(l.secoes for l in estatisticas.values())}; tabelas: "
              f"{sum(l.tabelas for l in estatisticas.values())}; imagens: "
              f"{sum(len(l.figuras) for l in estatisticas.values())})")
    if erros:
        print(f"\nNão construídos ({len(erros)}):", *erros, sep="\n  ")
    if args.mapa:
        print(f"\nMapa gravado em {args.mapa}")
    if not args.aplicar:
        print("\nPara construir os rascunhos, rode de novo com --aplicar.")


if __name__ == "__main__":
    main()
