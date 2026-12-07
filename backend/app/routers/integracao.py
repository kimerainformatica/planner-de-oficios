"""Integração com a Visão Clínica: os cartões dela no Início e o passe de entrada (login único)."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.deps import DbDep, SettingsDep, UsuarioDep
from app.models import Usuario
from app.seguranca import verificar_senha
from app.services import limite_login, visao_clinica

router = APIRouter(prefix="/api/integracao", tags=["Integração"])


class ModuloVisaoClinica(BaseModel):
    modulo: Literal["clinica", "faturamento", "auditorias"]
    nome: str
    descricao: str


class VisaoClinicaOut(BaseModel):
    ligada: bool  # a integração está configurada neste servidor
    modulos: list[ModuloVisaoClinica]  # o que a pessoa pode abrir lá (vazio: nenhum cartão no Início)


class PedidoEntrada(BaseModel):
    destino: Literal["clinica", "faturamento", "auditorias"] | None = None


class Entrada(BaseModel):
    url: str  # o navegador abre este endereço (o passe vale 60 s e uma vez só)


@router.get("/visao-clinica", response_model=VisaoClinicaOut, summary="Módulos da Visão Clínica liberados")
def minha_visao_clinica(usuario: UsuarioDep, settings: SettingsDep):
    if not settings.integracao_visao_clinica:
        return VisaoClinicaOut(ligada=False, modulos=[])
    return VisaoClinicaOut(ligada=True, modulos=[
        ModuloVisaoClinica(modulo=m, nome=visao_clinica.NOMES[m], descricao=visao_clinica.DESCRICOES[m])
        for m in visao_clinica.modulos_liberados(usuario)
    ])


@router.post("/visao-clinica/entrar", response_model=Entrada, summary="Passe para entrar na Visão Clínica")
def entrar_na_visao_clinica(dados: PedidoEntrada, usuario: UsuarioDep, settings: SettingsDep):
    """Gera o passe de entrada (60 s, uso único) com os dados e os acessos da pessoa. A sessão aberta aqui e o
    primeiro acesso concluído (senha e conselho) já foram conferidos por `UsuarioDep`."""
    if not settings.integracao_visao_clinica:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "A integração com a Visão Clínica não está ligada")
    liberados = visao_clinica.modulos_liberados(usuario)
    if not liberados or (dados.destino and dados.destino not in liberados):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você não tem acesso a este módulo da Visão Clínica")
    return Entrada(url=visao_clinica.endereco_de_entrada(usuario, settings, dados.destino))


class PedidoAssinado(BaseModel):
    token: str


class Conferencia(BaseModel):
    ok: bool


@router.post("/visao-clinica/conferir-senha", response_model=Conferencia,
             summary="Confere a senha de quem assina um relatório na Visão Clínica (servidor a servidor)")
def conferir_senha(pedido: PedidoAssinado, request: Request, db: DbDep, settings: SettingsDep):
    """Quem é vinculado assina os relatórios de auditoria lá com a senha daqui. A Visão Clínica manda um pedido
    assinado com a chave combinada (60 s, uso único) e recebe só "confere ou não". Valem os mesmos bloqueios do login
    (429 depois de várias senhas erradas). Senha provisória não assina."""
    if not settings.integracao_visao_clinica:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "A integração com a Visão Clínica não está ligada")
    try:
        corpo = visao_clinica.ler_pedido_da_visao_clinica(pedido.token, settings, "conferir_senha")
    except ValueError as erro:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(erro)) from None
    usuario = db.get(Usuario, int(corpo["sub"]))
    login = usuario.login if usuario else f"#{corpo['sub']}"
    ip = request.client.host if request.client else "?"
    limite_login.verificar(login, ip)
    ok = (usuario is not None and bool(usuario.ativo) and not usuario.trocar_senha
          and verificar_senha(str(corpo.get("senha") or ""), usuario.senha_hash))
    if ok:
        limite_login.registrar_sucesso(login, ip)
    else:
        limite_login.registrar_erro(login, ip, settings)
    return Conferencia(ok=ok)
