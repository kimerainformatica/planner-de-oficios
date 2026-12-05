"""Acervo (2.5): pastas com subpastas, arquivos com busca no texto, controle de documentos (versões, revisão, lista
mestra), importação de uma pasta inteira e o documento controlado emitido no app."""

import zipfile
from datetime import date, datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import Workbook
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import ArquivoAcervo, Usuario
from app.services import acervo
from tests.test_planner_documentos import _historia, _liberar

HOJE = date(2026, 10, 20)  # o "hoje" dos testes (conftest)
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


@pytest.fixture(autouse=True)
def acesso_aos_documentos(api, master):
    for login in ("ana", "bruno"):
        _liberar(api, master, login, "CLIENTE")
    _liberar(api, master, "admin", "ADMIN")


def _docx(cabecalho: str, corpo: str) -> bytes:
    """Um .docx mínimo: o cabeçalho de controle num header e o texto no corpo."""
    def paragrafos(texto):
        return "".join(f"<w:p><w:r><w:t>{linha}</w:t></w:r></w:p>" for linha in texto.splitlines())
    saida = BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/header1.xml", f"<w:hdr {W}>{paragrafos(cabecalho)}</w:hdr>")
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{paragrafos(corpo)}</w:body></w:document>")
    return saida.getvalue()


def _pdf(*linhas: str) -> bytes:
    saida = BytesIO()
    c = canvas.Canvas(saida)
    for i, linha in enumerate(linhas):
        c.drawString(72, 760 - i * 18, linha)
    c.save()
    return saida.getvalue()


def _xlsx(*textos: str) -> bytes:
    livro = Workbook()
    for i, t in enumerate(textos, start=1):
        livro.active.cell(row=i, column=1, value=t)
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _enviar(api, quem, nome, conteudo, **campos):
    return api.post("/api/documentos/acervo", files={"arquivo": (nome, conteudo)},
                    data={k: str(v) for k, v in campos.items()}, headers=quem)


def _pasta(api, quem, nome, pai_id=None):
    r = api.post("/api/documentos/pastas", json={"nome": nome, "pai_id": pai_id}, headers=quem)
    assert r.status_code == 201, r.text
    return r.json()


def _sessao():
    sessao = app.dependency_overrides[get_db]()
    return sessao, next(sessao)


def test_pastas_com_subpastas(api, admin, ana):
    assert api.post("/api/documentos/pastas", json={"nome": "Qualidade"}, headers=ana).status_code == 403
    qualidade = _pasta(api, admin, "Qualidade")
    pop = _pasta(api, admin, "10-POP", qualidade["id"])
    cme = _pasta(api, admin, "CME", pop["id"])
    fichas = _pasta(api, admin, "07-FICHAS", qualidade["id"])
    _pasta(api, admin, "CME", fichas["id"])  # o mesmo nome em outra pasta pode
    r = api.post("/api/documentos/pastas", json={"nome": "cme", "pai_id": pop["id"]}, headers=admin)
    assert r.status_code == 409  # na mesma pasta, não

    caminhos = {p["id"]: p["caminho"] for p in api.get("/api/documentos/pastas", headers=ana).json()}
    assert caminhos[cme["id"]] == "Qualidade / 10-POP / CME"
    assert [p["caminho"] for p in api.get("/api/documentos/pastas", headers=ana).json()] == sorted(
        caminhos.values(), key=str.lower)
    pastas = {p["id"]: p for p in api.get("/api/documentos/pastas", headers=admin).json()}
    assert pastas[qualidade["id"]]["subpastas"] == 2 and pastas[pop["id"]]["pai_id"] == qualidade["id"]

    # mudar de lugar: não pode ir para dentro de si mesma
    assert api.patch(f"/api/documentos/pastas/{qualidade['id']}", json={"pai_id": cme["id"]},
                     headers=admin).status_code == 422
    r = api.patch(f"/api/documentos/pastas/{cme['id']}", json={"pai_id": None}, headers=admin)
    assert r.status_code == 200 and r.json()["caminho"] == "CME"
    # com subpastas não se apaga; vazia, sim
    assert api.delete(f"/api/documentos/pastas/{qualidade['id']}", headers=admin).status_code == 409
    assert api.delete(f"/api/documentos/pastas/{cme['id']}", headers=admin).status_code == 204


def test_envio_le_o_cabecalho_e_a_busca_acha_pelo_texto(api, admin, ana, bruno):
    pasta = _pasta(api, admin, "POP")
    conteudo = _docx("Tipo de Documento POP\nCódigo: POP.CME.004\nVersão: 02\nEmissão: 05/04/2024\n"
                     "Próxima revisão: 05/04/2026",
                     "Higienização das mãos com álcool em gel antes de cada atendimento.\nUso de luvas.")
    r = _enviar(api, ana, "POP.CME.004 - HIGIENIZAÇÃO DAS MÃOS.docx", conteudo, pasta_id=pasta["id"], setor="CME")
    assert r.status_code == 201, r.text
    item = r.json()
    assert (item["titulo"], item["codigo"], item["versao"], item["emissao"], item["validade"]) == (
        "HIGIENIZAÇÃO DAS MÃOS", "POP.CME.004", "02", "2024-04-05", "2026-04-05")
    assert (item["extensao"], item["pesquisavel"], item["conferido"], item["situacao"]) == (".docx", True, True, "VIGENTE")
    assert item["alerta_revisao"] == "ATRASADO" and item["dias_revisao"] < 0  # a revisão venceu em abril
    assert item["pasta_caminho"] == "POP" and item["pode_editar"] and not item["pode_excluir"]

    # a busca acha pelo texto do arquivo e mostra o trecho; também pelo código
    achados = api.get("/api/documentos/acervo", params={"busca": "álcool"}, headers=bruno).json()
    assert achados["total"] == 1 and "álcool" in achados["itens"][0]["trecho"]
    assert api.get("/api/documentos/acervo", params={"busca": "cme.004"}, headers=bruno).json()["total"] == 1
    assert api.get("/api/documentos/acervo", params={"busca": "inexistente"}, headers=bruno).json()["total"] == 0

    # o arquivo volta igual; outro redator vê mas não muda; quem enviou e o administrador mudam
    assert api.get(f"/api/documentos/acervo/{item['id']}/arquivo", headers=bruno).content == conteudo
    assert api.patch(f"/api/documentos/acervo/{item['id']}", json={"titulo": "Outro"}, headers=bruno).status_code == 403
    r = api.patch(f"/api/documentos/acervo/{item['id']}", json={"validade": "2027-04-05", "codigo": " pop.cme. 004 "},
                  headers=ana)
    assert r.status_code == 200 and (r.json()["validade"], r.json()["codigo"]) == ("2027-04-05", "POP.CME.004")
    assert r.json()["alerta_revisao"] == "EM_DIA"
    assert api.patch(f"/api/documentos/acervo/{item['id']}", json={"validade": "2020-01-01"},
                     headers=ana).status_code == 422  # antes da emissão
    assert _enviar(api, ana, "programa.exe", b"MZ...").status_code == 415
    assert api.delete(f"/api/documentos/acervo/{item['id']}", headers=ana).status_code == 403
    assert api.delete(f"/api/documentos/acervo/{item['id']}", headers=admin).status_code == 204
    assert api.get(f"/api/documentos/acervo/{item['id']}", headers=admin).status_code == 404


def test_versao_nova_deixa_a_anterior_obsoleta_e_lista_mestra(api, admin, ana):
    primeira = _pdf("PROTOCOLO", "Codigo: PRT.SCIRAS.001", "Versao: 01", "Emissao: 01/01/2025",
                    "Proxima revisao: 01/01/2027", "Controle de infeccao no servico de odontologia.")
    r = _enviar(api, ana, "PRT.SCIRAS.001- CONTROLE DE INFECÇÃO.pdf", primeira, tipo="Protocolo")
    assert r.status_code == 201, r.text
    v1 = r.json()
    assert (v1["codigo"], v1["versao"], v1["validade"], v1["pesquisavel"]) == ("PRT.SCIRAS.001", "01", "2027-01-01", True)

    segunda = _pdf("PROTOCOLO", "Codigo: PRT.SCIRAS.001", "Versao: 02", "Texto revisado do protocolo.")
    assert api.post(f"/api/documentos/acervo/{v1['id']}/versao", files={"arquivo": ("igual.pdf", primeira)},
                    headers=ana).status_code == 409  # o mesmo arquivo
    r = api.post(f"/api/documentos/acervo/{v1['id']}/versao", files={"arquivo": ("revisado.pdf", segunda)}, headers=ana)
    assert r.status_code == 201, r.text
    v2 = r.json()
    intervalo = date(2027, 1, 1) - date(2025, 1, 1)  # a revisão segue o mesmo intervalo da versão anterior
    assert (v2["versao"], v2["emissao"], v2["validade"]) == ("02", HOJE.isoformat(), (HOJE + intervalo).isoformat())
    assert (v2["titulo"], v2["codigo"], v2["tipo"], v2["substitui_id"]) == (
        "CONTROLE DE INFECÇÃO", "PRT.SCIRAS.001", "Protocolo", v1["id"])
    assert [(v["versao"], v["situacao"]) for v in v2["versoes"]] == [("02", "VIGENTE"), ("01", "OBSOLETO")]
    antiga = api.get(f"/api/documentos/acervo/{v1['id']}", headers=ana).json()
    assert antiga["situacao"] == "OBSOLETO" and antiga["alerta_revisao"] is None
    assert api.post(f"/api/documentos/acervo/{v1['id']}/versao",
                    files={"arquivo": ("x.pdf", _pdf("outro texto qualquer do arquivo"))},
                    headers=ana).status_code == 409  # a obsoleta não ganha versão
    assert api.post(f"/api/documentos/acervo/{v1['id']}/vigente", headers=ana).status_code == 409  # já há a 02

    mestra = api.get("/api/documentos/acervo/lista-mestra", headers=ana).json()
    assert [(m["codigo"], m["versao"], m["conflito"]) for m in mestra] == [("PRT.SCIRAS.001", "02", False)]
    # a versão antiga enviada de novo noutro lugar como vigente: a lista mestra aponta o conflito
    _enviar(api, admin, "PRT.SCIRAS.001- CONTROLE DE INFECÇÃO.pdf", primeira)
    mestra = api.get("/api/documentos/acervo/lista-mestra", headers=ana).json()
    assert [(m["codigo"], m["arquivos"], m["conflito"]) for m in mestra] == [("PRT.SCIRAS.001", 2, True)]
    r = api.get("/api/documentos/acervo/lista-mestra.xlsx", headers=ana)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert api.get("/api/documentos/acervo", params={"situacao": "OBSOLETO"}, headers=ana).json()["total"] == 1


def test_resumo_e_filtros_de_revisao(api, admin, ana):
    for nome, validade in (("vencida.pdf", HOJE - timedelta(days=1)), ("chegando.pdf", HOJE + timedelta(days=30)),
                           ("longe.pdf", HOJE + timedelta(days=400)), ("sem-data.pdf", None)):
        campos = {"emissao": "2024-01-01"} | ({"validade": validade.isoformat()} if validade else {})
        assert _enviar(api, ana, nome, _pdf(f"Documento {nome} com texto suficiente para a busca"),
                       **campos).status_code == 201
    resumo = api.get("/api/documentos/acervo/resumo", headers=ana).json()
    assert (resumo["total"], resumo["vigentes"], resumo["revisao_vencida"], resumo["revisao_chegando"]) == (4, 4, 1, 1)
    assert resumo["dias_revisao"] == 60 and resumo["a_conferir"] == 0

    def titulos(**params):
        return [i["titulo"] for i in api.get("/api/documentos/acervo", params=params, headers=ana).json()["itens"]]

    assert titulos(revisao="vencidas") == ["vencida"]
    assert titulos(revisao="alerta", ordem="revisao") == ["vencida", "chegando"]
    assert titulos(revisao="sem_validade") == ["sem-data"]


def test_importacao_de_uma_pasta_inteira(api, admin, tmp_path):
    raiz = tmp_path / "Qualidade copia"
    (raiz / "10-POP" / "CME").mkdir(parents=True)
    (raiz / "03-COMISSÕES" / "CIPA" / "ATAS" / "2025").mkdir(parents=True)
    (raiz / "03-COMISSÕES" / "CIPA" / "REGIMENTO").mkdir(parents=True)
    (raiz / "16-MATRIZ DE RISCO" / "NSP").mkdir(parents=True)
    (raiz / "10-POP" / "CME" / "001. POP DE PARAMENTAÇÃO.docx").write_bytes(_docx(
        "Código: POP.CME.001\nVersão 03\nEmissão: 10/02/2025\nPróxima revisão: 10/02/2027", "Paramentação na CME."))
    (raiz / "10-POP" / "CME" / "~$P DE PARAMENTAÇÃO.docx").write_bytes(b"trava do Word")
    (raiz / "10-POP" / "Thumbs.db").write_bytes(b"miniaturas")
    ata = _pdf("ATA DE REUNIAO DA CIPA", "Participantes e pauta da reuniao ordinaria de marco.")
    (raiz / "03-COMISSÕES" / "CIPA" / "ATAS" / "2025" / "ATA MARÇO.pdf").write_bytes(ata)
    (raiz / "03-COMISSÕES" / "CIPA" / "REGIMENTO" / "ATA MARÇO.pdf").write_bytes(ata)  # cópia igual
    (raiz / "16-MATRIZ DE RISCO" / "NSP" / "MATRIZ DE RISCO NSP 2025.xlsx").write_bytes(
        _xlsx("Matriz de risco do núcleo de segurança do paciente", "Probabilidade e impacto"))
    (raiz / "16-MATRIZ DE RISCO" / "etiquetas.max").write_bytes(b"?")

    sessao, db = _sessao()
    try:
        settings = app.dependency_overrides[get_settings]()
        quem = db.query(Usuario).filter_by(login="admin").one()
        agora = datetime(2026, 10, 20, 10, 0)
        simulado = acervo.importar_pasta(db, raiz, settings, quem, pasta_raiz="Qualidade", aplicar=False,
                                         agora=agora, aviso=lambda _: None)
        # Qualidade, 10-POP, CME, 03-COMISSÕES, CIPA, ATAS, 2025, REGIMENTO, 16-MATRIZ DE RISCO e NSP
        assert (simulado.importados, simulado.copias, simulado.pastas_criadas) == (4, 1, 10)
        assert simulado.ignorados == ["16-MATRIZ DE RISCO/etiquetas.max (tipo de arquivo não aceito)"]
        assert db.query(ArquivoAcervo).count() == 0  # a simulação não grava nada

        rel = acervo.importar_pasta(db, raiz, settings, quem, pasta_raiz="Qualidade", aplicar=True, agora=agora,
                                    aviso=lambda _: None)
        assert (rel.importados, rel.copias, rel.pastas_criadas, rel.com_codigo, rel.com_revisao, rel.erros) == (
            4, 1, 10, 1, 1, [])
        de_novo = acervo.importar_pasta(db, raiz, settings, quem, pasta_raiz="Qualidade", aplicar=True, agora=agora,
                                        aviso=lambda _: None)
        assert (de_novo.importados, de_novo.ja_no_acervo, de_novo.pastas_criadas) == (0, 4, 0)  # não duplica
    finally:
        sessao.close()

    itens = api.get("/api/documentos/acervo", params={"por_pagina": 50}, headers=admin).json()["itens"]
    pop = next(i for i in itens if i["titulo"].startswith("001. POP"))
    assert (pop["tipo"], pop["setor"], pop["codigo"], pop["versao"], pop["emissao"], pop["validade"], pop["conferido"]) == (
        "POP", "CME", "POP.CME.001", "03", "2025-02-10", "2027-02-10", False)
    assert pop["pasta_caminho"] == "Qualidade / 10-POP / CME"
    atas = [i for i in itens if i["titulo"] == "ATA MARÇO"]
    assert {(i["setor"], i["pasta_caminho"]) for i in atas} == {
        ("CIPA", "Qualidade / 03-COMISSÕES / CIPA / ATAS / 2025"), ("CIPA", "Qualidade / 03-COMISSÕES / CIPA / REGIMENTO")}
    detalhe = api.get(f"/api/documentos/acervo/{atas[0]['id']}", headers=admin).json()
    assert len(detalhe["copias"]) == 1 and detalhe["origem"].startswith("03-COMISSÕES/CIPA/")
    assert api.get("/api/documentos/acervo/resumo", headers=admin).json()["a_conferir"] == 4
    assert api.get("/api/documentos/acervo", params={"busca": "impacto"}, headers=admin).json()["total"] == 1  # xlsx
    # pasta inteira (com as subpastas) ou só a própria pasta
    comissoes = next(p for p in api.get("/api/documentos/pastas", headers=admin).json() if p["nome"] == "03-COMISSÕES")
    assert api.get("/api/documentos/acervo", params={"pasta_id": comissoes["id"]}, headers=admin).json()["total"] == 2
    assert api.get("/api/documentos/acervo", params={"pasta_id": comissoes["id"], "subpastas": False},
                   headers=admin).json()["total"] == 0
    # conferir: salvar a ficha tira do "a conferir"
    r = api.patch(f"/api/documentos/acervo/{pop['id']}", json={}, headers=admin)
    assert r.status_code == 200 and r.json()["conferido"] is True


POP = {
    "nome": "POP", "descricao": "Procedimento operacional padrão", "estrutura": "CONTROLADO", "digitos": 3,
    "recuo_cm": 1.25, "forma_assinatura": "APP", "mostrar_assunto": False, "data_no_fim": False,
    "rotulo_ident": "Matrícula", "vocativo": "", "fecho": "", "rotulo_tipo": "POP - Procedimento Operacional Padrão",
    "aprovadores": "Dra. Fulana de Tal | Diretora Geral\nDr. Beltrano | Diretor Clínico", "validade_meses": 24,
    "texto_modelo": "# OBJETIVO\nDescrever o objetivo.\n# RESPONSÁVEIS\n- Enfermagem\n# REFERÊNCIAS\nLiteratura.",
}


def test_documento_controlado_sai_no_modelo_da_qualidade_e_entra_no_acervo(api, admin, ana):
    r = api.post("/api/documentos/modelos", json=POP, headers=admin)
    assert r.status_code == 201, r.text
    previa = api.post("/api/documentos/modelos/previa", json=POP, headers=admin)
    assert previa.status_code == 200 and previa.content.startswith(b"%PDF")

    doc = api.post("/api/documentos", json={"tipo": "POP"}, headers=ana).json()
    assert doc["controle"]["versao"] == "01" and doc["controle"]["validade"] == "2028-10-20"  # emissão + 24 meses
    assert (doc["vocativo"], doc["fecho"]) == ("", "")
    assert {"o título do documento", "o código do documento"} <= set(doc["pendencias"])
    controle = {**doc["controle"], "codigo": "pop.cme.010", "distribuido_para": "CME"}
    r = api.patch(f"/api/documentos/{doc['id']}", json={"assunto": "Paramentação na CME", "controle": controle,
                                                        "elaborador_cargo": "Enfermeira"}, headers=ana)
    assert r.status_code == 200, r.text
    assert r.json()["controle"]["codigo"] == "POP.CME.010" and r.json()["pendencias"] == []

    textos = _historia(doc["id"])
    assert textos[:2] == ["POP - PROCEDIMENTO OPERACIONAL PADRÃO", "PARAMENTAÇÃO NA CME"]
    for esperado in ("ELABORAÇÃO", "REVISÃO", "APROVAÇÃO", "Dra. Fulana de Tal", "Diretor Clínico",
                     "Distribuído para: CME", "SUMÁRIO", "1 OBJETIVO", "2 RESPONSÁVEIS", "REFERÊNCIAS",
                     "HISTÓRICO DE REVISÕES", "Elaboração do documento."):
        assert esperado in textos, esperado
    assert "3 REFERÊNCIAS" not in textos  # referências saem sem número, como nos modelos

    r = api.post(f"/api/documentos/{doc['id']}/emitir", headers=ana)
    assert r.status_code == 200, r.text
    emitido = r.json()
    assert emitido["titulo"] == "POP POP.CME.010 · versão 01" and emitido["acervo_id"]
    item = api.get(f"/api/documentos/acervo/{emitido['acervo_id']}", headers=ana).json()
    assert (item["codigo"], item["versao"], item["tipo"], item["emissao"], item["validade"], item["documento_id"]) == (
        "POP.CME.010", "01", "POP", HOJE.isoformat(), "2028-10-20", doc["id"])
    assert item["setor"] == "CME" and not item["pode_excluir"]
    pdf = api.get(f"/api/documentos/acervo/{item['id']}/arquivo", headers=ana).content
    leitor = PdfReader(BytesIO(pdf))
    total = len(leitor.pages)
    primeira = leitor.pages[0].extract_text()
    assert total >= 3 and f"Página 1 de {total}" in primeira and "POP.CME.010" in primeira
    assert "HISTÓRICO DE REVISÕES" in leitor.pages[-1].extract_text()
    assert api.patch(f"/api/documentos/acervo/{item['id']}", json={"versao": "09"}, headers=admin).status_code == 409

    # versão nova: o histórico leva a 01; emitida, a 01 do acervo fica obsoleta
    nova = api.post(f"/api/documentos/{doc['id']}/duplicar", headers=ana).json()
    assert nova["controle"]["versao"] == "02" and nova["controle"]["alteracao"] == ""
    assert [(h["versao"], h["data"]) for h in nova["controle"]["historico"]] == [("01", HOJE.isoformat())]
    assert "o que muda nesta versão" in nova["pendencias"]
    controle = {**nova["controle"], "alteracao": "Revisão do item 2", "historico": []}  # o histórico não se apaga
    r = api.patch(f"/api/documentos/{nova['id']}", json={"controle": controle}, headers=ana)
    assert len(r.json()["controle"]["historico"]) == 1
    r = api.post(f"/api/documentos/{nova['id']}/emitir", headers=ana)
    assert r.status_code == 200, r.text
    assert api.get(f"/api/documentos/acervo/{item['id']}", headers=ana).json()["situacao"] == "OBSOLETO"
    mestra = api.get("/api/documentos/acervo/lista-mestra", headers=ana).json()
    assert [(m["codigo"], m["versao"], m["documento_id"]) for m in mestra] == [("POP.CME.010", "02", nova["id"])]

    # a mesma versão de novo não sai; cancelado, sai da lista mestra
    repetida = api.post(f"/api/documentos/{nova['id']}/duplicar", headers=ana).json()
    api.patch(f"/api/documentos/{repetida['id']}", json={"controle": {**repetida["controle"], "versao": "2",
                                                                      "alteracao": "x"}}, headers=ana)
    r = api.post(f"/api/documentos/{repetida['id']}/emitir", headers=ana)
    assert r.status_code == 422 and "versão 02" in r.json()["detail"]
    assert api.post(f"/api/documentos/{nova['id']}/cancelar", json={"motivo": "Teste de cancelamento"},
                    headers=ana).status_code == 200
    assert api.get("/api/documentos/acervo/lista-mestra", headers=ana).json() == []

    # o controle é só do controlado
    memorando = api.post("/api/documentos", json={"tipo": "MEMORANDO"}, headers=ana).json()
    assert memorando["controle"] is None
    assert api.patch(f"/api/documentos/{memorando['id']}", json={"controle": controle},
                     headers=ana).status_code == 400
