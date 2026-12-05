"""Cargos da unidade: a lista (34 cargos em 6 grupos), o que o servidor aceita ao salvar e o cargo nos documentos."""

from app.services import cargos

GRUPOS = ["Direção e gerência", "Administrativo", "Tecnologia da informação", "Qualidade e enfermagem", "Atendimento",
          "Assistência odontológica"]


def _id(api, master, login):
    return next(u["id"] for u in api.get("/api/usuarios", headers=master).json() if u["login"] == login)


def _entrar(api, login):
    r = api.post("/api/auth/login", data={"username": login, "password": f"senha-{login}"})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_lista_de_cargos(api, master, admin, ana):
    r = api.get("/api/usuarios/cargos", headers=master)
    assert r.status_code == 200, r.text
    lista = r.json()
    assert len(lista) == 34
    assert list(dict.fromkeys(c["grupo"] for c in lista)) == GRUPOS  # na ordem, cada grupo num bloco só
    assert lista[0] == {"valor": "direcao_tecnica", "rotulo": "Direção Técnica", "grupo": "Direção e gerência"}
    assert {"valor": "dentista_clinica_geral", "rotulo": "Dentista – Clínica Geral",
            "grupo": "Assistência odontológica"} in lista
    assert max(len(c["valor"]) for c in lista) == 24
    # quem cadastra usuários usa a lista; o usuário comum não
    assert api.get("/api/usuarios/cargos", headers=admin).status_code == 200
    assert api.get("/api/usuarios/cargos", headers=ana).status_code == 403


def test_dentistas_saem_do_catalogo_de_especialidades(monkeypatch):
    dentistas = [c for c in cargos.CARGOS if c.valor.startswith("dentista_")]
    assert [c.valor for c in dentistas] == [f"dentista_{e.id.replace('-', '_')}" for e in cargos.ESPECIALIDADES]
    assert dentistas[-1].rotulo == "Dentista – Sorrir Móvel"
    nova = cargos.Especialidade("implantodontia", "Implantodontia")
    monkeypatch.setattr(cargos, "ESPECIALIDADES", (*cargos.ESPECIALIDADES, nova))
    assert cargos.cargos_de_dentista()[-1] == ("dentista_implantodontia", "Dentista – Implantodontia")


def test_o_que_o_servidor_aceita_ao_salvar(api, master):
    base = {"senha": "12345678", "modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}]}
    r = api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "cargo": "enfermeira_cme", **base},
                 headers=master)
    assert r.status_code == 201, r.text
    assert (r.json()["cargo"], r.json()["cargo_rotulo"]) == ("enfermeira_cme", "Enfermeira do CME")
    lia = r.json()["id"]

    r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "cargo": "Enfermeira", **base}, headers=master)
    assert r.status_code == 422 and "Cargo inválido" in r.text
    r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "cargo": "", **base}, headers=master)
    assert r.status_code == 201 and r.json()["cargo"] is None  # sem cargo definido

    rota = f"/api/usuarios/{lia}"
    assert api.patch(rota, json={"cargo": "x" * 50}, headers=master).status_code == 422
    assert api.patch(rota, json={"nome": "Lia Souza"}, headers=master).json()["cargo"] == "enfermeira_cme"  # ausente
    r = api.patch(rota, json={"cargo": "coordenacao_ti"}, headers=master).json()
    assert (r["cargo"], r["cargo_rotulo"]) == ("coordenacao_ti", "Coordenação de T.I")
    assert api.patch(rota, json={"cargo": None}, headers=master).json()["cargo"] is None  # null apaga
    api.patch(rota, json={"cargo": "recepcionista"}, headers=master)
    assert api.patch(rota, json={"cargo": ""}, headers=master).json()["cargo"] is None  # vazio apaga

    historico = api.get("/api/auditoria", params={"acao": "USUARIO_ALTERADO"}, headers=master)
    assert historico.status_code == 200, historico.text
    assert "Coordenação de T.I" in historico.text  # o histórico mostra o nome do cargo


def test_cargo_nao_da_acesso(api, master):
    """O cargo só identifica a pessoa: aparece no próprio cadastro (menu) e não muda os módulos."""
    r = api.patch(f"/api/usuarios/{_id(api, master, 'ana')}", json={"cargo": "direcao_tecnica"}, headers=master)
    assert [a["modulo"] for a in r.json()["modulos"]] == ["OFICIOS"] and r.json()["perfil"] == "CLIENTE"
    ana = _entrar(api, "ana")
    assert api.get("/api/auth/me", headers=ana).json()["cargo_rotulo"] == "Direção Técnica"
    assert api.get("/api/usuarios/cargos", headers=ana).status_code == 403


def test_o_documento_leva_o_nome_do_cargo(api, master):
    acesso = {"modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}, {"modulo": "DOCUMENTOS", "perfil": "CLIENTE"}]}
    for login, cargo in (("ana", "gerencia_operacional"), ("bruno", "dentista_pne")):
        r = api.patch(f"/api/usuarios/{_id(api, master, login)}", json={"cargo": cargo, **acesso}, headers=master)
        assert r.status_code == 200, r.text
    ana = _entrar(api, "ana")
    doc = api.post("/api/documentos", json={"tipo": "MEMORANDO"}, headers=ana).json()
    assert doc["elaborador_cargo"] == "Gerência Operacional"
    bruno = next(p for p in api.get("/api/documentos/assinantes", headers=ana).json() if p["nome"] == "Bruno")
    assert bruno["cargo"] == "Dentista – Pacientes com Necessidades Especiais"
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"validador_id": bruno["id"]}, headers=ana).json()
    assert doc["validador_cargo"] == "Dentista – Pacientes com Necessidades Especiais"


def test_cargo_antigo_escrito_a_mao_vira_codigo():
    """A migração 0022 converte o texto livre de antes."""
    assert cargos.do_texto("TEC. INFORMATICA") == "tecnico_informatica"
    assert cargos.do_texto("GERENTE OPERACIONAL") == "gerencia_operacional"
    assert cargos.do_texto("Coordenadora da Qualidade") == "coordenacao_qualidade"
    assert cargos.do_texto("Supervisor de T.I.") == "supervisao_ti"
    assert cargos.do_texto("ASB") == "auxiliar_bucal"
    assert cargos.do_texto("Dentista - Clínica Geral") == "dentista_clinica_geral"
    assert cargos.do_texto("Enfermeira") is None  # não diz qual: fica vazio
    assert cargos.do_texto("Secretária") is None
