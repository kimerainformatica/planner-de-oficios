"""Os testes usam SQLite em memória; em produção o banco é o MySQL do docker-compose."""

import zlib
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.database import Base, get_db
from app.deps import get_agora, get_hoje
from app.main import app
from app.models import EmpresaManutencao, Modulo, Perfil, Usuario, UsuarioModulo
from app.seguranca import gerar_hash_senha
from app.services import cargos, limite_login, manutencao, modelos_documento, tipos

def cpf_de_teste(n: int) -> str:
    """Um CPF válido (com os dígitos verificadores) a partir de um número de 9 dígitos."""
    cpf = f"{n:09d}"
    for k in (9, 10):
        cpf += str(sum(int(d) * (k + 1 - i) for i, d in enumerate(cpf)) * 10 % 11 % 10)
    return cpf


# 2.10: quem não tem CPF no cadastro o informa no próximo acesso (o técnico terceirizado, não). Ana e Bruno têm os
# CPFs usados nos testes do GOV.BR.
CPF_TESTE = {"master": cpf_de_teste(300000001), "admin": cpf_de_teste(300000002), "ana": "52998224725",
             "bruno": "11144477735", "marta": cpf_de_teste(300000005), "paulo": cpf_de_teste(300000006)}

HOJE = date(2026, 10, 20)  # terça-feira
AGORA = datetime(2026, 10, 20, 10, 0)  # terça-feira, 10:00


@pytest.fixture
def estado():
    """Permite que um teste altere a data "de hoje" vista pela API."""
    return {"hoje": HOJE, "agora": AGORA}


@pytest.fixture
def api(tmp_path, estado):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(engine, "connect", lambda conexao, _: conexao.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    Sessao = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    limite_login.limpar()
    cargos.esquecer_nomes()  # nenhum cargo renomeado por um teste anterior
    with Sessao() as db:
        tipos.semear(db)
        modelos_documento.semear(db)  # ofício e memorando
        manutencao.semear_empresas(db)  # MSI, REALIZA PREDIAL, REALIZA CLIMATIZAÇÃO
        empresa = {e.nome: e for e in db.query(EmpresaManutencao)}

        def acesso(modulo, perfil, empresa=None):
            return UsuarioModulo(modulo=modulo, perfil=perfil, empresa=empresa)

        db.add_all(
            [
                Usuario(nome="Master", login="master", senha_hash=gerar_hash_senha("senha-master"), cpf=CPF_TESTE["master"],
                        perfil=Perfil.MASTER),
                # Admin e clientes do módulo Ofícios (o papel em cada módulo fica em usuario_modulos)
                Usuario(nome="Admin", login="admin", senha_hash=gerar_hash_senha("senha-admin"), cpf=CPF_TESTE["admin"],
                        modulos=[acesso(Modulo.OFICIOS, Perfil.ADMIN)]),
                Usuario(nome="Ana", login="ana", senha_hash=gerar_hash_senha("senha-ana"), cpf=CPF_TESTE["ana"],
                        modulos=[acesso(Modulo.OFICIOS, Perfil.CLIENTE)]),
                Usuario(nome="Bruno", login="bruno", senha_hash=gerar_hash_senha("senha-bruno"), cpf=CPF_TESTE["bruno"],
                        modulos=[acesso(Modulo.OFICIOS, Perfil.CLIENTE)]),
                # Operacionais das Manutenções Integradas: pela regra, também são clientes do módulo Ofícios
                Usuario(nome="Marta", login="marta", senha_hash=gerar_hash_senha("senha-marta"), cpf=CPF_TESTE["marta"],
                        modulos=[acesso(Modulo.MANUTENCAO, Perfil.ADMIN), acesso(Modulo.OFICIOS, Perfil.CLIENTE)]),
                Usuario(nome="Paulo", login="paulo", senha_hash=gerar_hash_senha("senha-paulo"), cpf=CPF_TESTE["paulo"],
                        modulos=[acesso(Modulo.MANUTENCAO, Perfil.CLIENTE), acesso(Modulo.OFICIOS, Perfil.CLIENTE)]),
                # Técnicos das Manutenções Integradas, cada um de uma empresa
                Usuario(nome="Tiago", login="tiago", senha_hash=gerar_hash_senha("senha-tiago"),
                        modulos=[acesso(Modulo.MANUTENCAO, Perfil.TECNICO, empresa["MSI"])]),
                Usuario(nome="Carla", login="carla", senha_hash=gerar_hash_senha("senha-carla"),
                        modulos=[acesso(Modulo.MANUTENCAO, Perfil.TECNICO, empresa["REALIZA CLIMATIZAÇÃO"])]),
            ]
        )
        db.commit()

    def db_teste():
        with Sessao() as db:
            yield db

    # Limites de alerta fixos nos testes (15/30), independentes do .env; o padrão real é testado à parte
    settings = Settings(
        database_url="sqlite://", jwt_secret="chave-de-teste-" * 4, storage_dir=tmp_path / "storage", upload_max_mb=1,
        dias_atencao=15, dias_critico=30, unidade_nome="", unidade_descricao="",
    )
    app.dependency_overrides[get_db] = db_teste
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_hoje] = lambda: estado["hoje"]
    app.dependency_overrides[get_agora] = lambda: estado["agora"]
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def entrar_pela_primeira_vez(api, login, senha):
    """Quem foi criado pela API entra com a senha provisória e troca por outra (o primeiro acesso).
    Devolve o cabeçalho de autorização já com a sessão nova."""
    r = api.post("/api/auth/login", data={"username": login, "password": senha})
    assert r.status_code == 200, r.text
    dados = {"senha_atual": senha, "senha_nova": f"{senha}-nova"}
    if r.json()["usuario"]["cpf_pendente"]:  # 2.10: sem CPF no cadastro, a pessoa informa o dela
        dados["cpf"] = cpf_de_teste(400000000 + zlib.crc32(login.encode()) % 10**8)
    r = api.post("/api/auth/primeiro-acesso", json=dados,
                 headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _token(api, login):
    r = api.post("/api/auth/login", data={"username": login, "password": f"senha-{login}"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def master(api):
    return _token(api, "master")


@pytest.fixture
def admin(api):
    return _token(api, "admin")


@pytest.fixture
def ana(api):
    return _token(api, "ana")


@pytest.fixture
def bruno(api):
    return _token(api, "bruno")


@pytest.fixture
def marta(api):
    """Administradora só do módulo Manutenções Integradas."""
    return _token(api, "marta")


@pytest.fixture
def paulo(api):
    """Operacional (cliente) só do módulo Manutenções Integradas."""
    return _token(api, "paulo")


@pytest.fixture
def tiago(api):
    """Técnico da MSI."""
    return _token(api, "tiago")


@pytest.fixture
def carla(api):
    """Técnica da REALIZA CLIMATIZAÇÃO."""
    return _token(api, "carla")
