"""Primeiro acesso: a senha criada ou redefinida por um administrador é provisória, quem tem um cargo da saúde
informa o registro no conselho (CRO, COREN, CRM…) e quem não tem CPF no cadastro informa o CPF (2.10). Até concluir,
o resto da API fica fechado."""

from tests.conftest import CPF_TESTE, cpf_de_teste

ACESSO = [{"modulo": "OFICIOS", "perfil": "CLIENTE"}]
CPF_LIA = cpf_de_teste(500000001)


def _login(api, login, senha):
    return api.post("/api/auth/login", data={"username": login, "password": senha})


def _cab(token):
    return {"Authorization": f"Bearer {token}"}


def _criar(api, master, login, **extra):
    r = api.post("/api/usuarios", json={"nome": login.title(), "login": login, "senha": "provisoria-1",
                                        "modulos": ACESSO, **extra}, headers=master)
    assert r.status_code == 201, r.text
    return r.json()


def test_senha_provisoria_obriga_a_troca(api, master):
    novo = _criar(api, master, "lia")
    assert novo["trocar_senha"] is True

    r = _login(api, "lia", "provisoria-1")
    assert r.status_code == 200 and r.json()["usuario"]["trocar_senha"] is True
    lia = _cab(r.json()["access_token"])
    assert api.get("/api/auth/me", headers=lia).status_code == 200  # a tela de primeiro acesso usa
    r = api.get("/api/oficios", headers=lia)
    assert r.status_code == 403 and "troque a senha provisória" in r.text
    assert api.get("/api/modulos", headers=lia).status_code == 403

    rota = "/api/auth/primeiro-acesso"
    assert api.post(rota, json={"senha_atual": "provisoria-1"}, headers=lia).status_code == 422  # falta a nova
    r = api.post(rota, json={"senha_atual": "errada", "senha_nova": "minha-senha-1", "cpf": CPF_LIA}, headers=lia)
    assert r.status_code == 400 and "senha atual" in r.text
    r = api.post(rota, json={"senha_atual": "provisoria-1", "senha_nova": "provisoria-1", "cpf": CPF_LIA}, headers=lia)
    assert r.status_code == 422 and "diferente" in r.text
    assert api.post(rota, json={"senha_atual": "provisoria-1", "senha_nova": "curta"}, headers=lia).status_code == 422

    r = api.post(rota, json={"senha_atual": "provisoria-1", "senha_nova": "minha-senha-1"}, headers=lia)
    assert r.status_code == 422 and "CPF" in r.text  # o cadastro não tem o CPF: pedido junto
    r = api.post(rota, json={"senha_atual": "provisoria-1", "senha_nova": "minha-senha-1", "cpf": CPF_LIA},
                 headers=lia)
    assert r.status_code == 200, r.text
    assert r.json()["usuario"]["trocar_senha"] is False
    assert api.get("/api/auth/me", headers=lia).status_code == 401  # a sessão da senha provisória acabou
    lia = _cab(r.json()["access_token"])  # o token novo já vale
    assert api.get("/api/oficios", headers=lia).status_code == 200
    assert _login(api, "lia", "provisoria-1").status_code == 401
    assert _login(api, "lia", "minha-senha-1").status_code == 200

    historico = api.get("/api/auditoria", params={"acao": "USUARIO_ALTERADO"}, headers=master).text
    assert "trocada pela própria pessoa" in historico and "minha-senha-1" not in historico


def test_administrador_redefine_e_a_senha_volta_a_ser_provisoria(api, master, admin, ana):
    ana_id = api.get("/api/auth/me", headers=ana).json()["id"]
    r = api.patch(f"/api/usuarios/{ana_id}", json={"senha": "nova-senha-1"}, headers=admin)
    assert r.status_code == 200 and r.json()["trocar_senha"] is True
    nova = _cab(_login(api, "ana", "nova-senha-1").json()["access_token"])
    assert api.get("/api/oficios", headers=nova).status_code == 403

    # o administrador pode pedir ou dispensar a troca sem mudar a senha
    r = api.patch(f"/api/usuarios/{ana_id}", json={"exigir_troca_senha": False}, headers=admin)
    assert r.json()["trocar_senha"] is False
    assert api.get("/api/oficios", headers=nova).status_code == 200
    r = api.patch(f"/api/usuarios/{ana_id}", json={"exigir_troca_senha": True}, headers=admin)
    assert r.json()["trocar_senha"] is True

    # quem troca a própria senha pela tela de usuários não fica com ela provisória
    master_id = api.get("/api/auth/me", headers=master).json()["id"]
    r = api.patch(f"/api/usuarios/{master_id}", json={"senha": "outra-senha-1"}, headers=master)
    assert r.status_code == 200 and r.json()["trocar_senha"] is False


def test_cargo_da_saude_pede_o_registro_no_conselho(api, master):
    _criar(api, master, "eva", cargo="enfermeiro")
    eva = _cab(_login(api, "eva", "provisoria-1").json()["access_token"])
    me = api.get("/api/auth/me", headers=eva).json()
    assert me["conselho_pendente"] is True and me["conselhos_exigidos"] == ["COREN"]

    rota = "/api/auth/primeiro-acesso"
    senha = {"senha_atual": "provisoria-1", "senha_nova": "minha-senha-1", "cpf": cpf_de_teste(500000002)}
    r = api.post(rota, json=senha, headers=eva)
    assert r.status_code == 422 and "COREN" in r.text  # sem o registro não conclui
    r = api.post(rota, json={**senha, "registro": {"conselho": "CRO", "numero": "123", "uf": "MA"}}, headers=eva)
    assert r.status_code == 422 and "COREN" in r.text  # conselho de outro cargo
    assert _login(api, "eva", "provisoria-1").status_code == 200  # nada foi gravado

    r = api.post(rota, json={**senha, "registro": {"conselho": "COREN", "numero": "654321", "uf": "MA"}}, headers=eva)
    assert r.status_code == 200, r.text
    eu = r.json()["usuario"]
    assert eu["conselho_registro"] == "COREN-MA 654321" and not eu["conselho_pendente"] and not eu["trocar_senha"]
    assert api.get("/api/oficios", headers=_cab(r.json()["access_token"])).status_code == 200


def test_so_o_registro_pendente(api, master, ana):
    """Senha já trocada, mas o cargo passou a exigir registro: só o registro é pedido (sem a senha)."""
    ana_id = api.get("/api/auth/me", headers=ana).json()["id"]
    api.patch(f"/api/usuarios/{ana_id}", json={"cargo": "medico"}, headers=master)
    r = api.get("/api/oficios", headers=ana)
    assert r.status_code == 403 and "registro no conselho" in r.text
    r = api.post("/api/auth/primeiro-acesso", json={"registro": {"conselho": "CRM", "numero": "1234", "uf": "PI"}},
                 headers=ana)
    assert r.status_code == 200, r.text
    assert api.get("/api/oficios", headers=_cab(r.json()["access_token"])).status_code == 200  # a sessão continua
    assert api.get("/api/oficios", headers=ana).status_code == 200


def test_minha_conta_troca_senha_e_registro(api, master, ana):
    r = api.post("/api/auth/senha", json={"senha_atual": "errada", "senha_nova": "nova-senha-1"}, headers=ana)
    assert r.status_code == 400
    r = api.post("/api/auth/senha", json={"senha_atual": "senha-ana", "senha_nova": "nova-senha-1"}, headers=ana)
    assert r.status_code == 200
    ana = _cab(r.json()["access_token"])
    assert _login(api, "ana", "nova-senha-1").status_code == 200

    r = api.put("/api/auth/registro", json={"conselho": "CRP", "numero": "06/1234", "uf": "SP"}, headers=ana)
    assert r.status_code == 200 and r.json()["conselho_registro"] == "CRP-SP 06/1234"  # cargo sem exigência: livre
    r = api.put("/api/auth/registro", json={"conselho": "", "numero": "", "uf": ""}, headers=ana)
    assert r.json()["conselho_registro"] is None

    ana_id = api.get("/api/auth/me", headers=ana).json()["id"]
    api.patch(f"/api/usuarios/{ana_id}", json={"cargo": "auxiliar_bucal",
                                                "registro": {"conselho": "CRO", "numero": "77", "uf": "MA"}},
              headers=master)
    r = api.put("/api/auth/registro", json={"conselho": "", "numero": "", "uf": ""}, headers=ana)
    assert r.status_code == 422  # o cargo exige: não pode apagar
    r = api.put("/api/auth/registro", json={"conselho": "COREN", "numero": "1", "uf": "MA"}, headers=ana)
    assert r.status_code == 422  # nem trocar por um que não vale para o cargo
    r = api.put("/api/auth/registro", json={"conselho": "CRO", "numero": "78", "uf": "MA"}, headers=ana)
    assert r.json()["conselho_registro"] == "CRO-MA 78"


# ---------- CPF (2.10) ----------


def test_cpf_pedido_no_primeiro_acesso(api, master):
    _criar(api, master, "rui")
    r = _login(api, "rui", "provisoria-1")
    assert r.json()["usuario"]["cpf_pendente"] is True
    rui = _cab(r.json()["access_token"])
    r = api.get("/api/oficios", headers=rui)
    assert r.status_code == 403 and "troque a senha provisória e informe o seu CPF" in r.text
    rota = "/api/auth/primeiro-acesso"
    senha = {"senha_atual": "provisoria-1", "senha_nova": "minha-senha-1"}
    assert api.post(rota, json={**senha, "cpf": "123.456.789-00"}, headers=rui).status_code == 422  # inválido
    r = api.post(rota, json={**senha, "cpf": "529.982.247-25"}, headers=rui)  # é o da Ana
    assert r.status_code == 409 and "Ana" not in r.text
    r = api.post(rota, json={**senha, "cpf": "500.000.003-" + cpf_de_teste(500000003)[-2:]}, headers=rui)
    assert r.status_code == 200, r.text
    eu = r.json()["usuario"]
    assert not eu["cpf_pendente"] and eu["cpf_mascarado"] == "***.000.003-**"
    historico = api.get("/api/auditoria", params={"acao": "USUARIO_ALTERADO"}, headers=master).text
    assert "informado pela própria pessoa" in historico and cpf_de_teste(500000003) not in historico


def test_cpf_ja_cadastrado_nao_e_pedido_nem_trocado_pela_pessoa(api, master):
    _criar(api, master, "bia", cpf=cpf_de_teste(500000004))
    r = _login(api, "bia", "provisoria-1")
    assert r.json()["usuario"]["cpf_pendente"] is False
    bia = _cab(r.json()["access_token"])
    senha = {"senha_atual": "provisoria-1", "senha_nova": "minha-senha-1"}
    r = api.post("/api/auth/primeiro-acesso", json={**senha, "cpf": cpf_de_teste(500000005)}, headers=bia)
    assert r.status_code == 422 and "administrador" in r.text  # quem corrige é o administrador
    assert api.post("/api/auth/primeiro-acesso", json=senha, headers=bia).status_code == 200


def test_cpf_unico_no_cadastro(api, master):
    r = api.post("/api/usuarios", json={"nome": "Dup", "login": "dup", "senha": "provisoria-1", "modulos": ACESSO,
                                        "cpf": CPF_TESTE["ana"]}, headers=master)
    assert r.status_code == 409
    dup = _criar(api, master, "dup")
    assert api.patch(f"/api/usuarios/{dup['id']}", json={"cpf": CPF_TESTE["bruno"]},
                     headers=master).status_code == 409


def test_cpf_apagado_e_pedido_de_novo_e_o_tecnico_nao_precisa(api, master, ana):
    ana_id = api.get("/api/auth/me", headers=ana).json()["id"]
    api.patch(f"/api/usuarios/{ana_id}", json={"cpf": ""}, headers=master)
    r = api.get("/api/oficios", headers=ana)
    assert r.status_code == 403 and "informe o seu CPF" in r.text
    r = api.post("/api/auth/primeiro-acesso", json={"cpf": CPF_TESTE["ana"]}, headers=ana)
    assert r.status_code == 200, r.text
    assert api.get("/api/oficios", headers=ana).status_code == 200  # a sessão continua
    # o técnico da empresa terceirizada entra sem CPF
    tiago = _login(api, "tiago", "senha-tiago").json()["usuario"]
    assert tiago["cpf_pendente"] is False
