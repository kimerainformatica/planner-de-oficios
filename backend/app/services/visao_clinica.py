"""Integração com a Visão Clínica: o PLANNER ACQUA é o dono dos usuários (login, senha, cargo, conselho e acessos).

- **Acessos:** os módulos da Visão Clínica (VC_CLINICA, VC_FATURAMENTO, VC_AUDITORIAS) ficam no mesmo cadastro de
  acessos dos módulos daqui (`usuario_modulos`). Só o MASTER libera; ADMIN em VC_AUDITORIAS = aprova os relatórios.
- **Passe de entrada:** quem tem acesso clica num cartão da Visão Clínica no Início; o PLANNER ACQUA gera um passe
  (JWT HS256 com a chave combinada INTEGRACAO_SEGREDO), válido por 60 s e de uso único (`jti`), e o navegador abre
  a Visão Clínica com ele. Lá o passe é conferido e vira a sessão normal de lá.
- **Aviso de mudança:** quando o cadastro de alguém muda aqui (nome, cargo, conselho, acessos, bloqueio, senha) ou a
  pessoa sai do sistema, este servidor avisa a Visão Clínica com um token do mesmo tipo (`typ` "sincronizacao"), para
  ela atualizar a pessoa e, se for o caso, encerrar as sessões abertas lá. O aviso vai em segundo plano: a Visão
  Clínica fora do ar não trava nada aqui.
- **Reconciliação:** um aviso pode se perder (a Visão Clínica reiniciando, rede fora). Por isso, a cada
  INTEGRACAO_RECONCILIAR_MINUTOS (padrão 5) este servidor manda a lista completa das pessoas (`typ`
  "reconciliacao"); a Visão Clínica acerta quem estiver diferente e encerra as sessões de quem foi bloqueado, perdeu
  o acesso ou trocou a senha (`versao`). Se o envio falhar, tenta de novo a cada 30 s até conseguir.
"""

import json
import logging
import threading
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select

from app.config import Settings
from app.models import Modulo, Usuario
from app.services.modulos import CATALOGO

log = logging.getLogger("planner.visao_clinica")

EMISSOR = "planner-acqua"
DESTINATARIO = "visao-clinica"
VALIDADE = timedelta(seconds=60)
# Os nomes usados na Visão Clínica e o módulo correspondente daqui
MODULOS: dict[str, Modulo] = {
    "clinica": Modulo.VC_CLINICA, "faturamento": Modulo.VC_FATURAMENTO, "auditorias": Modulo.VC_AUDITORIAS,
}
NOMES = {m: CATALOGO[modulo].nome for m, modulo in MODULOS.items()}
DESCRICOES = {m: CATALOGO[modulo].descricao for m, modulo in MODULOS.items()}
TENTAR_DE_NOVO = 30  # segundos entre as tentativas enquanto a Visão Clínica não responde


def acessos(usuario: Usuario) -> dict[str, bool]:
    """Acessos da pessoa na Visão Clínica. O MASTER tem todos (lá ele é master)."""
    return {**{m: usuario.tem_acesso(modulo) for m, modulo in MODULOS.items()},
            "aprova": usuario.eh_admin_no(Modulo.VC_AUDITORIAS)}


def modulos_liberados(usuario: Usuario) -> list[str]:
    a = acessos(usuario)
    return [m for m in MODULOS if a[m]]


def dados(usuario: Usuario) -> dict:
    """O que a Visão Clínica recebe da pessoa (no passe, no aviso e na reconciliação). Sem senha nem CPF. `versao`
    sobe quando a senha muda: lá as sessões abertas antes disso são encerradas."""
    return {
        "sub": str(usuario.id), "login": usuario.login, "nome": usuario.nome, "ativo": bool(usuario.ativo),
        "papel": "admin" if usuario.eh_master else "equipe", "cargo": usuario.cargo,
        "conselho": usuario.conselho, "conselho_numero": usuario.conselho_numero, "conselho_uf": usuario.conselho_uf,
        "acessos": acessos(usuario), "versao": int(usuario.sessao_versao or 0),
    }


def _assinar(corpo: dict, settings: Settings, tipo: str) -> str:
    agora = datetime.now(UTC)
    return jwt.encode({**corpo, "typ": tipo, "iss": EMISSOR, "aud": DESTINATARIO, "iat": agora,
                       "exp": agora + VALIDADE, "jti": uuid.uuid4().hex}, settings.integracao_segredo, algorithm="HS256")


def _token(usuario: Usuario, settings: Settings, tipo: str, extras: dict | None = None) -> str:
    return _assinar({**dados(usuario), **(extras or {})}, settings, tipo)


def ler_token(token: str, settings: Settings) -> dict:
    """Confere um token desta integração (usado nos testes e por quem precisar conferir o que foi enviado)."""
    return jwt.decode(token, settings.integracao_segredo, algorithms=["HS256"], audience=DESTINATARIO,
                      issuer=EMISSOR)


_pedidos_usados: dict[str, float] = {}  # jti -> quando vence (uso único dos pedidos da Visão Clínica)


def ler_pedido_da_visao_clinica(token: str, settings: Settings, tipo: str) -> dict:
    """Pedido assinado pela Visão Clínica (servidor a servidor, a mesma chave): HS256, emissor e destino trocados,
    validade curta e uso único. ValueError se não servir."""
    try:
        corpo = jwt.decode(token, settings.integracao_segredo, algorithms=["HS256"], audience=EMISSOR,
                           issuer=DESTINATARIO, options={"require": ["exp", "iat", "jti", "sub"]}, leeway=30)
    except jwt.PyJWTError as erro:
        raise ValueError("Pedido da Visão Clínica inválido") from erro
    if corpo.get("typ") != tipo or corpo["exp"] - corpo["iat"] > 120 or not str(corpo["sub"]).isdigit():
        raise ValueError("Pedido da Visão Clínica inválido")
    agora = datetime.now(UTC).timestamp()
    for jti, vence in list(_pedidos_usados.items()):
        if vence < agora:
            _pedidos_usados.pop(jti, None)
    if corpo["jti"] in _pedidos_usados:
        raise ValueError("Pedido da Visão Clínica já usado")
    _pedidos_usados[corpo["jti"]] = corpo["exp"] + 60
    return corpo


def endereco(settings: Settings) -> str:
    return settings.visao_clinica_url.strip().rstrip("/")


def _endereco_interno(settings: Settings) -> str:
    return (settings.visao_clinica_url_interna.strip() or settings.visao_clinica_url.strip()).rstrip("/")


def endereco_de_entrada(usuario: Usuario, settings: Settings, destino: str | None) -> str:
    """O endereço que o navegador abre: a rota da Visão Clínica que confere o passe e abre a sessão de lá."""
    passe = _token(usuario, settings, "passe")
    parametros = f"passe={passe}" + (f"&destino={destino}" if destino else "")
    return f"{endereco(settings)}/api/auth/planner?{parametros}"


# ---------- envio (aviso de mudança e reconciliação) ----------

_acordar = threading.Event()  # um aviso falhou: a reconciliação tenta já, sem esperar os minutos
_estado = {"ok": True}  # para registrar no log só quando a Visão Clínica cai ou volta


def _post(url: str, token: str) -> bool:
    pedido = urllib.request.Request(url, data=json.dumps({"token": token}).encode(), method="POST",
                                    headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:  # noqa: S310 (endereço da configuração)
            resposta.read()
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        if _estado["ok"]:
            log.warning("A Visão Clínica não respondeu (%s); tentando de novo a cada %d s", erro, TENTAR_DE_NOVO)
        _estado["ok"] = False
        return False
    if not _estado["ok"]:
        log.info("A Visão Clínica voltou a responder")
    _estado["ok"] = True
    return True


def _enviar(url: str, token: str) -> None:
    """POST do aviso (trocado nos testes). Se falhar, a reconciliação corrige assim que a Visão Clínica voltar."""
    if not _post(url, token):
        _acordar.set()


def avisar_mudanca(usuario: Usuario, settings: Settings, encerrar_sessoes: bool = False) -> None:
    """Avisa a Visão Clínica que o cadastro mudou. `encerrar_sessoes`: senha trocada, bloqueio, acesso retirado ou a
    pessoa saiu daqui (as sessões abertas lá terminam na hora). Só pessoas já vinculadas lá são atualizadas."""
    if not settings.integracao_visao_clinica:
        return
    token = _token(usuario, settings, "sincronizacao", {"encerrar_sessoes": encerrar_sessoes})
    threading.Thread(target=_enviar, args=(f"{_endereco_interno(settings)}/api/integracao/usuarios", token),
                     daemon=True).start()


def token_reconciliacao(usuarios: list[Usuario], settings: Settings) -> str:
    """A lista completa das pessoas daqui (a Visão Clínica usa só as vinculadas lá; quem sumiu da lista é bloqueado)."""
    return _assinar({"usuarios": [dados(u) for u in usuarios]}, settings, "reconciliacao")


def reconciliar(db, settings: Settings) -> bool:
    """Manda a lista completa para a Visão Clínica. Devolve se ela recebeu."""
    if not settings.integracao_visao_clinica:
        return True
    usuarios = list(db.scalars(select(Usuario).order_by(Usuario.id)))
    return _post(f"{_endereco_interno(settings)}/api/integracao/reconciliar", token_reconciliacao(usuarios, settings))


def iniciar_reconciliacao(settings: Settings) -> None:
    """Thread em segundo plano do servidor (python -m app). Os testes não a iniciam."""
    if not settings.integracao_visao_clinica or settings.integracao_reconciliar_minutos <= 0:
        return
    from app.database import SessionLocal  # importado aqui: só o servidor de verdade usa o banco configurado

    def laco():
        espera = TENTAR_DE_NOVO  # a primeira logo depois de o servidor subir
        while True:
            _acordar.wait(espera)
            _acordar.clear()
            try:
                with SessionLocal() as db:
                    ok = reconciliar(db, settings)
            except Exception:
                log.exception("Falha ao reconciliar os usuários com a Visão Clínica")
                ok = False
            espera = settings.integracao_reconciliar_minutos * 60 if ok else TENTAR_DE_NOVO

    threading.Thread(target=laco, name="reconciliacao-visao-clinica", daemon=True).start()
