"""Construção (2.5): o arquivo do acervo vira um documento do app. O Word (seções, listas, negrito, tabelas, figuras,
a tabela de controle e o histórico), a planilha (tabela, células mescladas, página deitada), o PDF com texto (sem o
cabeçalho repetido) e o digitalizado (OCR); o mapa do que cada arquivo vira; a emissão deixa o arquivo obsoleto."""

import zipfile
from io import BytesIO

import pytest
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.services import ocr
from tests.test_planner_documentos import _liberar

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
NUMERACAO = (
    '<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="%1."/></w:lvl><w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
    '<w:lvlText w:val="%1.%2."/></w:lvl></w:abstractNum>'
    '<w:abstractNum w:abstractNumId="2"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl>'
    '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num>'
    '<w:num w:numId="2"><w:abstractNumId w:val="2"/></w:num></w:numbering>')


@pytest.fixture(autouse=True)
def acesso_aos_documentos(api, master):
    for login in ("ana", "bruno"):
        _liberar(api, master, login, "CLIENTE")
    _liberar(api, master, "admin", "ADMIN")


def _r(texto: str, negrito: bool = False) -> str:
    return f'<w:r>{"<w:rPr><w:b/></w:rPr>" if negrito else ""}<w:t xml:space="preserve">{texto}</w:t></w:r>'


def _p(*runs: str, num: int | None = None, nivel: int = 0) -> str:
    ppr = f'<w:pPr><w:numPr><w:ilvl w:val="{nivel}"/><w:numId w:val="{num}"/></w:numPr></w:pPr>' if num else ""
    return f"<w:p>{ppr}{''.join(runs)}</w:p>"


def _tc(texto: str, span: int = 1, vmerge: str | None = None, negrito: bool = False) -> str:
    props = (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + (
        f'<w:vMerge w:val="{vmerge}"/>' if vmerge == "restart" else "<w:vMerge/>" if vmerge else "")
    return f"<w:tc>{f'<w:tcPr>{props}</w:tcPr>' if props else ''}{_p(_r(texto, negrito)) if texto else '<w:p/>'}</w:tc>"


def _tbl(*linhas: list[str]) -> str:
    return "<w:tbl>" + "".join(f"<w:tr>{''.join(linha)}</w:tr>" for linha in linhas) + "</w:tbl>"


def _png(largura=300, altura=150, cor=(200, 30, 30)) -> bytes:
    saida = BytesIO()
    Image.new("RGB", (largura, altura), cor).save(saida, "PNG")
    return saida.getvalue()


def _docx_pop() -> bytes:
    controle = _tbl(
        [_tc("PROCEDIMENTO OPERACIONAL PADRÃO"), _tc("DOC Nº"), _tc("UEOMSPG/CME/ASS/POP/009")],
        [_tc("LIMPEZA DO INSTRUMENTAL"), _tc("VERSÃO"), _tc("02")],
        [_tc(""), _tc("VALIDADE"), _tc("20/09/2026")],
        [_tc("ELABORAÇÃO"), _tc("Maria da Silva"), _tc("CARGO"), _tc("Enfermeira da CME")],
        [_tc("DISTRIBUÍDO PARA"), _tc("Colaboradores da CME", span=3)],
    )
    figura = ('<w:p><w:r><w:drawing><wp:inline><wp:extent cx="3600000" cy="1800000"/><a:graphic><a:graphicData>'
              '<pic:pic><pic:blipFill><a:blip r:embed="rId9"/></pic:blipFill></pic:pic></a:graphicData></a:graphic>'
              '</wp:inline></w:drawing></w:r></w:p>')
    tabela = _tbl(
        [_tc("Item", negrito=True), _tc("Quem", negrito=True), _tc("Quando", negrito=True)],
        [_tc("Separar as pinças", vmerge="restart"), _tc("Técnico"), _tc("Diária")],
        [_tc("", vmerge="continue"), _tc("Enfermeiro"), _tc("Semanal")],
        [_tc("Registrar na ficha", span=2), _tc("Sempre")],
    )
    historico = _tbl(
        [_tc("DATA"), _tc("REVISOR"), _tc("VERSÃO"), _tc("ITEM ALTERADO"), _tc("DESCRIÇÃO DA ALTERAÇÃO")],
        [_tc("01/03/2024"), _tc("João Souza"), _tc("01"), _tc("NA"), _tc("Elaboração do documento")],
    )
    corpo = (controle
             + _p(_r("OBJETIVO", True), num=1) + _p(_r("Padronizar a "), _r("limpeza", True), _r(" do instrumental."))
             + _p(_r("PROCEDIMENTO", True), num=1) + _p(_r("Materiais", True), num=1, nivel=1)
             + _p(_r("Luvas de borracha"), num=2) + _p(_r("Escova de cerdas macias"), num=2)
             + tabela + figura
             + _p(_r("REFERÊNCIAS", True), num=1) + _p(_r("BRASIL. RDC nº 15, de 15 de março de 2012."))
             + _p(_r("HISTÓRICO DE REVISÕES", True)) + historico)
    saida = BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{corpo}</w:body></w:document>")
        z.writestr("word/numbering.xml", NUMERACAO)
        z.writestr("word/_rels/document.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId9" Target="media/image1.png"/></Relationships>')
        z.writestr("word/media/image1.png", _png())
    return saida.getvalue()


def _enviar(api, quem, nome, conteudo, pasta_id=None):
    dados = {"pasta_id": str(pasta_id)} if pasta_id else {}
    r = api.post("/api/documentos/acervo", files={"arquivo": (nome, conteudo)}, data=dados, headers=quem)
    assert r.status_code == 201, r.text
    return r.json()


def _pasta(api, quem, nome, pai_id=None):
    r = api.post("/api/documentos/pastas", json={"nome": nome, "pai_id": pai_id}, headers=quem)
    assert r.status_code == 201, r.text
    return r.json()


def _texto_pdf(conteudo: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(conteudo)).pages)


def test_constroi_do_word_e_a_emissao_deixa_o_arquivo_obsoleto(api, admin, ana):
    pop = _pasta(api, admin, "10-POP")
    item = _enviar(api, admin, "POP.CME.009 - LIMPEZA DO INSTRUMENTAL.docx", _docx_pop(), pop["id"])
    ficha = api.get(f"/api/documentos/acervo/{item['id']}", headers=ana).json()
    assert (ficha["construcao"], ficha["construcao_modelo"], ficha["construido_id"]) == ("DOCUMENTO", "POP", None)

    r = api.post(f"/api/documentos/acervo/{item['id']}/construir", headers=admin)
    assert r.status_code == 201, r.text
    resultado = r.json()
    assert resultado["secoes"] == 3 and resultado["tabelas"] == 1 and resultado["imagens"] == 1
    assert api.post(f"/api/documentos/acervo/{item['id']}/construir", headers=admin).status_code == 409

    doc = api.get(f"/api/documentos/{resultado['documento_id']}", headers=admin).json()
    corpo = doc["corpo"].splitlines()
    assert corpo[:3] == ["# OBJETIVO", "Padronizar a **limpeza** do instrumental.", "# PROCEDIMENTO"]
    assert "## Materiais" in corpo and "- Luvas de borracha" in corpo
    assert "| Item | Quem | Quando |" in corpo and "|---|---|---|" in corpo
    assert "| ^ | Enfermeiro | Semanal |" in corpo and "| Registrar na ficha | < | Sempre |" in corpo
    assert any(linha.startswith("[imagem ") for linha in corpo)
    assert "HISTÓRICO" not in doc["corpo"] and "UEOMSPG" not in doc["corpo"]  # o app desenha o controle
    c = doc["controle"]
    assert (c["codigo"], c["versao"], c["distribuido_para"]) == ("POP.CME.009", "03", "Colaboradores da CME")
    assert [h["versao"] for h in c["historico"]] == ["01", "02"]  # a do histórico e a do arquivo
    assert c["historico"][0]["data"] == "2024-03-01" and c["historico"][0]["revisor"] == "João Souza"
    assert (doc["pasta_id"], doc["acervo_origem_id"], doc["status"]) == (pop["id"], item["id"], "RASCUNHO")
    assert doc["modelo"]["estrutura"] == "CONTROLADO" and doc["modelo"]["capa"] is True

    pdf = api.get(f"/api/documentos/{doc['id']}/pdf", headers=admin)
    texto = _texto_pdf(pdf.content)
    assert "2.1 Materiais" in texto and "Separar as pinças" in texto and "HISTÓRICO DE REVISÕES" in texto
    assert any(p.images for p in PdfReader(BytesIO(pdf.content)).pages)

    # emitido, o documento do app é a versão nova e o arquivo fica obsoleto
    api.patch(f"/api/documentos/{doc['id']}", json={"elaborador_cargo": "Enfermeira"}, headers=admin)
    r = api.post(f"/api/documentos/{doc['id']}/emitir", headers=admin)
    assert r.status_code == 200, r.text
    novo = api.get(f"/api/documentos/acervo/{r.json()['acervo_id']}", headers=admin).json()
    assert (novo["versao"], novo["substitui_id"], novo["situacao"]) == ("03", item["id"], "VIGENTE")
    assert api.get(f"/api/documentos/acervo/{item['id']}", headers=admin).json()["situacao"] == "OBSOLETO"


def _xlsx_matriz() -> bytes:
    livro = Workbook()
    folha = livro.active
    folha["A1"] = "UNIDADE DE ESPECIALIDADES ODONTOLÓGICAS DO MARANHÃO"
    folha["A2"] = "MATRIZ DE RISCO - CME"
    cabecalho = ["ITEM", "CATEGORIA", "RISCO", "ONDE IMPACTA", "PROB.", "IMPACTO", "NÍVEL", "AÇÃO"]
    for j, valor in enumerate(cabecalho, start=1):
        folha.cell(row=4, column=j, value=valor)
    folha.append([1, "INTERNO", "Seladora com defeito", "Qualidade", 1, 2, 2, "Usar fita de autoclave"])
    folha.append([2, "EXTERNO", "Falta de energia", None, 1, 5, 5, "Fonte alternativa"])
    folha.merge_cells("C6:D6")
    for i, valor in enumerate(("Muito baixa", "Baixa", "Média", "Alta"), start=5):
        folha.cell(row=i, column=30, value=valor)  # a lista de apoio da caixa de seleção, longe da tabela
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def test_constroi_da_planilha_em_pagina_deitada(api, admin):
    pasta = _pasta(api, admin, "16-MATRIZ DE RISCO")
    item = _enviar(api, admin, "MATRIZ DE RISCO - CME.xlsx", _xlsx_matriz(), pasta["id"])
    r = api.post(f"/api/documentos/acervo/{item['id']}/construir", headers=admin)
    assert r.status_code == 201, r.text
    doc = api.get(f"/api/documentos/{r.json()['documento_id']}", headers=admin).json()
    corpo = doc["corpo"].splitlines()
    assert corpo[0] == "**MATRIZ DE RISCO - CME**"  # o nome da unidade sai (o timbrado já tem)
    assert corpo[1] == "| ITEM | CATEGORIA | RISCO | ONDE IMPACTA | PROB. | IMPACTO | NÍVEL | AÇÃO |"
    assert "| 2 | EXTERNO | Falta de energia | < | 1 | 5 | 5 | Fonte alternativa |" in corpo
    assert "Muito baixa" not in doc["corpo"]  # a coluna de apoio fica de fora
    assert doc["controle"]["paisagem"] is True and doc["modelo"]["capa"] is False
    assert doc["controle"]["versao"] == "01"  # o arquivo não tinha versão: esta é a primeira controlada
    conteudo = api.get(f"/api/documentos/{doc['id']}/pdf", headers=admin).content
    caixa = PdfReader(BytesIO(conteudo)).pages[0].mediabox
    assert float(caixa.width) > float(caixa.height)  # página deitada
    texto = _texto_pdf(conteudo)
    assert "MATRIZ DE RISCO" in texto and "Seladora com defeito" in texto and "SUMÁRIO" not in texto


def _pdf_com_texto() -> bytes:
    saida = BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    for pagina in (1, 2):
        c.setFont("Helvetica", 9)
        c.drawString(72, 800, "Código: POP.SUA.007   Versão: 01   Válido até: 20/12/2027")
        c.drawString(480, 40, f"Página {pagina} de 2")
        c.setFont("Helvetica", 11)
        if pagina == 1:
            y = 700
            for linha in ("1. OBJETIVO", "Padronizar o agendamento dos pacientes na fila de espera do sistema",
                          "de regulação, do primeiro contato até a confirmação.", "2. DESCRIÇÃO",
                          "• Conferir os dados do paciente;", "• Registrar o agendamento."):
                c.drawString(72, y, linha)
                y -= 16
        else:
            c.drawString(72, 700, "3. REFERÊNCIAS")
            c.drawString(72, 684, "Portal GOV.BR. Regulação de exames e consultas.")
        c.showPage()
    c.save()
    return saida.getvalue()


def test_constroi_do_pdf_sem_o_cabecalho_repetido(api, admin):
    pasta = _pasta(api, admin, "10-POP")
    item = _enviar(api, admin, "POP.SUA.007 - AGENDAMENTO.pdf", _pdf_com_texto(), pasta["id"])
    r = api.post(f"/api/documentos/acervo/{item['id']}/construir", headers=admin)
    assert r.status_code == 201, r.text
    doc = api.get(f"/api/documentos/{r.json()['documento_id']}", headers=admin).json()
    assert doc["corpo"].splitlines() == [
        "# OBJETIVO",
        "Padronizar o agendamento dos pacientes na fila de espera do sistema de regulação, do primeiro contato até a "
        "confirmação.",
        "# DESCRIÇÃO", "- Conferir os dados do paciente;", "- Registrar o agendamento.",
        "# REFERÊNCIAS", "Portal GOV.BR. Regulação de exames e consultas.",
    ]
    assert doc["controle"]["versao"] == "02" and doc["controle"]["codigo"] == "POP.SUA.007"


def test_o_mapa_diz_o_que_cada_arquivo_vira(api, admin, ana):
    raiz = _pasta(api, admin, "Qualidade")
    fluxos = _pasta(api, admin, "05-FLUXOGRAMAS", raiz["id"])
    atas = _pasta(api, admin, "ATAS DE REUNIÃO", raiz["id"])
    pop = _pasta(api, admin, "10-POP", raiz["id"])
    texto = _pdf_com_texto()
    fluxo = _enviar(api, admin, "FLUXOGRAMA - ARQUIVO.pdf", texto, fluxos["id"])
    ata = _enviar(api, admin, "ATA DE REUNIÃO NEP ABRIL 2025.pdf", texto + b" ", atas["id"])
    word = _enviar(api, admin, "POP.CME.009 - LIMPEZA.docx", _docx_pop(), pop["id"])
    pdf = _enviar(api, admin, "POP.CME.009 - LIMPEZA.pdf", texto + b"  ", pop["id"])
    apresentacao = _enviar(api, admin, "Indicadores.pptx", b"PK\x03\x04 apresentacao", pop["id"])

    mapa = {linha["id"]: linha for linha in api.get("/api/documentos/acervo/mapa", headers=ana).json()}
    assert mapa[fluxo["id"]]["acao"] == "ARQUIVO" and "Desenho" in mapa[fluxo["id"]]["motivo"]
    assert mapa[ata["id"]]["acao"] == "ARQUIVO" and "Registro" in mapa[ata["id"]]["motivo"]
    assert mapa[word["id"]]["acao"] == "DOCUMENTO" and mapa[word["id"]]["modelo"] == "POP"
    assert mapa[pdf["id"]]["acao"] == "ARQUIVO" and mapa[pdf["id"]]["mesmo_que_id"] == word["id"]  # o Word vale
    assert mapa[apresentacao["id"]]["acao"] == "ARQUIVO"
    assert api.post(f"/api/documentos/acervo/{fluxo['id']}/construir", headers=admin).status_code == 422

    a_construir = api.get("/api/documentos/acervo", params={"construcao": "a_construir"}, headers=ana).json()
    assert [i["id"] for i in a_construir["itens"]] == [word["id"]]
    resumo = api.get("/api/documentos/acervo/resumo", headers=ana).json()
    assert (resumo["a_construir"], resumo["construidos"], resumo["ficam_arquivo"]) == (1, 0, 4)
    api.post(f"/api/documentos/acervo/{word['id']}/construir", headers=admin)
    resumo = api.get("/api/documentos/acervo/resumo", headers=ana).json()
    assert (resumo["a_construir"], resumo["construidos"]) == (0, 1)
    excel = api.get("/api/documentos/acervo/mapa.xlsx", headers=ana)
    assert excel.status_code == 200 and excel.content[:2] == b"PK"


def test_imagem_no_texto_do_documento(api, admin):
    r = api.post("/api/documentos/imagens", files={"arquivo": ("figura.png", _png())}, headers=admin)
    assert r.status_code == 201, r.text
    imagem = r.json()
    assert imagem["linha"] == f"[imagem {imagem['id']}]" and imagem["largura_px"] == 300
    # a mesma imagem não é guardada de novo
    assert api.post("/api/documentos/imagens", files={"arquivo": ("de-novo.png", _png())},
                    headers=admin).json()["id"] == imagem["id"]
    assert api.get(f"/api/documentos/imagens/{imagem['id']}", headers=admin).headers["content-type"] == "image/png"
    assert api.post("/api/documentos/imagens", files={"arquivo": ("texto.png", b"nada")},
                    headers=admin).status_code == 415

    modelo = api.post("/api/documentos/modelos", json={"nome": "Checklist", "estrutura": "CONTROLADO", "capa": False},
                      headers=admin).json()
    doc = api.post("/api/documentos", json={"tipo": modelo["codigo"]}, headers=admin).json()
    corpo = f"# MATERIAL\n[imagem {imagem['id']}: Figura 1 — a bandeja]\n| A | B |\n|---|---|\n| 1 | 2 |"
    assert api.patch(f"/api/documentos/{doc['id']}", json={"assunto": "Conferência da bandeja", "corpo": corpo},
                     headers=admin).status_code == 200
    pdf = api.get(f"/api/documentos/{doc['id']}/pdf", headers=admin).content
    texto = _texto_pdf(pdf)
    assert "Figura 1 — a bandeja" in texto and "CONFERÊNCIA DA BANDEJA" in texto
    assert "1 MATERIAL" not in texto and "MATERIAL" in texto  # formulário: seções sem número, sem capa nem sumário
    assert "SUMÁRIO" not in texto and "HISTÓRICO DE REVISÕES" not in texto


def test_tabela_longa_quebra_de_pagina(api, admin):
    """Uma tabela de 80 linhas (com células juntas por mês) logo depois de outra quebra de página sem erro."""
    modelo = api.post("/api/documentos/modelos", json={"nome": "Cronograma", "estrutura": "CONTROLADO", "capa": False},
                      headers=admin).json()
    doc = api.post("/api/documentos", json={"tipo": modelo["codigo"]}, headers=admin).json()
    linhas = ["| CRONOGRAMA ANUAL | < | < |", "| Setor | < | < |"]
    linhas += ["| Mês | Nº | Tema |", "|---|---|---|"]  # o cabeçalho da 2ª tabela, sem linha em branco antes
    for mes in range(1, 13):
        linhas += [f"| Mês {mes} | 01 | Treinamento |"] + ["| ^ | 0{n} |   |" for n in range(2, 8)]
    api.patch(f"/api/documentos/{doc['id']}", json={"assunto": "Cronograma de capacitações", "corpo": "\n".join(linhas),
                                                   "controle": {"codigo": "CRN.001", "versao": "01", "paisagem": True}},
              headers=admin)
    r = api.get(f"/api/documentos/{doc['id']}/pdf", headers=admin)
    assert r.status_code == 200
    assert len(PdfReader(BytesIO(r.content)).pages) >= 3 and "Mês 12" in _texto_pdf(r.content)


@pytest.mark.skipif(not ocr.disponivel(), reason="sem o OCR do Windows nesta máquina")
def test_digitalizado_e_lido_por_ocr(api, admin, ana):
    imagem = Image.new("RGB", (2480, 1200), "white")
    desenho = ImageDraw.Draw(imagem)
    fonte = ImageFont.truetype("arial.ttf", 64)
    desenho.text((150, 200), "PROCEDIMENTO DE ESTERILIZACAO", fill="black", font=fonte)
    desenho.text((150, 400), "Conferir a autoclave antes do ciclo.", fill="black", font=fonte)
    figura = BytesIO()
    imagem.save(figura, "PNG")
    saida = BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.drawImage(ImageReader(BytesIO(figura.getvalue())), 0, 400, width=A4[0], height=A4[0] * 1200 / 2480)
    c.save()
    item = _enviar(api, admin, "digitalizado.pdf", saida.getvalue())
    assert item["ocr"] is True and item["pesquisavel"] is True
    achados = api.get("/api/documentos/acervo", params={"busca": "autoclave"}, headers=ana).json()
    assert [i["id"] for i in achados["itens"]] == [item["id"]]
