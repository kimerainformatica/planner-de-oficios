"""Cargos da unidade: a lista (41 cargos em 7 grupos, com os nomes da folha de pagamento), o que o servidor aceita ao
salvar, o registro no conselho que cada cargo exige e o cargo nos documentos."""

from app.services import cargos

GRUPOS = ["Direção e gerência", "Administrativo", "Tecnologia da informação", "Enfermagem e qualidade", "Atendimento",
          "Assistência médica", "Assistência odontológica"]


def _id(api, master, login):
    return next(u["id"] for u in api.get("/api/usuarios", headers=master).json() if u["login"] == login)


def _entrar(api, login):
    r = api.post("/api/auth/login", data={"username": login, "password": f"senha-{login}"})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_lista_de_cargos(api, master, admin, ana):
    r = api.get("/api/usuarios/cargos", headers=master)
    assert r.status_code == 200, r.text
    lista = r.json()
    assert len(lista) == 41
    assert list(dict.fromkeys(c["grupo"] for c in lista)) == GRUPOS  # na ordem, cada grupo num bloco só
    assert lista[0] == {"valor": "diretor", "rotulo": "Diretor(a)", "rotulo_padrao": "Diretor(a)",
                        "grupo": "Direção e gerência", "conselhos": []}
    assert {"valor": "dentista_clinica_geral", "rotulo": "Cirurgião(ã)-Dentista – Clínica Geral",
            "rotulo_padrao": "Cirurgião(ã)-Dentista – Clínica Geral", "grupo": "Assistência odontológica",
            "conselhos": ["CRO"]} in lista
    por_valor = {c["valor"]: c for c in lista}
    assert por_valor["enfermeiro"]["conselhos"] == ["COREN"]
    assert por_valor["medico"]["conselhos"] == ["CRM"]
    assert por_valor["auxiliar_bucal"]["conselhos"] == ["CRO"]
    assert por_valor["tecnico_radiologia"]["conselhos"] == ["CRTR"]
    assert por_valor["direcao_tecnica"]["conselhos"] == ["CRO", "CRM", "COREN"]
    assert por_valor["diretor"]["conselhos"] == [] and por_valor["recepcionista"]["conselhos"] == []
    assert max(len(c["valor"]) for c in lista) == 24
    # quem cadastra usuários usa a lista; o usuário comum não
    assert api.get("/api/usuarios/cargos", headers=admin).status_code == 200
    assert api.get("/api/usuarios/cargos", headers=ana).status_code == 403


def test_dentistas_saem_do_catalogo_de_especialidades(monkeypatch):
    dentistas = [c for c in cargos.CARGOS if c.valor.startswith("dentista_")]
    assert [c.valor for c in dentistas] == [f"dentista_{e.id.replace('-', '_')}" for e in cargos.ESPECIALIDADES]
    assert dentistas[-1].rotulo == "Cirurgião(ã)-Dentista – Sorrir Móvel"
    nova = cargos.Especialidade("implantodontia", "Implantodontia")
    monkeypatch.setattr(cargos, "ESPECIALIDADES", (*cargos.ESPECIALIDADES, nova))
    assert cargos.cargos_de_dentista()[-1] == ("dentista_implantodontia", "Cirurgião(ã)-Dentista – Implantodontia")
    assert cargos.conselhos_exigidos("dentista_implantodontia") == ("CRO",)  # a especialidade nova já exige o CRO


def test_o_que_o_servidor_aceita_ao_salvar(api, master):
    base = {"senha": "12345678", "modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}]}
    r = api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "cargo": "enfermeira_cme", **base},
                 headers=master)
    assert r.status_code == 201, r.text
    assert (r.json()["cargo"], r.json()["cargo_rotulo"]) == ("enfermeira_cme", "Enfermeiro(a) do CME")
    lia = r.json()["id"]

    r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "cargo": "Enfermeira", **base}, headers=master)
    assert r.status_code == 422 and "Cargo inválido" in r.text
    r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "cargo": "", **base}, headers=master)
    assert r.status_code == 201 and r.json()["cargo"] is None  # sem cargo definido

    rota = f"/api/usuarios/{lia}"
    assert api.patch(rota, json={"cargo": "x" * 50}, headers=master).status_code == 422
    assert api.patch(rota, json={"nome": "Lia Souza"}, headers=master).json()["cargo"] == "enfermeira_cme"  # ausente
    r = api.patch(rota, json={"cargo": "coordenacao_ti"}, headers=master).json()
    assert (r["cargo"], r["cargo_rotulo"]) == ("coordenacao_ti", "Coordenador(a) de Informática")
    assert api.patch(rota, json={"cargo": None}, headers=master).json()["cargo"] is None  # null apaga
    api.patch(rota, json={"cargo": "recepcionista"}, headers=master)
    assert api.patch(rota, json={"cargo": ""}, headers=master).json()["cargo"] is None  # vazio apaga

    historico = api.get("/api/auditoria", params={"acao": "USUARIO_ALTERADO"}, headers=master)
    assert historico.status_code == 200, historico.text
    assert "Coordenador(a) de Informática" in historico.text  # o histórico mostra o nome do cargo


def test_registro_no_conselho_no_cadastro(api, master):
    base = {"senha": "12345678", "modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}]}
    coren = {"conselho": "coren", "numero": " 123.456 ", "uf": "ma"}
    r = api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "cargo": "enfermeiro", "registro": coren, **base},
                 headers=master)
    assert r.status_code == 201, r.text
    lia = r.json()
    assert (lia["conselho"], lia["conselho_numero"], lia["conselho_uf"]) == ("COREN", "123.456", "MA")
    assert lia["conselho_registro"] == "COREN-MA 123.456" and lia["conselho_pendente"] is False
    assert lia["conselhos_exigidos"] == ["COREN"]

    # o conselho tem de valer para o cargo; os três campos vão juntos; UF e conselho da lista
    r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "cargo": "enfermeiro",
                                        "registro": {"conselho": "CRO", "numero": "1", "uf": "MA"}, **base}, headers=master)
    assert r.status_code == 422 and "COREN" in r.text
    for errado, texto in (({"conselho": "COREN", "numero": "1"}, "conselho, o número e a UF"),
                          ({"conselho": "XYZ", "numero": "1", "uf": "MA"}, "Conselho inválido"),
                          ({"conselho": "COREN", "numero": "1", "uf": "ZZ"}, "UF do registro inválida"),
                          ({"conselho": "COREN", "numero": "abc", "uf": "MA"}, "Número do registro inválido")):
        r = api.post("/api/usuarios", json={"nome": "Eva", "login": "eva", "registro": errado, **base}, headers=master)
        assert r.status_code == 422 and texto in r.text, (errado, r.text)

    # sem registro o cadastro é aceito, mas fica pendente (a pessoa informa no primeiro acesso)
    r = api.post("/api/usuarios", json={"nome": "Davi", "login": "davi", "cargo": "dentista_ortodontia", **base},
                 headers=master)
    assert r.status_code == 201 and r.json()["conselho_pendente"] is True

    # trocar de cargo não apaga o registro: para um cargo que pede outro conselho, volta a ficar pendente
    r = api.patch(f"/api/usuarios/{lia['id']}", json={"cargo": "medico"}, headers=master).json()
    assert r["conselho_registro"] == "COREN-MA 123.456" and r["conselho_pendente"] is True
    r = api.patch(f"/api/usuarios/{lia['id']}", json={"registro": {"conselho": "CRM", "numero": "9876", "uf": "MA"}},
                  headers=master).json()
    assert r["conselho_registro"] == "CRM-MA 9876" and r["conselho_pendente"] is False
    r = api.patch(f"/api/usuarios/{lia['id']}", json={"registro": {"conselho": "", "numero": "", "uf": ""}},
                  headers=master).json()
    assert r["conselho_registro"] is None and r["conselho_pendente"] is True  # os três vazios apagam
    historico = api.get("/api/auditoria", params={"acao": "USUARIO_ALTERADO"}, headers=master).text
    assert "CRM-MA 9876" in historico and "registro no conselho" in historico


def test_master_renomeia_um_cargo(api, master, admin, ana):
    """O MASTER muda o nome; o código fica, então quem tem o cargo continua com ele, já com o nome novo."""
    ana_id = _id(api, master, "ana")
    acesso = {"modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}, {"modulo": "DOCUMENTOS", "perfil": "CLIENTE"}]}
    api.patch(f"/api/usuarios/{ana_id}", json={"cargo": "analista_operacional", **acesso}, headers=master)
    antigo = api.post("/api/documentos", json={"tipo": "MEMORANDO"}, headers=_entrar(api, "ana")).json()

    rota = "/api/usuarios/cargos/analista_operacional"
    r = api.put(rota, json={"rotulo": "  Analista   de Operações "}, headers=master)
    assert r.status_code == 200, r.text
    assert r.json() == {"valor": "analista_operacional", "rotulo": "Analista de Operações",
                        "rotulo_padrao": "Analista Operacional", "grupo": "Administrativo", "conselhos": []}
    por_valor = {c["valor"]: c for c in api.get("/api/usuarios/cargos", headers=admin).json()}
    assert por_valor["analista_operacional"]["rotulo"] == "Analista de Operações"
    usuario = next(u for u in api.get("/api/usuarios", headers=master).json() if u["id"] == ana_id)
    assert (usuario["cargo"], usuario["cargo_rotulo"]) == ("analista_operacional", "Analista de Operações")
    ana = _entrar(api, "ana")
    assert api.get("/api/auth/me", headers=ana).json()["cargo_rotulo"] == "Analista de Operações"
    # documento novo leva o nome novo; o já criado guarda o da época
    assert api.post("/api/documentos", json={"tipo": "MEMORANDO"}, headers=ana).json()["elaborador_cargo"] == \
        "Analista de Operações"
    assert api.get(f"/api/documentos/{antigo['id']}", headers=ana).json()["elaborador_cargo"] == "Analista Operacional"
    # o nome novo também vale para converter texto escrito à mão
    assert cargos.do_texto("Analista de Operações") == "analista_operacional"

    historico = api.get("/api/auditoria", params={"acao": "CARGO_RENOMEADO"}, headers=master).text
    assert "Analista Operacional" in historico and "Analista de Operações" in historico

    # só o MASTER; nome repetido, vazio demais ou comprido demais é recusado; cargo fora da lista não existe
    assert api.put(rota, json={"rotulo": "Outro"}, headers=admin).status_code == 403
    assert api.put(rota, json={"rotulo": "Outro"}, headers=ana).status_code == 403
    r = api.put(rota, json={"rotulo": "recepcionista"}, headers=master)
    assert r.status_code == 409 and "Recepcionista" in r.text
    assert api.put(rota, json={"rotulo": "x"}, headers=master).status_code == 422
    assert api.put(rota, json={"rotulo": "x" * 121}, headers=master).status_code == 422
    assert api.put("/api/usuarios/cargos/secretaria", json={"rotulo": "Secretária"}, headers=master).status_code == 404

    # vazio (ou o próprio nome padrão) volta ao padrão
    r = api.put(rota, json={"rotulo": ""}, headers=master)
    assert r.status_code == 200 and r.json()["rotulo"] == "Analista Operacional"
    assert api.put(rota, json={"rotulo": "Analista X"}, headers=master).json()["rotulo"] == "Analista X"
    assert api.put(rota, json={"rotulo": "Analista Operacional"}, headers=master).json()["rotulo"] == \
        "Analista Operacional"


def test_cargo_nao_da_acesso(api, master):
    """O cargo só identifica a pessoa: aparece no próprio cadastro (menu) e não muda os módulos."""
    r = api.patch(f"/api/usuarios/{_id(api, master, 'ana')}", json={"cargo": "direcao_administrativa"}, headers=master)
    assert [a["modulo"] for a in r.json()["modulos"]] == ["OFICIOS"] and r.json()["perfil"] == "CLIENTE"
    ana = _entrar(api, "ana")
    assert api.get("/api/auth/me", headers=ana).json()["cargo_rotulo"] == "Diretor(a) Administrativo(a)"
    assert api.get("/api/usuarios/cargos", headers=ana).status_code == 403


def test_o_documento_leva_o_nome_do_cargo(api, master):
    acesso = {"modulos": [{"modulo": "OFICIOS", "perfil": "CLIENTE"}, {"modulo": "DOCUMENTOS", "perfil": "CLIENTE"}]}
    for login, cargo in (("ana", "gerencia_operacional"), ("bruno", "dentista_pne")):
        r = api.patch(f"/api/usuarios/{_id(api, master, login)}", json={"cargo": cargo, **acesso}, headers=master)
        assert r.status_code == 200, r.text
    ana = _entrar(api, "ana")
    doc = api.post("/api/documentos", json={"tipo": "MEMORANDO"}, headers=ana).json()
    assert doc["elaborador_cargo"] == "Gerente Operacional"
    bruno = next(p for p in api.get("/api/documentos/assinantes", headers=ana).json() if p["nome"] == "Bruno")
    assert bruno["cargo"] == "Cirurgião(ã)-Dentista – Pacientes com Necessidades Especiais"
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"validador_id": bruno["id"]}, headers=ana).json()
    assert doc["validador_cargo"] == "Cirurgião(ã)-Dentista – Pacientes com Necessidades Especiais"


def test_cargo_escrito_a_mao_vira_codigo():
    """A migração 0022 converteu o texto livre de antes; o mesmo serve para os nomes da folha de pagamento."""
    assert cargos.do_texto("TEC. INFORMATICA") == "tecnico_informatica"
    assert cargos.do_texto("GERENTE OPERACIONAL") == "gerencia_operacional"
    assert cargos.do_texto("Coordenadora da Qualidade") == "coordenacao_qualidade"
    assert cargos.do_texto("Supervisor de T.I.") == "supervisao_ti"
    assert cargos.do_texto("ASB") == "auxiliar_bucal"
    assert cargos.do_texto("Dentista - Clínica Geral") == "dentista_clinica_geral"
    assert cargos.do_texto("Direção Técnica") == "direcao_tecnica"
    assert cargos.do_texto("Coordenação de RH") == "coordenacao_rh"
    assert cargos.do_texto("Secretária") is None
    assert cargos.do_texto("CIRURGIAO DENTISTA") is None  # não diz a especialidade: fica vazio
    folha = {
        "DIRETOR (A)": "diretor", "AUXILIAR ADMINISTRATIVO": "auxiliar_administrativo",
        "ANALISTA ADMINISTRATIVO": "analista_administrativo", "SUPERVISOR(A) DE SUPRIMENTOS": "supervisao_suprimentos",
        "ENFERMEIRO (A)": "enfermeiro", "ANALISTA DE PRESTACAO DE CONTAS": "prestacao_contas",
        "AUXILIAR EM SAUDE BUCAL": "auxiliar_bucal", "COORDENADOR (A) DE FATURAMENTO": "coordenacao_faturamento",
        "TECNICO DE INFORMATICA": "tecnico_informatica", "SUPERVISOR (A) DE INFORMATICA": "supervisao_ti",
        "COORDENADOR DE RECURSOS HUMANOS": "coordenacao_rh", "ANALISTA OPERACIONAL": "analista_operacional",
    }
    assert {texto: cargos.do_texto(texto) for texto in folha} == folha
