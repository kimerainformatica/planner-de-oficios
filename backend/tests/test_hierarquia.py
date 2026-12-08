"""Setores e hierarquia (2.8 e 2.9): árvore de setores, quem vê o quê, o coordenador administrando o setor, o De
acordo do chefe e a Aprovação da Direção."""

import pytest

from tests.conftest import entrar_pela_primeira_vez

ACESSOS = [{"modulo": "OFICIOS", "perfil": "CLIENTE"}, {"modulo": "DOCUMENTOS", "perfil": "CLIENTE"}]


def _setor(api, master, nome, tipo, pai=None):
    r = api.post("/api/setores", json={"nome": nome, "tipo": tipo, "pai_id": pai}, headers=master)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _pessoa(api, master, login, cargo, setor_id, nivel=None):
    r = api.post("/api/usuarios", json={"nome": login.title(), "login": login, "senha": f"provisoria-{login}",
                                        "cargo": cargo, "modulos": ACESSOS}, headers=master)
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    r = api.put(f"/api/setores/pessoas/{uid}", json={"setor_id": setor_id, "nivel": nivel}, headers=master)
    assert r.status_code == 200, r.text
    return uid, entrar_pela_primeira_vez(api, login, f"provisoria-{login}")


@pytest.fixture
def unidade(api, master):
    """Diretoria Administrativa → Coordenação de RH → Departamento Pessoal; e Suprimentos direto na diretoria."""
    dir_adm = _setor(api, master, "Diretoria Administrativa", "DIRETORIA")
    coord = _setor(api, master, "Coordenação de RH", "COORDENACAO", dir_adm)
    pessoal = _setor(api, master, "Departamento Pessoal", "SETOR", coord)
    supr = _setor(api, master, "Suprimentos", "SETOR", dir_adm)
    gente = {}
    gente["diretor"] = _pessoa(api, master, "dora", "direcao_administrativa", dir_adm)
    gente["coord"] = _pessoa(api, master, "caio", "coordenacao_rh", coord)
    # o supervisor do Pessoal não tem cargo de supervisão: o MASTER ajusta o nível
    gente["sup"] = _pessoa(api, master, "sara", "analista_administrativo", pessoal, "SUPERVISOR")
    gente["aux"] = _pessoa(api, master, "alan", "auxiliar_administrativo", pessoal)
    gente["outro"] = _pessoa(api, master, "olga", "auxiliar_administrativo", supr)
    return {"setores": {"dir": dir_adm, "coord": coord, "pessoal": pessoal, "supr": supr}, **gente}


def _oficio(api, quem, numero):
    r = api.post("/api/oficios", json={"numero": numero, "data_oficio": "2026-10-10", "tipo": "SERVICOS",
                                       "destinatario_tipo": "SES", "destinatario_setor": "Compras"}, headers=quem)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _numeros(api, quem):
    return sorted(o["numero"] for o in api.get("/api/oficios", params={"por_pagina": 100}, headers=quem).json()["itens"])


# ---------- a árvore ----------


def test_arvore_de_setores(api, master, ana, unidade):
    s = unidade["setores"]
    arvore = api.get("/api/setores", headers=ana).json()  # qualquer usuário consulta
    assert [x["caminho"] for x in arvore] == [
        "Diretoria Administrativa", "Diretoria Administrativa › Coordenação de RH",
        "Diretoria Administrativa › Coordenação de RH › Departamento Pessoal", "Diretoria Administrativa › Suprimentos"]
    assert next(x for x in arvore if x["id"] == s["pessoal"])["pessoas"] == 2
    # só o MASTER mexe
    assert api.post("/api/setores", json={"nome": "X", "tipo": "DIRETORIA"}, headers=ana).status_code == 403
    # a raiz é diretoria; coordenação não fica embaixo de setor; nada vai para dentro dele mesmo; nome repetido
    assert api.post("/api/setores", json={"nome": "Solto", "tipo": "SETOR"}, headers=master).status_code == 422
    assert api.post("/api/setores", json={"nome": "C", "tipo": "COORDENACAO", "pai_id": s["supr"]},
                    headers=master).status_code == 422
    assert api.patch(f"/api/setores/{s['coord']}", json={"pai_id": s["pessoal"]}, headers=master).status_code == 422
    assert api.post("/api/setores", json={"nome": "Suprimentos", "tipo": "SETOR", "pai_id": s["dir"]},
                    headers=master).status_code == 409
    # duas diretorias com o mesmo nome no topo (o banco aceita vários pai nulo; a API não)
    assert api.post("/api/setores", json={"nome": "diretoria administrativa", "tipo": "DIRETORIA"},
                    headers=master).status_code == 409
    # setor com gente não se exclui (desativa)
    assert api.delete(f"/api/setores/{s['pessoal']}", headers=master).status_code == 409
    vazio = _setor(api, master, "Arquivo", "SETOR", s["dir"])
    assert api.delete(f"/api/setores/{vazio}", headers=master).status_code == 204


def test_nivel_vem_do_cargo_e_o_master_ajusta(api, master, unidade):
    pessoas = {p["login"]: p for p in api.get("/api/setores/pessoas", headers=master).json()}
    assert {k: pessoas[k]["nivel_efetivo"] for k in ("dora", "caio", "sara", "alan")} == {
        "dora": "DIRETOR", "caio": "COORDENADOR", "sara": "SUPERVISOR", "alan": "AUXILIAR"}
    assert (pessoas["sara"]["nivel"], pessoas["sara"]["nivel_do_cargo"]) == ("SUPERVISOR", "AUXILIAR")
    assert pessoas["caio"]["nivel"] is None  # igual ao do cargo: não é gravado
    me = api.get("/api/auth/me", headers=unidade["sup"][1]).json()
    assert (me["setor_nome"], me["nivel"], me["ve_equipe"]) == ("Departamento Pessoal", "SUPERVISOR", True)
    assert api.get("/api/auth/me", headers=unidade["aux"][1]).json()["ve_equipe"] is False


# ---------- quem vê o quê nos ofícios ----------


def test_oficios_visiveis_pela_hierarquia(api, unidade):
    aux, sup, coord, dire, outro = (unidade[k][1] for k in ("aux", "sup", "coord", "diretor", "outro"))
    o_aux = _oficio(api, aux, "101/2026")
    _oficio(api, sup, "201/2026")
    _oficio(api, outro, "301/2026")
    _oficio(api, coord, "401/2026")
    assert _numeros(api, aux) == ["101/2026"]  # a equipe: só os seus
    assert _numeros(api, sup) == ["101/2026", "201/2026"]  # o setor dele
    assert _numeros(api, coord) == ["101/2026", "201/2026", "401/2026"]  # a coordenação e o setor de baixo
    assert _numeros(api, dire) == ["101/2026", "201/2026", "301/2026", "401/2026"]  # a diretoria inteira
    assert _numeros(api, outro) == ["301/2026"]
    # ver não é alterar: o supervisor e o diretor só acompanham
    for quem in (sup, dire):
        d = api.get(f"/api/oficios/{o_aux}", headers=quem).json()
        assert (d["pode_alterar"], d["pode_administrar"]) == (False, False)
        assert api.patch(f"/api/oficios/{o_aux}", json={"observacao": "x"}, headers=quem).status_code == 403
        assert api.post(f"/api/oficios/{o_aux}/exclusao", json={"motivo": "duplicado"}, headers=quem).status_code == 403
        assert api.delete(f"/api/oficios/{o_aux}", headers=quem).status_code == 403
    d = api.get(f"/api/oficios/{o_aux}", headers=aux).json()
    assert (d["pode_alterar"], d["pode_administrar"]) == (True, False)
    assert api.get(f"/api/oficios/{o_aux}", headers=outro).status_code == 404
    # o painel do supervisor conta os do setor
    assert api.get("/api/dashboard/resumo", headers=sup).json()["total"] == 2


def test_coordenador_administra_o_setor(api, unidade):
    aux, coord, outro = unidade["aux"][1], unidade["coord"][1], unidade["outro"][1]
    o_aux = _oficio(api, aux, "111/2026")
    o_outro = _oficio(api, outro, "311/2026")
    o_meu = _oficio(api, coord, "411/2026")
    d = api.get(f"/api/oficios/{o_aux}", headers=coord).json()
    assert (d["pode_alterar"], d["pode_administrar"]) == (True, True)
    # altera, registra resposta e corrige no ofício da equipe
    r = api.patch(f"/api/oficios/{o_aux}", json={"observacao": "Revisto pela coordenação"}, headers=coord)
    assert r.status_code == 200, r.text
    r = api.patch(f"/api/oficios/{o_aux}/status", json={"status": "CONFIRMADO", "data_resposta": "2026-10-15"},
                  headers=coord)
    assert r.status_code == 200, r.text
    r = api.post(f"/api/oficios/{o_aux}/desfazer", json={"motivo": "Resposta lançada por engano"}, headers=coord)
    assert r.status_code == 200 and r.json()["status"] == "PENDENTE_RESPOSTA", r.text
    # exclui direto o da equipe e o seu, sem pedir; o de outro setor ele nem vê
    assert api.delete(f"/api/oficios/{o_aux}", headers=coord).status_code == 204
    assert api.delete(f"/api/oficios/{o_meu}", headers=coord).status_code == 204
    assert api.delete(f"/api/oficios/{o_outro}", headers=coord).status_code == 404
    assert api.get(f"/api/oficios/{o_aux}", headers=aux).status_code == 404


def test_exclusao_decidida_pelo_coordenador(api, unidade):
    aux, sup, coord, dire = unidade["aux"][1], unidade["sup"][1], unidade["coord"][1], unidade["diretor"][1]
    o = _oficio(api, aux, "555/2026")
    assert api.post(f"/api/oficios/{o}/exclusao", json={"motivo": "cadastro em dobro"}, headers=aux).status_code == 201
    pedido = api.get("/api/exclusoes", headers=coord).json()[0]
    assert pedido["pode_decidir"] is True
    assert api.get("/api/exclusoes/pendentes", headers=coord).json()["total"] == 1
    for quem in (sup, dire):  # o supervisor e o diretor não decidem
        assert api.get("/api/exclusoes/pendentes", headers=quem).json()["total"] == 0
        assert api.post(f"/api/exclusoes/{pedido['id']}/aprovar", json={}, headers=quem).status_code == 403
    assert api.get(f"/api/oficios/{o}", headers=dire).json()["exclusao_pendente"]["pode_decidir"] is False
    assert api.post(f"/api/exclusoes/{pedido['id']}/aprovar", json={}, headers=coord).status_code == 204
    assert api.get(f"/api/oficios/{o}", headers=aux).status_code == 404


def test_ninguem_decide_o_proprio_pedido(api, admin, unidade):
    coord, dire = unidade["coord"][1], unidade["diretor"][1]
    o = _oficio(api, coord, "556/2026")
    assert api.post(f"/api/oficios/{o}/exclusao", json={"motivo": "errado"}, headers=coord).status_code == 201
    # o detalhe do ofício já diz quem decide (os botões aparecem na tela do ofício)
    assert api.get(f"/api/oficios/{o}", headers=coord).json()["exclusao_pendente"]["pode_decidir"] is False
    assert api.get(f"/api/oficios/{o}", headers=dire).json()["exclusao_pendente"]["pode_decidir"] is False
    pedido = api.get("/api/exclusoes", headers=coord).json()[0]
    assert pedido["pode_decidir"] is False
    assert api.get("/api/exclusoes/pendentes", headers=coord).json()["total"] == 0
    assert api.post(f"/api/exclusoes/{pedido['id']}/aprovar", json={}, headers=coord).status_code == 403
    # sem coordenação acima, vai para o administrador (o diretor não decide)
    assert api.get("/api/exclusoes/pendentes", headers=dire).json()["total"] == 0
    assert api.post(f"/api/exclusoes/{pedido['id']}/recusar", json={"resposta": "manter"}, headers=admin).status_code == 200


# ---------- documentos: De acordo do chefe e Aprovação da Direção ----------


def _rascunho(api, quem, tipo, **extra):
    doc = api.post("/api/documentos", json={"tipo": tipo}, headers=quem).json()
    dados = {"assunto": "Assunto", "corpo": "Texto.", "elaborador_cargo": "Auxiliar", **extra}
    if tipo == "OFICIO":
        dados.update(dest_nome="Fulano", registrar_no_planner=False, forma_assinatura="APP")
    else:
        dados.update({"de": "Pessoal", "para": "RH"})
    r = api.patch(f"/api/documentos/{doc['id']}", json=dados, headers=quem)
    assert r.status_code == 200, r.text
    return r.json()


SEM_DIRECAO = "ao menos um diretor na Aprovação da Direção"


def test_memorando_pede_o_de_acordo_do_chefe_e_a_direcao(api, unidade):
    (_, aux), (sup_id, sup), (_, outro), (dir_id, _) = (unidade[k] for k in ("aux", "sup", "outro", "diretor"))
    doc = _rascunho(api, aux, "MEMORANDO")
    assert doc["de_acordo_obrigatorio"] and doc["diretor_obrigatorio"] and doc["chefe_sugerido_id"] == sup_id
    assert doc["pendencias"] == ['o "De acordo" do seu chefe imediato (Sara)', SEM_DIRECAO]
    # a lista do De acordo traz quem está acima primeiro (supervisor e coordenador); o diretor não entra
    lista = api.get("/api/documentos/assinantes", headers=aux).json()
    assert [(p["nome"], p["acima"], p["sugerido"]) for p in lista[:2]] == [("Sara", True, True), ("Caio", True, False)]
    assert "Dora" not in [p["nome"] for p in lista]
    assert api.patch(f"/api/documentos/{doc['id']}", json={"validador_id": dir_id}, headers=aux).status_code == 400
    # o De acordo de quem não está acima não vale
    olga = next(p["id"] for p in lista if p["nome"] == "Olga")
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"validador_id": olga}, headers=aux).json()
    assert any("acima de você" in p for p in doc["pendencias"])
    assert api.post(f"/api/documentos/{doc['id']}/emitir", headers=aux).status_code == 422
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"validador_id": sup_id}, headers=aux).json()
    assert doc["pendencias"] == [SEM_DIRECAO]
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"aprovadores": [{"usuario_id": dir_id}]}, headers=aux).json()
    assert doc["pendencias"] == []
    assert api.post(f"/api/documentos/{doc['id']}/emitir", headers=aux).status_code == 200
    # o supervisor vê o documento e o tem na fila para assinar; quem é de outro setor não vê
    fila = api.get("/api/documentos", params={"escopo": "assinar"}, headers=sup).json()["itens"]
    assert [d["id"] for d in fila] == [doc["id"]]
    assert api.get(f"/api/documentos/{doc['id']}", headers=outro).status_code == 404
    # o coordenador acompanha (vê) sem estar no documento
    assert api.get(f"/api/documentos/{doc['id']}", headers=unidade["coord"][1]).status_code == 200


def test_diretor_nao_da_de_acordo(api, unidade):
    # o coordenador não tem supervisor nem coordenador acima: sai sem De acordo, mas com a Direção
    doc = _rascunho(api, unidade["coord"][1], "MEMORANDO")
    assert not doc["de_acordo_obrigatorio"] and doc["chefe_sugerido_id"] is None
    assert doc["pendencias"] == [SEM_DIRECAO]
    # o diretor que elabora não aprova o próprio documento: sem outro diretor, a Direção fica dispensada
    doc = _rascunho(api, unidade["diretor"][1], "MEMORANDO")
    assert not doc["de_acordo_obrigatorio"] and not doc["diretor_obrigatorio"] and doc["pendencias"] == []
    r = api.patch(f"/api/documentos/{doc['id']}", json={"aprovadores": [{"usuario_id": unidade["diretor"][0]}]},
                  headers=unidade["diretor"][1])
    assert r.status_code == 400


def test_dois_diretores_aprovam_por_ultimo(api, master, unidade):
    (_, aux), (sup_id, sup), (dir_id, dire) = unidade["aux"], unidade["sup"], unidade["diretor"]
    davi_id, davi = _pessoa(api, master, "davi", "direcao_administrativa", None)  # diretor sem setor
    doc = _rascunho(api, aux, "OFICIO", validador_id=sup_id)
    assert doc["diretor_obrigatorio"] and doc["pendencias"] == [SEM_DIRECAO]
    diretores = api.get("/api/documentos/assinantes", params={"papel": "aprovador"}, headers=aux).json()
    assert [d["nome"] for d in diretores] == ["Davi", "Dora"]  # qualquer diretor
    # só diretores, cada um uma vez
    url = f"/api/documentos/{doc['id']}"
    assert api.patch(url, json={"aprovadores": [{"usuario_id": sup_id}]}, headers=aux).status_code == 400
    assert api.patch(url, json={"aprovadores": [{"usuario_id": dir_id}, {"usuario_id": dir_id}]},
                     headers=aux).status_code == 400
    doc = api.patch(url, json={"aprovadores": [{"usuario_id": dir_id}, {"usuario_id": davi_id, "cargo": "Diretor Geral"}]},
                    headers=aux).json()
    assert [(a["nome"], a["cargo"]) for a in doc["aprovadores"]] == [
        ("Dora", "Diretor(a) Administrativo(a)"), ("Davi", "Diretor Geral")]
    assert doc["pendencias"] == []
    doc = api.post(f"{url}/emitir", headers=aux).json()
    assert doc["status"] == "EMITIDO"
    # a Direção assina por último
    r = api.post(f"{url}/assinar", json={"senha": "provisoria-dora-nova"}, headers=dire)
    assert r.status_code == 409 and "por último" in r.json()["detail"]
    assert api.get("/api/documentos", params={"escopo": "assinar"}, headers=dire).json()["itens"] == []
    for quem, login in ((aux, "alan"), (sup, "sara")):
        r = api.post(f"{url}/assinar", json={"senha": f"provisoria-{login}-nova"}, headers=quem)
        assert r.status_code == 200, r.text
    for quem in (dire, davi):
        fila = api.get("/api/documentos", params={"escopo": "assinar"}, headers=quem).json()["itens"]
        assert [d["id"] for d in fila] == [doc["id"]]
    r = api.post(f"{url}/assinar", json={"senha": "provisoria-dora-nova"}, headers=dire)
    assert r.status_code == 200 and r.json()["etapa"] == "AGUARDANDO", r.text
    assert api.get("/api/documentos", params={"escopo": "assinar"}, headers=dire).json()["itens"] == []
    assert api.post(f"{url}/assinar", json={"senha": "provisoria-dora-nova"}, headers=dire).status_code == 409
    r = api.post(f"{url}/assinar", json={"senha": "provisoria-davi-nova"}, headers=davi)
    assert r.status_code == 200, r.text
    assert r.json()["etapa"] == "ASSINADO" and [(a["papel"], a["nome"]) for a in r.json()["assinaturas"]] == [
        ("ELABORADOR", "Alan"), ("VALIDADOR", "Sara"), ("APROVADOR", "Dora"), ("APROVADOR", "Davi")]
    verif = api.get(f"/api/publico/verificar/{doc['codigo']}").json()
    assert verif["aprovadores_nomes"] == ["Dora", "Davi"] and verif["integro"] is True
    assert api.get(f"{url}/pdf", headers=aux).status_code == 200
    # o diretor vê o documento que aprova; a cópia leva a mesma Direção
    assert api.get(url, headers=davi).status_code == 200
    copia = api.post(f"{url}/duplicar", headers=aux).json()
    assert [a["nome"] for a in copia["aprovadores"]] == ["Dora", "Davi"]


def test_diretor_ainda_sem_primeiro_acesso_ja_pode_ser_escolhido(api, master, unidade):
    r = api.post("/api/usuarios", json={"nome": "Dalva", "login": "dalva", "senha": "provisoria-dalva",
                                        "cargo": "direcao_clinica", "modulos": ACESSOS}, headers=master)
    assert r.status_code == 201, r.text
    nomes = [d["nome"] for d in api.get("/api/documentos/assinantes", params={"papel": "aprovador"},
                                        headers=unidade["aux"][1]).json()]
    assert nomes == ["Dalva", "Dora"]


def test_documento_simples_tambem_pede_a_direcao(api, master, unidade):
    r = api.post("/api/documentos/modelos", json={"nome": "Declaração T", "estrutura": "SIMPLES"}, headers=master)
    assert r.status_code == 201, r.text
    aux = unidade["aux"][1]
    doc = api.post("/api/documentos", json={"tipo": r.json()["codigo"]}, headers=aux).json()
    doc = api.patch(f"/api/documentos/{doc['id']}", json={"assunto": "A", "corpo": "T.", "elaborador_cargo": "Aux"},
                    headers=aux).json()
    assert doc["diretor_obrigatorio"] and not doc["de_acordo_obrigatorio"] and doc["pendencias"] == [SEM_DIRECAO]


def test_sem_setor_so_a_direcao_e_exigida(api, master, ana, unidade):
    # Ana não tem setor: sai sem De acordo, mas todo documento pede a Aprovação da Direção (há diretor na unidade)
    ana_id = next(u["id"] for u in api.get("/api/usuarios", headers=master).json() if u["login"] == "ana")
    assert api.patch(f"/api/usuarios/{ana_id}", json={"modulos": ACESSOS}, headers=master).status_code == 200
    for tipo in ("MEMORANDO", "OFICIO"):
        doc = _rascunho(api, ana, tipo)
        assert not doc["de_acordo_obrigatorio"] and doc["pendencias"] == [SEM_DIRECAO]
