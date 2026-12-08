from typing import Annotated

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.deps import DbDep, SettingsDep, UsuarioDep, exigir_cpf_livre
from app.models import Usuario
from app.schemas import PrimeiroAcesso, RegistroConselho, Token, TrocaSenha, UsuarioOut
from app.seguranca import criar_token, gerar_hash_senha, verificar_senha
from app.services import cargos, hierarquia, limite_login, visao_clinica
from app.services.auditoria import Acao, campos_legiveis, registrar

log = logging.getLogger("planner.login")

router = APIRouter(prefix="/api/auth", tags=["Autenticação"])


@router.post("/login", response_model=Token)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: DbDep, settings: SettingsDep
):
    ip = request.client.host if request.client else "?"
    limite_login.verificar(form.username, ip)  # 429 enquanto durar um bloqueio
    usuario = db.scalar(select(Usuario).where(Usuario.login == form.username))
    if usuario is None or not usuario.ativo or not verificar_senha(form.password, usuario.senha_hash):
        if limite_login.registrar_erro(form.username, ip, settings):
            log.warning("Login %r bloqueado por %d min após %d senhas erradas (computador %s)", form.username,
                        settings.login_bloqueio_minutos, settings.login_max_tentativas, ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login ou senha incorretos")
    limite_login.registrar_sucesso(form.username, ip)
    hierarquia.preparar(db, usuario)  # o "ve_equipe" já sai certo no login
    return Token(
        access_token=criar_token(usuario.id, usuario.perfil.value, usuario.sessao_versao, settings),
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.get("/me", response_model=UsuarioOut)
def eu(usuario: UsuarioDep):
    return usuario


@router.post("/sair", status_code=status.HTTP_204_NO_CONTENT, summary="Sai do sistema (e da Visão Clínica)")
def sair(usuario: UsuarioDep, settings: SettingsDep):
    """A sessão daqui acaba no navegador (o front apaga o token). Com a integração ligada, as sessões da pessoa na
    Visão Clínica também são encerradas: sair de um sai dos dois (computador compartilhado do setor)."""
    visao_clinica.avisar_mudanca(usuario, settings, encerrar_sessoes=True)


def _conferir_senha_atual(usuario: Usuario, senha_atual: str | None) -> None:
    if not senha_atual or not verificar_senha(senha_atual, usuario.senha_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A senha atual não confere")


def _trocar_senha(usuario: Usuario, senha_atual: str | None, senha_nova: str, mudancas: dict) -> None:
    _conferir_senha_atual(usuario, senha_atual)
    if verificar_senha(senha_nova, usuario.senha_hash):
        raise HTTPException(422, "A nova senha precisa ser diferente da atual")
    usuario.senha_hash = gerar_hash_senha(senha_nova)
    usuario.trocar_senha = False
    usuario.sessao_versao += 1  # encerra as outras sessões; quem trocou recebe um token novo
    mudancas["senha"] = {"de": None, "para": "trocada pela própria pessoa"}


def _gravar_registro(usuario: Usuario, registro: RegistroConselho, mudancas: dict) -> None:
    try:
        cargos.conferir_para_cargo(usuario.cargo, registro.conselho)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from erro
    antes = usuario.conselho_registro
    usuario.conselho, usuario.conselho_numero, usuario.conselho_uf = registro.conselho, registro.numero, registro.uf
    if usuario.conselho_registro != antes:
        mudancas["conselho"] = {"de": antes, "para": usuario.conselho_registro}


def _salvar(db, usuario: Usuario, mudancas: dict, settings) -> None:
    if mudancas:
        registrar(db, usuario, Acao.USUARIO_ALTERADO,
                  f"Alterou o próprio cadastro: {usuario.nome} ({campos_legiveis(mudancas)})",
                  ref=f"Usuário {usuario.login}", detalhes=mudancas)
    db.commit()
    if mudancas:  # a Visão Clínica recebe o registro novo; a senha nova encerra as sessões abertas lá
        visao_clinica.avisar_mudanca(usuario, settings, encerrar_sessoes="senha" in mudancas)


@router.post("/primeiro-acesso", response_model=Token, summary="Conclui o primeiro acesso")
def primeiro_acesso(dados: PrimeiroAcesso, usuario: UsuarioDep, db: DbDep, settings: SettingsDep):
    """Com a senha provisória (criada ou redefinida por um administrador), a pessoa escolhe a própria senha; se o
    cargo exige registro no conselho (CRO, COREN, CRM…) e o cadastro não tem, informa o registro; se o cadastro não
    tem o CPF, informa o CPF (2.10). Enquanto faltar alguma dessas coisas, o resto da API responde 403. Devolve um
    token novo (a troca encerra as outras sessões)."""
    mudancas: dict = {}
    if usuario.trocar_senha and not dados.senha_nova:
        raise HTTPException(422, "Escolha a sua nova senha")
    if usuario.conselho_pendente and not (dados.registro and dados.registro.conselho):
        exigidos = " ou ".join(cargos.conselhos_exigidos(usuario.cargo))
        raise HTTPException(422, f"Informe o seu registro no {exigidos}")
    if dados.cpf and usuario.cpf and dados.cpf != usuario.cpf:
        raise HTTPException(422, "O seu CPF já está no cadastro: para corrigir, fale com o administrador")
    if usuario.cpf_pendente:
        if not dados.cpf:
            raise HTTPException(422, "Informe o seu CPF")
        exigir_cpf_livre(db, dados.cpf, usuario.id)
    if dados.senha_nova:
        _trocar_senha(usuario, dados.senha_atual, dados.senha_nova, mudancas)
    if dados.registro and dados.registro.conselho:
        _gravar_registro(usuario, dados.registro, mudancas)
    if dados.cpf and not usuario.cpf:
        usuario.cpf = dados.cpf
        mudancas["cpf"] = {"de": None, "para": "informado pela própria pessoa"}  # sem o número no histórico
    _salvar(db, usuario, mudancas, settings)
    return Token(
        access_token=criar_token(usuario.id, usuario.perfil.value, usuario.sessao_versao, settings),
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.post("/senha", response_model=Token, summary="Troca a própria senha")
def trocar_senha(dados: TrocaSenha, usuario: UsuarioDep, db: DbDep, settings: SettingsDep):
    """Pede a senha atual. Encerra as sessões abertas em outros computadores e devolve um token novo."""
    mudancas: dict = {}
    _trocar_senha(usuario, dados.senha_atual, dados.senha_nova, mudancas)
    _salvar(db, usuario, mudancas, settings)
    return Token(
        access_token=criar_token(usuario.id, usuario.perfil.value, usuario.sessao_versao, settings),
        usuario=UsuarioOut.model_validate(usuario),
    )


@router.put("/registro", response_model=UsuarioOut, summary="Atualiza o próprio registro no conselho")
def atualizar_registro(dados: RegistroConselho, usuario: UsuarioDep, db: DbDep, settings: SettingsDep):
    """O registro no conselho de classe (conselho, número e UF). Quem tem um cargo que exige registro não pode
    apagá-lo; só trocar."""
    if not dados.conselho and cargos.conselhos_exigidos(usuario.cargo):
        raise HTTPException(422, "O seu cargo exige o registro no conselho")
    mudancas: dict = {}
    if dados.conselho:
        _gravar_registro(usuario, dados, mudancas)
    elif usuario.conselho_registro:
        mudancas["conselho"] = {"de": usuario.conselho_registro, "para": None}
        usuario.conselho = usuario.conselho_numero = usuario.conselho_uf = None
    _salvar(db, usuario, mudancas, settings)
    return usuario
