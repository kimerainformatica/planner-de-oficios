"""Integração com a Visão Clínica: acessos dados pelo MASTER (módulos VC_*), passe de entrada, aviso de mudança,
saída, reconciliação e o vínculo."""

from urllib.parse import parse_qs, urlsplit

import jwt
import pytest

from app.config import get_settings
from app.main import app
from app.models import Modulo, Perfil, Usuario, UsuarioModulo
from app.services import visao_clinica
from scripts.vincular_visao_clinica import planejar

SEGREDO = "segredo-combinado-entre-os-dois-servidores"  # 32 caracteres ou mais
VC = "http://vc.unidade:3002"


@pytest.fixture
def ligada(api):
    """Liga a integração e troca o envio do aviso por uma lista (síncrono, sem rede)."""
    settings = app.dependency_overrides[get_settings]().model_copy(update={
        "visao_clinica_url": VC + "/", "visao_clinica_url_interna": "http://127.0.0.1:3002",
        "integracao_segredo": SEGREDO})
    app.dependency_overrides[get_settings] = lambda: settings
    return settings


@pytest.fixture
def avisos(monkeypatch):
    enviados = []

    class Imediato:  # a thread do aviso roda na hora
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(visao_clinica.threading, "Thread", Imediato)
    monkeypatch.setattr(visao_clinica, "_enviar", lambda url, token: enviados.append((url, token)))
    return enviados


def _id(api, master, login):
    return next(u["id"] for u in api.get("/api/usuarios", headers=master).json() if u["login"] == login)


def _ler(token):
    return jwt.decode(token, SEGREDO, algorithms=["HS256"], audience="visao-clinica", issuer="planner-acqua")


def test_desligada_por_padrao(api, master, avisos):
    assert api.get("/api/integracao/visao-clinica", headers=master).json() == {"ligada": False, "modulos": []}
    r = api.post("/api/integracao/visao-clinica/entrar", json={}, headers=master)
    assert r.status_code == 503
    api.patch(f"/api/usuarios/{_id(api, master, 'ana')}", json={"nome": "Ana Maria"}, headers=master)
    assert avisos == []  # desligada: ninguém é avisado


def test_chave_curta_nao_liga(api, master):
    settings = app.dependency_overrides[get_settings]().model_copy(update={
        "visao_clinica_url": VC, "integracao_segredo": "curta"})
    app.dependency_overrides[get_settings] = lambda: settings
    assert api.get("/api/integracao/visao-clinica", headers=master).json()["ligada"] is False


OFICIOS_CLIENTE = {"modulo": "OFICIOS", "perfil": "CLIENTE"}
AUDITORIAS_APROVA = {"modulo": "VC_AUDITORIAS", "perfil": "ADMIN"}



def test_master_libera_e_a_pessoa_entra_com_o_passe(api, ligada, master, admin, ana, avisos):
    # O MASTER tem tudo lá; quem não foi liberado não vê cartão nenhum
    nomes = [m["nome"] for m in api.get("/api/integracao/visao-clinica", headers=master).json()["modulos"]]
    assert nomes == ["Visão Clínica", "Faturamento Clínico", "Auditorias"]
    assert api.get("/api/integracao/visao-clinica", headers=ana).json() == {"ligada": True, "modulos": []}
    assert api.post("/api/integracao/visao-clinica/entrar", json={}, headers=ana).status_code == 403

    # Os módulos da Visão Clínica ficam no mesmo cadastro de acessos, mas só o MASTER libera (o admin do Ofícios, não)
    ana_id = _id(api, master, "ana")
    r = api.patch(f"/api/usuarios/{ana_id}", json={"modulos": [OFICIOS_CLIENTE, AUDITORIAS_APROVA]}, headers=admin)
    assert r.status_code == 403 and "MASTER" in r.json()["detail"]
    r = api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "senha": "senha-da-lia",
                                        "modulos": [OFICIOS_CLIENTE, AUDITORIAS_APROVA]}, headers=admin)
    assert r.status_code == 403
    # "Aprova relatórios" só existe em Auditorias
    r = api.patch(f"/api/usuarios/{ana_id}", json={"modulos": [{"modulo": "VC_CLINICA", "perfil": "ADMIN"}]},
                  headers=master)
    assert r.status_code == 422
    r = api.patch(f"/api/usuarios/{ana_id}", json={"modulos": [OFICIOS_CLIENTE, AUDITORIAS_APROVA]}, headers=master)
    assert r.status_code == 200, r.text
    assert {(a["modulo"], a["perfil"]) for a in r.json()["modulos"]} == {("OFICIOS", "CLIENTE"),
                                                                          ("VC_AUDITORIAS", "ADMIN")}
    historico = api.get("/api/auditoria", headers=master).json()
    itens = historico["itens"] if isinstance(historico, dict) else historico
    assert any("Auditorias (aprova relatórios)" in str(i) for i in itens)

    # O admin do Ofícios não mexe mais na conta dela (senha), nem tira o acesso de lá ao salvar o Ofícios
    r = api.patch(f"/api/usuarios/{ana_id}", json={"senha": "tomando-a-conta"}, headers=admin)
    assert r.status_code == 403
    r = api.patch(f"/api/usuarios/{ana_id}", json={"modulos": [OFICIOS_CLIENTE]}, headers=admin)
    assert r.status_code == 200, r.text
    assert any(a["modulo"] == "VC_AUDITORIAS" for a in r.json()["modulos"])

    # Os módulos da Visão Clínica não viram módulos daqui no Início
    assert all(not m["modulo"].startswith("VC_") for m in api.get("/api/modulos", headers=master).json())
    assert [m["modulo"] for m in api.get("/api/modulos", headers=ana).json()] == ["OFICIOS"]

    # O cartão aparece e o passe leva os dados e os acessos (sem senha nem CPF)
    modulos = api.get("/api/integracao/visao-clinica", headers=ana).json()["modulos"]
    assert [m["modulo"] for m in modulos] == ["auditorias"]
    assert api.post("/api/integracao/visao-clinica/entrar", json={"destino": "clinica"}, headers=ana).status_code == 403
    r = api.post("/api/integracao/visao-clinica/entrar", json={"destino": "auditorias"}, headers=ana)
    assert r.status_code == 200, r.text
    url = urlsplit(r.json()["url"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{VC}/api/auth/planner"
    parametros = parse_qs(url.query)
    assert parametros["destino"] == ["auditorias"]
    passe = _ler(parametros["passe"][0])
    assert passe["typ"] == "passe" and passe["login"] == "ana" and passe["papel"] == "equipe"
    assert passe["acessos"] == {"clinica": False, "faturamento": False, "auditorias": True, "aprova": True}
    assert passe["versao"] == 0
    assert passe["exp"] - passe["iat"] == 60 and len(passe["jti"]) == 32
    assert "senha_hash" not in passe and "cpf" not in passe
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(parametros["passe"][0], "outra-chave-qualquer-com-32-caracteres!", algorithms=["HS256"],
                   audience="visao-clinica")
    # Cada passe é único
    outro = parse_qs(urlsplit(api.post("/api/integracao/visao-clinica/entrar", json={}, headers=ana)
                              .json()["url"]).query)["passe"][0]
    assert _ler(outro)["jti"] != passe["jti"]

    # O master vai como admin lá
    r = api.post("/api/integracao/visao-clinica/entrar", json={}, headers=master)
    assert _ler(parse_qs(urlsplit(r.json()["url"]).query)["passe"][0])["papel"] == "admin"


def test_aviso_de_mudanca_encerra_sessoes_quando_precisa(api, ligada, master, avisos):
    ana_id = _id(api, master, "ana")
    clinica_e_faturamento = [OFICIOS_CLIENTE, {"modulo": "VC_CLINICA", "perfil": "CLIENTE"},
                             {"modulo": "VC_FATURAMENTO", "perfil": "CLIENTE"}]
    api.patch(f"/api/usuarios/{ana_id}", json={"modulos": clinica_e_faturamento}, headers=master)
    (url, token), = avisos
    assert url == "http://127.0.0.1:3002/api/integracao/usuarios"  # o endereço interno
    corpo = _ler(token)
    assert corpo["typ"] == "sincronizacao" and corpo["encerrar_sessoes"] is False
    assert corpo["acessos"]["faturamento"] is True

    api.patch(f"/api/usuarios/{ana_id}", json={"nome": "Ana Maria"}, headers=master)
    assert _ler(avisos[-1][1])["nome"] == "Ana Maria" and _ler(avisos[-1][1])["encerrar_sessoes"] is False
    # Tirar um acesso, redefinir a senha ou bloquear encerram as sessões abertas lá
    api.patch(f"/api/usuarios/{ana_id}", json={"modulos": clinica_e_faturamento[:2]}, headers=master)
    assert _ler(avisos[-1][1])["encerrar_sessoes"] is True
    api.patch(f"/api/usuarios/{ana_id}", json={"senha": "senha-nova-da-ana"}, headers=master)
    corpo = _ler(avisos[-1][1])
    assert corpo["encerrar_sessoes"] is True and corpo["versao"] == 1  # a senha nova sobe a versão
    api.patch(f"/api/usuarios/{ana_id}", json={"ativo": False}, headers=master)
    corpo = _ler(avisos[-1][1])
    assert corpo["encerrar_sessoes"] is True and corpo["ativo"] is False
    # Nada mudou: nenhum aviso
    total = len(avisos)
    api.patch(f"/api/usuarios/{ana_id}", json={"nome": "Ana Maria"}, headers=master)
    assert len(avisos) == total


def test_a_propria_pessoa_troca_a_senha_e_a_visao_clinica_sabe(api, ligada, ana, avisos):
    r = api.post("/api/auth/senha", json={"senha_atual": "senha-ana", "senha_nova": "senha-ana-nova"}, headers=ana)
    assert r.status_code == 200, r.text
    corpo = _ler(avisos[-1][1])
    assert corpo["login"] == "ana" and corpo["encerrar_sessoes"] is True


def test_sair_daqui_sai_da_visao_clinica(api, ligada, master, ana, avisos):
    assert api.post("/api/auth/sair", headers=ana).status_code == 204
    corpo = _ler(avisos[-1][1])
    assert corpo["login"] == "ana" and corpo["typ"] == "sincronizacao" and corpo["encerrar_sessoes"] is True
    # Quem ainda está no primeiro acesso também sai
    api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "senha": "senha-da-lia",
                                    "modulos": [OFICIOS_CLIENTE]}, headers=master)
    token = api.post("/api/auth/login", data={"username": "lia", "password": "senha-da-lia"}).json()["access_token"]
    assert api.post("/api/auth/sair", headers={"Authorization": f"Bearer {token}"}).status_code == 204
    assert _ler(avisos[-1][1])["login"] == "lia"


def test_sair_com_a_integracao_desligada_nao_avisa(api, ana, avisos):
    assert api.post("/api/auth/sair", headers=ana).status_code == 204
    assert avisos == []


def test_sem_concluir_o_primeiro_acesso_nao_ha_passe(api, ligada, master):
    r = api.post("/api/usuarios", json={"nome": "Lia", "login": "lia", "senha": "senha-da-lia",
                                        "modulos": [OFICIOS_CLIENTE, {"modulo": "VC_AUDITORIAS", "perfil": "CLIENTE"}]},
                 headers=master)
    assert r.status_code == 201, r.text
    assert any(a["modulo"] == "VC_AUDITORIAS" for a in r.json()["modulos"])
    token = api.post("/api/auth/login", data={"username": "lia", "password": "senha-da-lia"}).json()["access_token"]
    r = api.post("/api/integracao/visao-clinica/entrar", json={}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403 and "primeiro acesso" in r.json()["detail"]


# ---------- reconciliação (corrige avisos perdidos) ----------


def test_reconciliacao_manda_a_lista_completa(api, ligada, master, monkeypatch):
    enviados = []
    monkeypatch.setattr(visao_clinica, "_post", lambda url, token: enviados.append((url, token)) or True)
    ana_id = _id(api, master, "ana")
    api.patch(f"/api/usuarios/{ana_id}", json={"modulos": [OFICIOS_CLIENTE, AUDITORIAS_APROVA]}, headers=master)
    from app.main import app as aplicacao
    from app.deps import get_db

    db = next(aplicacao.dependency_overrides[get_db]())
    assert visao_clinica.reconciliar(db, ligada) is True
    (url, token), = [e for e in enviados if e[0].endswith("/reconciliar")]
    assert url == "http://127.0.0.1:3002/api/integracao/reconciliar"
    corpo = _ler(token)
    assert corpo["typ"] == "reconciliacao" and len(corpo["jti"]) == 32
    por_login = {u["login"]: u for u in corpo["usuarios"]}
    assert set(por_login) >= {"master", "ana", "admin", "bruno"}  # todos, a Visão Clínica usa só os vinculados
    assert por_login["ana"]["acessos"] == {"clinica": False, "faturamento": False, "auditorias": True, "aprova": True}
    assert por_login["master"]["papel"] == "admin" and por_login["bruno"]["acessos"]["auditorias"] is False
    assert all("senha_hash" not in u and "cpf" not in u for u in corpo["usuarios"])


def test_aviso_perdido_acorda_a_reconciliacao(monkeypatch):
    visao_clinica._acordar.clear()
    monkeypatch.setattr(visao_clinica, "_post", lambda url, token: False)
    visao_clinica._enviar("http://vc/api/integracao/usuarios", "token")
    assert visao_clinica._acordar.is_set()
    visao_clinica._acordar.clear()


def test_reconciliacao_desligada_nao_envia(api, monkeypatch):
    monkeypatch.setattr(visao_clinica, "_post", lambda url, token: pytest.fail("não devia enviar"))
    from app.config import Settings
    assert visao_clinica.reconciliar(None, Settings(database_url="sqlite://", jwt_secret="x" * 40)) is True


# ---------- senha para assinar relatórios lá (a daqui, conferida aqui) ----------


def _pedido_da_vc(sub, senha, segredo=SEGREDO, **extra):
    import time
    import uuid
    agora = int(time.time())
    corpo = {"typ": "conferir_senha", "iss": "visao-clinica", "aud": "planner-acqua", "iat": agora, "exp": agora + 60,
             "jti": uuid.uuid4().hex, "sub": str(sub), "senha": senha, **extra}
    return {"token": jwt.encode(corpo, segredo, algorithm="HS256")}


def test_visao_clinica_confere_a_senha_daqui_para_assinar(api, ligada, master):
    url = "/api/integracao/visao-clinica/conferir-senha"
    ana_id = _id(api, master, "ana")
    assert api.post(url, json=_pedido_da_vc(ana_id, "senha-ana")).json() == {"ok": True}
    assert api.post(url, json=_pedido_da_vc(ana_id, "errada")).json() == {"ok": False}
    # Uso único, assinatura, emissor e tipo
    pedido = _pedido_da_vc(ana_id, "senha-ana")
    assert api.post(url, json=pedido).status_code == 200
    assert api.post(url, json=pedido).status_code == 401
    assert api.post(url, json=_pedido_da_vc(ana_id, "senha-ana", segredo="outra-chave-qualquer-com-32-caracteres!")).status_code == 401
    assert api.post(url, json=_pedido_da_vc(ana_id, "senha-ana", iss="planner-acqua")).status_code == 401
    assert api.post(url, json=_pedido_da_vc(ana_id, "senha-ana", typ="passe")).status_code == 401
    # Bloqueado ou com senha provisória: não assina
    api.patch(f"/api/usuarios/{ana_id}", json={"senha": "provisoria-da-ana"}, headers=master)
    assert api.post(url, json=_pedido_da_vc(ana_id, "provisoria-da-ana")).json() == {"ok": False}
    # Muitas senhas erradas: o mesmo bloqueio do login
    bruno_id = _id(api, master, "bruno")
    for _ in range(ligada.login_max_tentativas):
        api.post(url, json=_pedido_da_vc(bruno_id, "errada"))
    assert api.post(url, json=_pedido_da_vc(bruno_id, "senha-bruno")).status_code == 429


def test_conferir_senha_com_a_integracao_desligada(api, master):
    assert api.post("/api/integracao/visao-clinica/conferir-senha", json=_pedido_da_vc(1, "x")).status_code == 503


# ---------- vínculo (scripts/vincular_visao_clinica.py) ----------


def _planner(id_, login, cargo=None, modulos=()):
    return Usuario(id=id_, login=login, nome=login.title(), cargo=cargo,
                   modulos=[UsuarioModulo(modulo=m, perfil=p) for m, p in modulos])


def _vc(id_, usuario, cargo=None, planner_id=None, **acessos):
    return {"id": id_, "usuario": usuario, "cargo": cargo, "planner_id": planner_id, "papel": "equipe",
            "acesso_clinica": 0, "acesso_faturamento": 0, "acesso_auditorias": 0, "aprova_auditorias": 0, **acessos}


def test_planejar_o_vinculo():
    planner = [_planner(7, "camylla.rodrigues", "enfermeiro"),
               _planner(11, "francivaldo.pinto", "coordenacao_faturamento",
                        [(Modulo.VC_AUDITORIAS, Perfil.ADMIN)]),
               _planner(1, "joao.dantas")]
    vc = [_vc(28, "camylla.rodrigues", "coordenacao_qualidade", acesso_auditorias=1, aprova_auditorias=1),
          _vc(12, "francivaldo.coelho", "coordenacao_faturamento", acesso_faturamento=1, acesso_auditorias=1),
          _vc(1, "master")]
    plano = {i.vc["usuario"]: i for i in planejar(vc, planner, {"francivaldo.coelho": "francivaldo.pinto"})}
    assert plano["camylla.rodrigues"].motivo == "mesmo login"
    assert plano["camylla.rodrigues"].mudancas == {Modulo.VC_AUDITORIAS: Perfil.ADMIN, "cargo": "coordenacao_qualidade"}
    assert plano["francivaldo.coelho"].planner.login == "francivaldo.pinto"
    # mesmo cargo: não muda; já aprova relatórios aqui: não é rebaixado
    assert plano["francivaldo.coelho"].mudancas == {Modulo.VC_FATURAMENTO: Perfil.CLIENTE}
    assert plano["master"].planner is None and plano["master"].motivo == "sem correspondente"
    # --manter-cargo
    sem_cargo = {i.vc["usuario"]: i for i in planejar(vc, planner, {"francivaldo.coelho": "francivaldo.pinto"},
                                                      manter_cargo=True)}
    assert "cargo" not in sem_cargo["camylla.rodrigues"].mudancas
    # Já vinculado: mantém, mesmo com outro login
    plano = planejar([_vc(12, "francivaldo.coelho", planner_id=11)], planner, {})
    assert plano[0].motivo == "já vinculado" and plano[0].planner.id == 11


def test_planejar_recusa_dados_errados():
    planner = [_planner(7, "camylla.rodrigues")]
    with pytest.raises(ValueError, match="não existe o login ninguem no PLANNER"):
        planejar([_vc(1, "camylla.rodrigues")], planner, {"camylla.rodrigues": "ninguem"})
    with pytest.raises(ValueError, match="não existe o login fulano na Visão Clínica"):
        planejar([_vc(1, "camylla.rodrigues")], planner, {"fulano": "camylla.rodrigues"})
    with pytest.raises(ValueError, match="ficaria ligado"):  # a mesma pessoa daqui para dois usuários de lá
        planejar([_vc(1, "camylla.rodrigues"), _vc(2, "camylla.r")], planner, {"camylla.r": "camylla.rodrigues"})
