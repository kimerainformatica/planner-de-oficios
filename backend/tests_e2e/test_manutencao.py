"""Manutenções Integradas pelas telas: diagnóstico no modelo do sistema, conclusão, cronograma e preventivas.

E2E_FOTOS=<pasta> guarda uma imagem de cada tela.
"""

import os
import re
from datetime import date, datetime, timedelta

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Chamado, EmpresaManutencao, Modulo, Perfil, StatusChamado, Usuario, UsuarioModulo
from app.seguranca import gerar_hash_senha
from app.services import manutencao

HOJE = date.today()


def foto(page: Page, nome: str) -> None:
    if pasta := os.environ.get("E2E_FOTOS"):
        page.wait_for_timeout(500)
        page.screenshot(path=f"{pasta}/tela-{nome}.png", full_page=True)


@pytest.fixture(scope="module")
def equipe(servidor, url_banco):
    """Um administrador do módulo, um operacional e um técnico da MSI."""
    engine = create_engine(url_banco)
    with Session(engine) as db:
        if not db.query(EmpresaManutencao).count():
            manutencao.semear_empresas(db)
            db.flush()
        msi = db.query(EmpresaManutencao).filter_by(nome="MSI").one()
        for nome, login, perfil, cpf in (("Marta", "marta", Perfil.ADMIN, "12345678909"),
                                         ("Paulo", "paulo", Perfil.CLIENTE, "98765432100"),
                                         ("Tiago", "tiago", Perfil.TECNICO, None)):
            db.add(Usuario(nome=nome, login=login, senha_hash=gerar_hash_senha(f"senha-{login}"), cpf=cpf, modulos=[
                UsuarioModulo(modulo=Modulo.MANUTENCAO, perfil=perfil, empresa=msi if perfil == Perfil.TECNICO else None)]))
        db.commit()
    engine.dispose()


@pytest.fixture
def como(servidor, equipe, nova_pagina):
    """Abre uma página já com a sessão da pessoa."""

    def abrir(login: str, caminho: str, **tela) -> Page:
        page = nova_pagina(**tela)
        r = page.request.post(f"{servidor}/api/auth/login", form={"username": login, "password": f"senha-{login}"})
        assert r.ok, r.text()
        token = r.json()["access_token"]
        page.add_init_script(f"localStorage.setItem('planner.token', '{token}')")
        page.sessao = {"Authorization": f"Bearer {token}"}
        page.goto(f"{servidor}{caminho}")
        return page

    return abrir


def chamado(page: Page, servidor: str, titulo: str) -> int:
    ha = datetime.now().replace(microsecond=0)
    empresas = page.request.get(f"{servidor}/api/manutencao/empresas", headers=page.sessao).json()
    msi = next(e["id"] for e in empresas if e["nome"] == "MSI")
    r = page.request.post(f"{servidor}/api/manutencao/chamados", headers=page.sessao, data={
        "titulo": titulo, "descricao": "Não arma desde cedo.", "empresa_id": msi, "local": "Casa de máquinas",
        "equipamento": "Compressor Schulz", "ocorrido_em": ha.isoformat()})
    assert r.status == 201, r.text()
    return r.json()["id"]


def test_do_relatorio_a_conclusao(como, servidor):
    paulo = como("paulo", "/manutencao/chamados")
    cid = chamado(paulo, servidor, "Compressor não liga")

    tiago = como("tiago", f"/manutencao/chamados/{cid}")
    tiago.get_by_role("button", name="Relatório no modelo do sistema").click()
    tiago.get_by_label("Diagnóstico *", exact=True).fill("Pressostato travado")
    tiago.get_by_label("Serviço executado").fill("Pressostato ajustado e testado")
    foto(tiago, "relatorio")
    # O que foi digitado volta se a página fechar
    tiago.reload()
    expect(tiago.get_by_text("Recuperamos o que você tinha digitado antes.")).to_be_visible()
    expect(tiago.get_by_label("Diagnóstico *", exact=True)).to_have_value("Pressostato travado")
    tiago.get_by_label("Situação do equipamento").select_option("OPERANDO_COM_RESTRICAO")
    tiago.get_by_label("Recomendações").fill("Trocar o pressostato")
    tiago.get_by_role("button", name="Registrar diagnóstico").click()
    expect(tiago.get_by_text("Relatório do sistema RT-")).to_be_visible()
    assert tiago.evaluate("Object.keys(localStorage).filter(k => k.startsWith('diagnostico-')).length") == 0

    # A conclusão começa com o que está no relatório e pede o que ficou pendente
    tiago.get_by_role("button", name="Concluir", exact=True).click()
    janela = tiago.get_by_role("dialog")
    expect(janela.get_by_label("O que foi feito *")).to_have_value("Pressostato ajustado e testado")
    expect(janela.get_by_label("Situação final do equipamento")).to_have_value("OPERANDO_COM_RESTRICAO")
    janela.get_by_text("Resolvido provisoriamente").click()
    expect(janela.get_by_label("O que ficou pendente *")).to_have_value("Trocar o pressostato")
    foto(tiago, "concluir")
    janela.get_by_role("button", name="Concluir chamado").click()
    secao = tiago.locator(".secao-conclusao")
    expect(secao).to_contain_text("Resolvido provisoriamente")
    expect(secao).to_contain_text("Trocar o pressostato")
    with tiago.expect_download() as baixado:
        tiago.get_by_role("button", name="Relatório (PDF)").click()
    assert baixado.value.suggested_filename == f"atendimento-CH-{cid:05d}.pdf"
    foto(tiago, "concluido")


def test_contagem_em_dias_e_horas(como, servidor, url_banco):
    paulo = como("paulo", "/manutencao/chamados")
    atrasado, em_execucao = chamado(paulo, servidor, "Autoclave parada"), chamado(paulo, servidor, "Cadeira sem água")
    agora = datetime.now().replace(second=0, microsecond=0)
    engine = create_engine(url_banco)
    with Session(engine) as db:
        a, e = db.get(Chamado, atrasado), db.get(Chamado, em_execucao)
        a.aberto_em, a.prazo_em = agora - timedelta(days=4, hours=2), agora - timedelta(days=3, hours=2)
        e.aberto_em, e.prazo_em = agora - timedelta(days=9), agora - timedelta(days=8)
        e.diagnosticado_em, e.status = agora - timedelta(days=7, hours=5), StatusChamado.EM_ATENDIMENTO
        db.commit()
    engine.dispose()

    marta = como("marta", "/manutencao/quadro")
    expect(marta.get_by_text(re.compile(r"atrasado há 3 dias 2 h"))).to_be_visible()
    expect(marta.get_by_text(re.compile(r"em execução há 7 dias 5 h"))).to_be_visible()
    foto(marta, "quadro-dias")
    marta.goto(f"{servidor}/manutencao/chamados/{em_execucao}")
    expect(marta.get_by_text("Prazo do diagnóstico · 1 dia (24 h)")).to_be_visible()
    expect(marta.get_by_text(re.compile(r"1 dia 19 h após a abertura")).first).to_be_visible()
    foto(marta, "chamado-dias")
    celular = como("marta", "/manutencao/quadro", largura=390, altura=844, celular=True)
    expect(celular.get_by_text(re.compile(r"atrasado há 3 dias 2 h"))).to_be_visible()
    foto(celular, "quadro-dias-celular")


def test_preventivas_do_plano_ao_cronograma(como, servidor):
    marta = como("marta", "/manutencao/preventivas")
    marta.get_by_role("button", name="Novo plano").click()
    janela = marta.get_by_role("dialog")
    janela.get_by_label("Começar de um modelo").select_option(label="Preventiva dos compressores")
    expect(janela.get_by_label("Rotina *")).to_have_value("Preventiva dos compressores")
    janela.get_by_label("Empresa técnica *").select_option(label="MSI")
    janela.get_by_label("Checklist (um item por linha)").fill("Reservatório drenado\nFiltros limpos")
    foto(marta, "plano")
    janela.get_by_role("button", name="Criar plano").click()
    expect(janela).to_be_hidden()

    tiago = como("tiago", "/manutencao/preventivas")
    tiago.get_by_role("button", name="Registrar").first.click()
    janela = tiago.get_by_role("dialog")
    janela.get_by_role("button", name="Marcar os que faltam como conformes").click()
    janela.get_by_role("radiogroup", name="Filtros limpos").get_by_label("Não conforme", exact=True).check()
    janela.get_by_label("O que foi encontrado em: Filtros limpos").fill("Filtro rasgado")
    foto(tiago, "checklist")
    janela.get_by_role("button", name="Registrar realização").click()
    expect(tiago.get_by_text("1 item não conforme")).to_be_visible()
    foto(tiago, "agenda")

    # A seguinte muda de data, com o motivo
    proxima = (HOJE.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    marta.goto(f"{servidor}/manutencao/preventivas?mes={proxima}")
    marta.get_by_role("button", name="Detalhes da PV-").first.click()
    janela = marta.get_by_role("dialog")
    janela.get_by_role("button", name="Reagendar").click()
    nova = date.fromisoformat(janela.get_by_label("Nova data *").input_value()) + timedelta(days=1)
    janela.get_by_label("Nova data *").fill(nova.isoformat())
    janela.get_by_label("Motivo da mudança *").fill("Feriado")
    janela.get_by_role("button", name="Confirmar nova data").click()
    expect(janela).to_be_hidden()

    marta.get_by_role("button", name="Cronograma").click()
    expect(marta.get_by_role("row", name="Preventiva dos compressores")).to_be_visible()
    foto(marta, "cronograma")
    for botao, nome in (("PDF", f"cronograma-preventivas-{HOJE.year}.pdf"), ("Excel", f"cronograma-preventivas-{HOJE.year}.xlsx")):
        with marta.expect_download() as baixado:
            marta.get_by_role("button", name=botao, exact=True).click()
        assert baixado.value.suggested_filename == nome
    marta.get_by_role("button", name="Próximo ano").click()
    expect(marta.locator("td .cel-PROJETADA").first).to_be_visible()
    foto(marta, "cronograma-proximo")
    marta.get_by_role("button", name="Ano anterior").click()
    marta.get_by_role("button", name="Abrir a agenda do mês").first.click()
    expect(marta.get_by_role("button", name="Agenda", exact=True)).to_have_class("ativo")


def test_telas_no_celular_e_no_escuro(como):
    page = como("marta", "/manutencao/preventivas?aba=cronograma", largura=390, altura=844, celular=True)
    expect(page.locator(".cronograma")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")  # só a tabela rola, não a página
    foto(page, "celular-cronograma")
    page = como("marta", "/manutencao/preventivas?aba=cronograma", tema="dark")
    expect(page.locator(".cronograma")).to_be_visible()
    foto(page, "escuro-cronograma")
