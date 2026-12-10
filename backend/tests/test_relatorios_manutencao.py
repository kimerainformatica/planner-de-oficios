"""2.11: conclusão do chamado em campos, relatório de atendimento, checklist, reagendamento, cronograma e relatórios das
preventivas. Fixtures e datas como em test_manutencao.py e test_preventivas.py ("agora" = terça 20/10/2026 10:00)."""

import json
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from app.models import PlanoPreventiva, UnidadePeriodo
from app.services import manutencao as regras
from app.services.preventivas import ocorrencias
from tests.test_manutencao import abrir
from tests.test_preventivas import PLANOS, URL, agenda, datas, plano, realizar

ITENS = ["Reservatório drenado", "Filtros limpos", "Sem vazamentos"]


def pdf_de(*linhas):
    saida = BytesIO()
    c = Canvas(saida)
    for linha in linhas:
        c.drawString(100, 700, linha)
        c.showPage()
    c.save()
    return saida.getvalue()


def foto():
    saida = BytesIO()
    Image.new("RGBA", (800, 600), (200, 30, 30, 128)).save(saida, "PNG")
    return saida.getvalue()


def baixar(api, url, quem, **params):
    r = api.get(url, params=params, headers=quem)
    assert r.status_code == 200, r.text
    return r


def texto_do_pdf(conteudo):
    leitor = PdfReader(BytesIO(conteudo))
    return " ".join(" ".join(p.extract_text() for p in leitor.pages).split()), len(leitor.pages)


def diagnosticar(api, quem, cid, **extra):
    r = api.post(f"/api/manutencao/chamados/{cid}/interacoes", headers=quem,
                 data={"texto": "Pressostato travado", "diagnostico": "true"}, **extra)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- conclusão ----------


def test_conclusao_em_campos(api, estado, paulo, tiago):
    cid = abrir(api, paulo).json()["id"]
    url = f"/api/manutencao/chamados/{cid}"
    diagnosticar(api, tiago, cid)  # ter 10:00
    estado["agora"] = datetime(2026, 10, 21, 10)

    def concluir(**dados):
        return api.post(f"{url}/concluir", json={"texto": "Pressostato trocado", **dados}, headers=tiago)

    assert concluir(texto="ok").status_code == 422  # a solução é obrigatória
    r = concluir(resultado="PROVISORIO")
    assert r.status_code == 422 and "pendente" in r.text  # provisório diz o que falta
    assert concluir(concluido_em="2026-10-20T09:00:00").status_code == 422  # antes do diagnóstico
    assert concluir(concluido_em="2026-10-22T09:00:00").status_code == 422  # no futuro

    r = concluir(resultado="PROVISORIO", pendencias="Trocar a válvula", situacao_final="OPERANDO_COM_RESTRICAO",
                 concluido_em="2026-10-20T16:30:00")
    assert r.status_code == 200, r.text
    c = r.json()
    assert (c["status"], c["resultado"], c["situacao_final"], c["pendencias"], c["concluido_por"]["nome"]) == (
        "CONCLUIDO", "PROVISORIO", "OPERANDO_COM_RESTRICAO", "Trocar a válvula", "Tiago")
    # o tempo conta até o fim do serviço (16:30), não até o registro do dia seguinte
    assert (c["concluido_em"], c["solucao_horas_corridas"]) == ("2026-10-20T16:30:00", 6.5)
    ultima = c["interacoes"][-1]
    assert ultima["ocorrido_em"] == "2026-10-20T16:30:00"
    assert "Resolvido provisoriamente" in ultima["texto"] and "Trocar a válvula" in ultima["texto"]

    # reabrir limpa a conclusão; o que foi informado fica na linha do tempo
    c = api.post(f"{url}/reabrir", json={"motivo": "Voltou a falhar"}, headers=paulo).json()
    assert [c[k] for k in ("resultado", "solucao", "situacao_final", "pendencias", "concluido_por")] == [None] * 5
    assert any("Trocar a válvula" in (i["texto"] or "") for i in c["interacoes"])


def test_termino_do_atendimento_no_relatorio(api, estado, paulo, tiago):
    cid = abrir(api, paulo).json()["id"]
    estado["agora"] = datetime(2026, 10, 20, 14)
    url = f"/api/manutencao/chamados/{cid}/relatorios"
    corpo = {"atendido_em": "2026-10-20T11:00:00", "diagnostico": "Fonte em curto"}
    assert api.post(url, json={**corpo, "termino_em": "2026-10-20T10:30:00"}, headers=tiago).status_code == 422
    assert api.post(url, json={**corpo, "termino_em": "2026-10-20T18:00:00"}, headers=tiago).status_code == 422
    r = api.post(url, json={**corpo, "termino_em": "2026-10-20T12:30:00"}, headers=tiago)
    assert r.status_code == 201, r.text
    rel = r.json()["interacoes"][-1]["relatorio"]
    texto, _ = texto_do_pdf(baixar(api, f"/api/manutencao/relatorios/{rel['id']}/pdf", paulo).content)
    assert "20/10/2026 11:00 às 12:30 (1 h 30 min)" in texto
    assert "Causa provável" not in texto  # campo vazio não aparece
    # tirar o término na edição; o início não pode passar dele
    editar = f"/api/manutencao/relatorios/{rel['id']}"
    assert api.patch(editar, json={"atendido_em": "2026-10-20T13:00:00"}, headers=tiago).status_code == 422
    c = api.patch(editar, json={"termino_em": None}, headers=tiago).json()
    assert next(i for i in c["interacoes"] if i["relatorio"])["relatorio"]["termino_em"] is None


# ---------- relatório de atendimento ----------


def test_relatorio_de_atendimento_junta_o_laudo_externo_e_as_fotos(api, estado, paulo, tiago, carla):
    cid = abrir(api, paulo, descricao="Compressor <parado> & sem pressão → urgente").json()["id"]
    url = f"/api/manutencao/chamados/{cid}/relatorio"
    texto, _ = texto_do_pdf(baixar(api, url, paulo).content)  # serve também antes do diagnóstico
    assert "Parcial: em andamento" in texto and "<parado> & sem pressão" in texto

    diagnosticar(api, tiago, cid, files={"arquivo": ("laudo.pdf", pdf_de("LAUDO PAGINA UM", "LAUDO PAGINA DOIS"))})
    api.post(f"/api/manutencao/chamados/{cid}/interacoes", data={"texto": "Foto do local"},
             files={"arquivo": ("foto.png", foto(), "image/png")}, headers=paulo)
    diagnosticar(api, tiago, cid, files={"arquivo": ("ruim.pdf", b"%PDF-1.4 isto nao e um pdf")})  # fica de fora
    estado["agora"] = datetime(2026, 10, 20, 15)
    api.post(f"/api/manutencao/chamados/{cid}/concluir", json={"texto": "Pressostato trocado"}, headers=tiago)

    r = baixar(api, url, paulo)
    assert "atendimento-CH-00001.pdf" in r.headers["content-disposition"]
    texto, paginas = texto_do_pdf(r.content)
    for trecho in ("Resolvido", "Pressostato travado", "Pressostato trocado", "laudo.pdf (anexo 1", "LAUDO PAGINA DOIS",
                   "ruim.pdf (guardado no chamado", "Registro fotográfico", "Linha do tempo", "5 h", "Página 1 de"):
        assert trecho in texto, trecho
    _, sem_anexos = texto_do_pdf(baixar(api, url, paulo, anexos=False).content)
    assert paginas == sem_anexos + 2
    assert api.get(url, headers=carla).status_code == 404  # técnica de outra empresa


def test_relatorio_de_atendimento_de_chamado_cancelado_e_texto_longo(api, paulo):
    cid = abrir(api, paulo, descricao="Linha de texto bem comprida. " * 170).json()["id"]
    api.post(f"/api/manutencao/chamados/{cid}/cancelar", json={"motivo": "Aberto em duplicidade"}, headers=paulo)
    texto, paginas = texto_do_pdf(baixar(api, f"/api/manutencao/chamados/{cid}/relatorio", paulo).content)
    assert "Cancelado" in texto and "Aberto em duplicidade" in texto and paginas >= 2


# ---------- checklist ----------


def test_checklist_da_preventiva(api, marta, paulo, tiago):
    r = plano(api, marta, inicio="2026-10-20", itens=[*ITENS, " ", ITENS[0]])
    assert r.json()["itens"] == ITENS  # sem linha em branco nem repetida
    p = agenda(api, tiago)["itens"][0]
    assert p["plano"]["itens"] == ITENS and p["checklist"] is None

    def registrar(respostas):
        return realizar(api, tiago, p["id"], checklist=json.dumps(respostas))

    conformes = [{"item": i, "resultado": "C"} for i in ITENS]
    r = realizar(api, tiago, p["id"])
    assert r.status_code == 422 and "faltam 3 itens" in r.text
    assert "falta 1 item" in registrar(conformes[:2]).text
    assert registrar([*conformes[:2], {"item": ITENS[2], "resultado": "X"}]).status_code == 422
    assert "mudou" in registrar([*conformes, {"item": "Outro", "resultado": "C"}]).text
    r = registrar([*conformes[:2], {"item": ITENS[2], "resultado": "NC"}])
    assert r.status_code == 422 and "Sem vazamentos" in r.text  # não conforme sem dizer por quê

    r = registrar([{"item": ITENS[2], "resultado": "NC", "obs": "Vaza na mangueira"}, *conformes[:2]])
    assert r.status_code == 200, r.text
    feita = r.json()
    assert [i["resultado"] for i in feita["checklist"]] == ["C", "C", "NC"] and feita["nao_conformes"] == 1

    # o registro guarda o texto da época, mesmo se o plano mudar; tirar o checklist do plano é possível
    assert api.patch(f"{PLANOS}/1", json={"itens": []}, headers=marta).json()["itens"] is None
    texto, _ = texto_do_pdf(baixar(api, f"{URL}/{p['id']}/ficha", paulo).content)
    assert "Registro de Manutenção Preventiva" in texto and "Vaza na mangueira" in texto

    assert api.post(f"{URL}/{p['id']}/reabrir", headers=marta).json()["checklist"] is None


def test_ordem_de_servico_para_levar_a_campo(api, marta, tiago, carla):
    plano(api, marta, itens=ITENS)
    pid = agenda(api, tiago)["itens"][0]["id"]
    texto, _ = texto_do_pdf(baixar(api, f"{URL}/{pid}/ficha", tiago).content)
    assert "Ordem de Serviço Preventiva" in texto and ITENS[0] in texto
    assert api.get(f"{URL}/{pid}/ficha", headers=carla).status_code == 404


def test_modelos_de_plano_sao_validos(api, marta, paulo):
    assert api.get("/api/manutencao/modelos-preventiva", headers=paulo).status_code == 403
    modelos = baixar(api, "/api/manutencao/modelos-preventiva", marta).json()
    assert len({m["codigo"] for m in modelos}) == len(modelos) >= 10
    for m in modelos:  # cada um cria um plano sem mudar nada
        campos = {k: m[k] for k in ("titulo", "descricao", "equipamento", "intervalo", "unidade", "tolerancia_dias", "itens")}
        r = plano(api, marta, **campos)
        assert r.status_code == 201 and r.json()["itens"] == m["itens"], r.text


# ---------- cronograma ----------


def test_datas_a_partir_de_qualquer_dia_sao_as_mesmas_do_inicio():
    for intervalo, unidade in ((1, UnidadePeriodo.DIAS), (2, UnidadePeriodo.SEMANAS), (1, UnidadePeriodo.MESES),
                               (7, UnidadePeriodo.MESES)):
        p = PlanoPreventiva(inicio=date(2026, 1, 31), intervalo=intervalo, unidade=unidade, dia_util=False)
        do_inicio = [d for d, _ in zip(ocorrencias(p), range(400))]
        desde = do_inicio[150]
        assert [d for d, _ in zip(ocorrencias(p, desde), range(50))] == do_inicio[150:200]


def test_fim_de_semana_passa_para_a_segunda(api, marta):
    # 24/10/2026 é sábado
    plano(api, marta, inicio="2026-10-24", dia_util=True)
    assert [d for d, _ in datas(api, marta)] == ["2026-10-26", "2026-11-24", "2026-12-24"]
    # rotina diária: sábado e domingo não viram três preventivas na segunda
    plano(api, marta, titulo="Ronda", inicio="2026-10-23", unidade="DIAS", dia_util=True)
    assert [d for d, _ in datas(api, marta, plano_id=2)][:3] == ["2026-10-23", "2026-10-26", "2026-10-27"]
    # desmarcar refaz as datas futuras
    api.patch(f"{PLANOS}/1", json={"dia_util": False}, headers=marta)
    assert datas(api, marta, plano_id=1)[0][0] == "2026-10-24"


def test_reagendar(api, estado, marta, paulo, tiago):
    plano(api, marta)  # 10/10 (atrasada), 10/11, 10/12, 10/01
    pid = agenda(api, paulo)["itens"][1]["id"]

    def mudar(dia, quem=paulo, pid=pid):
        return api.post(f"{URL}/{pid}/reagendar", json={"data": dia, "motivo": "Feriado na unidade"}, headers=quem)

    assert mudar("2026-11-16", tiago).status_code == 403  # quem fiscaliza muda a data, não a empresa
    assert mudar("2026-10-19").status_code == 422  # passado
    assert mudar("2026-12-10").status_code == 409  # já tem uma nesse dia
    r = mudar("2026-11-16")
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["data_prevista"], p["data_original"], p["limite"]) == ("2026-11-16", "2026-11-10", "2026-11-21")
    assert "de 10/11/2026 para 16/11/2026, por Paulo. Motivo: Feriado na unidade" in p["reagendamento"]

    # o plano não recria a data de origem, nem ao abrir as telas nem com o passar do tempo, e mantém a mudança à mão
    esperado = ["2026-10-10", "2026-11-16", "2026-12-10", "2027-01-10"]
    assert [d for d, _ in datas(api, paulo)] == esperado
    ultima = agenda(api, paulo)["itens"][-1]["id"]
    assert mudar("2026-12-28", pid=ultima).status_code == 200  # a última, para antes
    assert [d for d, _ in datas(api, paulo)] == [*esperado[:3], "2026-12-28"]
    estado["hoje"] = date(2026, 11, 12)
    assert [d for d, _ in datas(api, paulo)] == [*esperado[:3], "2026-12-28", "2027-02-10"]
    api.patch(f"{PLANOS}/1", json={"tolerancia_dias": 3, "dia_util": True}, headers=marta)
    assert "2026-11-16" in [d for d, _ in datas(api, paulo)]
    # desativar o plano tira também as reagendadas
    api.patch(f"{PLANOS}/1", json={"ativo": False}, headers=marta)
    assert [d for d, _ in datas(api, paulo)] == ["2026-10-10"]


def test_cronograma_do_ano(api, marta, paulo, tiago, carla):
    plano(api, marta)  # MSI, mensal desde 10/10/2026
    plano(api, marta, "REALIZA CLIMATIZAÇÃO", titulo="Limpeza dos filtros", inicio="2026-10-19", intervalo=3)
    realizar(api, tiago, agenda(api, tiago)["itens"][0]["id"], dia="2026-10-20")
    url = "/api/manutencao/cronograma"

    linhas = baixar(api, url, paulo, ano=2026).json()["linhas"]
    msi = next(x for x in linhas if x["empresa"]["nome"] == "MSI")
    assert [len(m) for m in msi["meses"]] == [0] * 9 + [1, 1, 1] and (msi["total"], msi["realizadas"]) == (3, 1)
    assert msi["meses"][9][0]["situacao"] == "REALIZADA_COM_ATRASO"
    # 2027: janeiro já foi gravado (horizonte de 90 dias); o resto é calculado, sem criar preventivas
    antes = len(agenda(api, paulo)["itens"])
    msi = next(x for x in baixar(api, url, paulo, ano=2027).json()["linhas"] if x["empresa"]["nome"] == "MSI")
    assert [m[0]["data"] for m in msi["meses"]] == [f"2027-{m:02d}-10" for m in range(1, 13)]
    assert msi["meses"][0][0]["preventiva_id"] and msi["meses"][1][0]["preventiva_id"] is None
    assert len(agenda(api, paulo)["itens"]) == antes
    # o técnico vê só a empresa dele
    assert [x["plano"]["titulo"] for x in baixar(api, url, carla, ano=2027).json()["linhas"]] == ["Limpeza dos filtros"]

    r = baixar(api, f"{url}/relatorio", paulo, ano=2026)
    assert "cronograma-preventivas-2026.pdf" in r.headers["content-disposition"]
    texto, _ = texto_do_pdf(r.content)
    assert "Cronograma de Manutenção Preventiva 2026" in texto and "10 R*" in texto and "Limpeza dos filtros" in texto
    ws = load_workbook(BytesIO(baixar(api, f"{url}/relatorio", paulo, ano=2026, formato="xlsx").content)).active
    assert ws["B2"].value and ws.max_column == 18
    texto, _ = texto_do_pdf(baixar(api, f"{url}/relatorio", paulo, ano=2020).content)
    assert "Nenhum plano" in texto


# ---------- relatório do período ----------


def test_relatorio_das_preventivas_do_periodo(api, marta, paulo, tiago, carla):
    plano(api, marta, titulo="=1+1 rotina")  # texto que o Excel leria como fórmula
    plano(api, marta, "REALIZA CLIMATIZAÇÃO", titulo="Limpeza dos filtros", inicio="2026-10-19")
    realizar(api, carla, agenda(api, carla)["itens"][0]["id"], dia="2026-10-20", observacao="Filtros lavados")
    url = f"{URL}/relatorio"

    texto, _ = texto_do_pdf(baixar(api, url, paulo, de="2026-10-01", ate="2026-10-31").content)
    for trecho in ("01/10/2026 a 31/10/2026", "Previsto x realizado por empresa", "Limpeza dos filtros", "Filtros lavados",
                   "aguardando ateste", "50%"):
        assert trecho in texto, trecho
    wb = load_workbook(BytesIO(baixar(api, url, paulo, de="2026-10-01", ate="2026-10-31", formato="xlsx").content))
    ws = wb["Preventivas"]
    assert ws.max_row == 3 and ws["D2"].value == "=1+1 rotina" and ws["D2"].data_type == "s"
    assert wb["Resumo"]["I7"].value == 0.5  # total: 1 de 2

    # o técnico só recebe o da empresa dele; o filtro de situação vale para a lista
    texto, _ = texto_do_pdf(baixar(api, url, tiago).content)
    assert "Limpeza dos filtros" not in texto
    texto, _ = texto_do_pdf(baixar(api, url, paulo, situacao="NAO_REALIZADA").content)
    assert "Nenhuma preventiva neste período" in texto
    assert api.get(url, params={"formato": "doc"}, headers=paulo).status_code == 422


def test_relatorios_exigem_o_modulo(api, ana):
    for url in (f"{URL}/relatorio", "/api/manutencao/cronograma?ano=2026", "/api/manutencao/cronograma/relatorio?ano=2026",
                "/api/manutencao/chamados/1/relatorio"):
        assert api.get(url, headers=ana).status_code == 403


# ---------- contagem em dias e horas ----------


def test_contagem_aponta_dias_e_nao_so_horas(api, paulo):
    for horas, texto in ((0, "0 min"), (0.25, "15 min"), (6.5, "6 h 30 min"), (23.99, "23 h 59 min"), (23.995, "1 dia"),
                         (24, "1 dia"), (25.5, "1 dia 1 h 30 min"), (48.5, "2 dias 30 min"), (72, "3 dias"),
                         (-77, "3 dias 5 h")):
        assert regras.texto_horas(horas) == texto
    assert [regras.texto_prazo_horas(h) for h in (12, 24, 36)] == ["12 h", "1 dia (24 h)", "1 dia 12 h (36 h)"]
    # no registro da abertura
    c = abrir(api, paulo).json()
    assert "diagnóstico: 1 dia (24 h), em tempo corrido, até 21/10/2026 10:00." in c["interacoes"][0]["texto"]
