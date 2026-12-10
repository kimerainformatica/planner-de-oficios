"""Regras da manutenção preventiva (módulo Manutenções Integradas).

- **Plano**: a rotina de uma empresa técnica (o que fazer, onde, o checklist) e a periodicidade, definida pelo
  administrador. Opcional: a data que cai no fim de semana passa para a segunda-feira (`dia_util`).
- **Preventiva**: cada data prevista do plano. São criadas com antecedência (`HORIZONTE_DIAS`) e completadas
  sempre que as telas são abertas (`garantir`), sem tarefa agendada.
- **Realização**: registrada pelo técnico da empresa (ou pelo operacional/administrador), com evidência opcional.
- **Reagendamento**: quem fiscaliza muda a data de uma preventiva, com o motivo; a do cronograma fica em
  `data_original` e o plano não cria outra no lugar.
- **Cronograma**: o ano inteiro, plano por plano. As datas além do horizonte são calculadas (`projetar`), não gravadas.
- **Ateste**: o operacional ou o administrador confirma que o serviço foi feito. É a base da fiscalização.

A situação é calculada na hora (`situacao`): a preventiva conta como feita no prazo até `tolerancia_dias` dias
depois da data prevista.
"""

import calendar
import enum
from collections.abc import Iterator
from datetime import date, timedelta
from itertools import islice

from sqlalchemy import ColumnElement, false, func, select, true
from sqlalchemy.orm import Session

from app.models import PlanoPreventiva, Preventiva, StatusPreventiva, UnidadePeriodo, Usuario
from app.services import manutencao as regras

HORIZONTE_DIAS = 90  # as preventivas são criadas até esta distância (e sempre existe a próxima de cada plano)
AVISO_DIAS = 7  # a preventiva entra "na janela" quando faltam até N dias para a data prevista
RETROATIVO_DIAS = 60  # um plano novo pode começar até N dias atrás (para registrar o que já venceu)
ANTECIPACAO_DIAS = 90  # a realização pode ser registrada até N dias antes da data prevista
MAX_OCORRENCIAS = 2000  # trava de segurança da geração


class SituacaoPreventiva(str, enum.Enum):
    PROGRAMADA = "PROGRAMADA"  # ainda longe da data
    NA_JANELA = "NA_JANELA"  # perto da data, ou depois dela mas dentro da tolerância
    ATRASADA = "ATRASADA"  # passou da tolerância sem registro
    REALIZADA = "REALIZADA"  # feita no prazo
    REALIZADA_COM_ATRASO = "REALIZADA_COM_ATRASO"
    NAO_REALIZADA = "NAO_REALIZADA"


PENDENTES = {SituacaoPreventiva.PROGRAMADA, SituacaoPreventiva.NA_JANELA, SituacaoPreventiva.ATRASADA}

_NOMES = {
    (1, UnidadePeriodo.DIAS): "diária",
    (1, UnidadePeriodo.SEMANAS): "semanal",
    (2, UnidadePeriodo.SEMANAS): "quinzenal",
    (1, UnidadePeriodo.MESES): "mensal",
    (2, UnidadePeriodo.MESES): "bimestral",
    (3, UnidadePeriodo.MESES): "trimestral",
    (4, UnidadePeriodo.MESES): "quadrimestral",
    (6, UnidadePeriodo.MESES): "semestral",
    (12, UnidadePeriodo.MESES): "anual",
}
_PLURAL = {UnidadePeriodo.DIAS: "dias", UnidadePeriodo.SEMANAS: "semanas", UnidadePeriodo.MESES: "meses"}


def periodicidade(intervalo: int, unidade: UnidadePeriodo) -> str:
    """(3, MESES) → "trimestral"; (45, DIAS) → "a cada 45 dias"."""
    return _NOMES.get((intervalo, unidade)) or f"a cada {intervalo} {_PLURAL[unidade]}"


def data_da_ocorrencia(inicio: date, k: int, intervalo: int, unidade: UnidadePeriodo) -> date:
    """A k-ésima data do plano (k = 0 é o início). Nos meses, mantém o dia do início (ou o último dia do mês)."""
    n = k * intervalo
    if unidade == UnidadePeriodo.DIAS:
        return inicio + timedelta(days=n)
    if unidade == UnidadePeriodo.SEMANAS:
        return inicio + timedelta(weeks=n)
    meses = inicio.month - 1 + n
    ano, mes = inicio.year + meses // 12, meses % 12 + 1
    return date(ano, mes, min(inicio.day, calendar.monthrange(ano, mes)[1]))


def _no_dia_util(d: date) -> date:
    """Sábado e domingo passam para a segunda-feira."""
    return d + timedelta(days=7 - d.weekday()) if d.weekday() >= 5 else d


def ocorrencias(plano: PlanoPreventiva, desde: date | None = None) -> Iterator[date]:
    """As datas do plano, em ordem e sem repetir, a partir de `desde` (ou do início). Não tem fim: corte em quem usa."""
    k = 0
    if desde is not None and desde > plano.inicio:
        # Começa perto de `desde` (um pouco antes, com folga), sem passar por todas as datas desde o início
        dias = {UnidadePeriodo.DIAS: 1, UnidadePeriodo.SEMANAS: 7, UnidadePeriodo.MESES: 31}[plano.unidade]
        k = max(0, (desde - plano.inicio).days // (dias * plano.intervalo) - 3)
    ultima = None
    while True:
        d = data_da_ocorrencia(plano.inicio, k, plano.intervalo, plano.unidade)
        d = _no_dia_util(d) if plano.dia_util else d
        k += 1
        if (desde is None or d >= desde) and d != ultima:
            ultima = d
            yield d


def limite(p: Preventiva) -> date:
    """Último dia em que a preventiva ainda conta como feita no prazo."""
    return p.data_prevista + timedelta(days=p.plano.tolerancia_dias)


def situacao(p: Preventiva, hoje: date) -> SituacaoPreventiva:
    if p.status == StatusPreventiva.NAO_REALIZADA:
        return SituacaoPreventiva.NAO_REALIZADA
    if p.status == StatusPreventiva.REALIZADA:
        no_prazo = p.realizada_em is not None and p.realizada_em <= limite(p)
        return SituacaoPreventiva.REALIZADA if no_prazo else SituacaoPreventiva.REALIZADA_COM_ATRASO
    if hoje > limite(p):
        return SituacaoPreventiva.ATRASADA
    if hoje >= p.data_prevista - timedelta(days=AVISO_DIAS):
        return SituacaoPreventiva.NA_JANELA
    return SituacaoPreventiva.PROGRAMADA


def aguardando_ateste(p: Preventiva) -> bool:
    return p.status == StatusPreventiva.REALIZADA and p.atestada_em is None


# ---------- visibilidade ----------


def escopo(usuario: Usuario) -> ColumnElement[bool]:
    """Operacional, admin e master veem as preventivas de todas as empresas; o técnico, as da empresa dele."""
    if regras.eh_tecnico(usuario):
        empresa = regras.empresa_do_tecnico(usuario)
        return Preventiva.empresa_id == empresa if empresa is not None else false()
    return true()


def escopo_planos(usuario: Usuario) -> ColumnElement[bool]:
    if regras.eh_tecnico(usuario):
        empresa = regras.empresa_do_tecnico(usuario)
        return PlanoPreventiva.empresa_id == empresa if empresa is not None else false()
    return true()


def eh_fiscal(usuario: Usuario) -> bool:
    """Quem atesta e fiscaliza: o operacional ou o administrador (nunca o técnico da empresa)."""
    return regras.eh_operacional(usuario) or regras.eh_admin(usuario)


# ---------- geração das datas ----------


def gerar(db: Session, plano: PlanoPreventiva, hoje: date, desde: date | None = None) -> int:
    """Cria as preventivas do plano que ainda não existem, do início até o horizonte, e garante a próxima.

    `desde`: não cria nada antes desta data (usado depois de mudar a periodicidade, para não inventar atrasos).
    Devolve quantas criou (sem commit).
    """
    if not plano.ativo:
        return 0
    existentes = set()
    if plano.id:
        for prevista, original in db.execute(select(Preventiva.data_prevista, Preventiva.data_original)
                                             .where(Preventiva.plano_id == plano.id)):
            existentes.update(d for d in (prevista, original) if d)  # a reagendada também ocupa a data de origem
    fim = hoje + timedelta(days=HORIZONTE_DIAS)
    tem_futura = any(d > hoje for d in existentes)  # sempre existe uma data depois de hoje
    criadas = 0
    for prevista in islice(ocorrencias(plano, desde), MAX_OCORRENCIAS):
        if prevista > fim and tem_futura:
            break
        if prevista not in existentes:
            db.add(Preventiva(plano=plano, empresa_id=plano.empresa_id, data_prevista=prevista))
            criadas += 1
        tem_futura = tem_futura or prevista > hoje
    return criadas


def garantir(db: Session, hoje: date) -> None:
    """Completa as datas dos planos ativos (chamada ao abrir as telas). Nunca preenche para trás."""
    # A última data de cada plano numa consulta só (a tela de avisos chama isto a cada minuto)
    prevista, original = func.max(Preventiva.data_prevista), func.max(Preventiva.data_original)
    ultimas = {pid: max(d for d in datas if d) for pid, *datas in db.execute(
        select(Preventiva.plano_id, prevista, original).group_by(Preventiva.plano_id))}
    criadas = 0
    for plano in db.scalars(select(PlanoPreventiva).where(PlanoPreventiva.ativo.is_(True))).all():
        ultima = ultimas.get(plano.id)
        if ultima is not None and ultima > hoje + timedelta(days=HORIZONTE_DIAS):
            continue  # já passou do horizonte: nada a criar
        criadas += gerar(db, plano, hoje, desde=ultima + timedelta(days=1) if ultima else hoje)
    if criadas:
        db.commit()


def refazer_futuras(db: Session, plano: PlanoPreventiva, hoje: date) -> None:
    """Depois de mudar a periodicidade, o início ou a situação do plano: troca as preventivas ainda programadas
    de hoje em diante pelas datas novas. O que já venceu, foi registrado ou foi reagendado à mão fica como está
    (com o plano desativado, saem também as reagendadas)."""
    for p in list(plano.preventivas):
        if p.status == StatusPreventiva.PROGRAMADA and p.data_prevista >= hoje and not (plano.ativo and p.data_original):
            plano.preventivas.remove(p)  # delete-orphan apaga
    db.flush()
    gerar(db, plano, hoje, desde=hoje)


# ---------- cronograma ----------


def projetar(plano: PlanoPreventiva, existentes: list[Preventiva], hoje: date, ate: date) -> list[date]:
    """As datas do plano ainda não gravadas, depois da última existente até `ate` (para o cronograma do ano)."""
    if not plano.ativo:
        return []
    ultima = max((d for p in existentes for d in (p.data_prevista, p.data_original) if d), default=None)
    desde = max(hoje, ultima + timedelta(days=1)) if ultima else hoje
    saida = []
    for d in ocorrencias(plano, desde):
        if d > ate:
            return saida
        saida.append(d)


def cronograma(planos: list[PlanoPreventiva], ano: int, hoje: date) -> list[dict]:
    """O ano de cada plano: em cada mês, as preventivas gravadas (com a situação) e as datas projetadas (situação
    nula). Plano sem nenhuma no ano não aparece."""
    saida = []
    for plano in planos:
        meses: list[list[tuple[date, Preventiva | None]]] = [[] for _ in range(12)]
        for p in plano.preventivas:
            if p.data_prevista.year == ano:
                meses[p.data_prevista.month - 1].append((p.data_prevista, p))
        for d in projetar(plano, plano.preventivas, hoje, date(ano, 12, 31)):
            if d.year == ano:
                meses[d.month - 1].append((d, None))
        if any(meses):
            for m in meses:
                m.sort(key=lambda x: x[0])
            saida.append({"plano": plano, "meses": meses})
    return saida


# ---------- checklist ----------


class ResultadoItem(str, enum.Enum):
    """A mesma escala das auditorias da unidade."""

    C = "C"
    NC = "NC"
    PC = "PC"
    NA = "NA"


ROTULO_ITEM = {ResultadoItem.C: "Conforme", ResultadoItem.NC: "Não conforme", ResultadoItem.PC: "Parcialmente conforme",
               ResultadoItem.NA: "Não se aplica"}


def nao_conformes(p: Preventiva) -> list[dict]:
    """Os itens do checklist que saíram não conformes ou parcialmente conformes."""
    return [i for i in p.checklist or [] if i["resultado"] in ("NC", "PC")]


# ---------- indicadores ----------


def resumo_por_empresa(preventivas: list[Preventiva], hoje: date) -> list[dict]:
    """Previsto x realizado por empresa, para a fiscalização.

    O cumprimento considera só o que já deveria ter sido feito: as realizadas, as não realizadas e as atrasadas.
    """
    por_empresa: dict[int, dict] = {}
    for p in preventivas:
        s = situacao(p, hoje)
        r = por_empresa.setdefault(p.empresa_id, dict(
            empresa=p.empresa, previstas=0, realizadas=0, no_prazo=0, com_atraso=0, atrasadas=0, nao_realizadas=0,
            aguardando_ateste=0, atestadas=0))
        r["previstas"] += 1
        if p.status == StatusPreventiva.REALIZADA:
            r["realizadas"] += 1
            r["no_prazo" if s == SituacaoPreventiva.REALIZADA else "com_atraso"] += 1
            r["aguardando_ateste" if p.atestada_em is None else "atestadas"] += 1
        elif s == SituacaoPreventiva.ATRASADA:
            r["atrasadas"] += 1
        elif s == SituacaoPreventiva.NAO_REALIZADA:
            r["nao_realizadas"] += 1
    saida = []
    for r in sorted(por_empresa.values(), key=lambda r: r["empresa"].nome):
        devidas = r["realizadas"] + r["atrasadas"] + r["nao_realizadas"]
        r["cumprimento_pct"] = round(100 * r["realizadas"] / devidas, 1) if devidas else None
        saida.append(r)
    return saida
