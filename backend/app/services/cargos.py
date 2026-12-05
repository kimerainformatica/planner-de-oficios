"""Cargos da unidade: identificam a pessoa na lista de usuários, no menu e no bloco de assinatura dos documentos.

Cargo não dá acesso a nada: o que a pessoa vê e faz vem do perfil (master) e dos módulos liberados.

- `valor`: o código gravado em `usuarios.cargo`. Não muda nunca.
- `rotulo`: o nome mostrado (e impresso na assinatura dos documentos). Pode ser corrigido sem afetar quem já tem o cargo.
- `grupo`: só organiza o campo de seleção (um bloco com título por grupo, na ordem da lista). Não é gravado.

Os cargos de dentista saem do catálogo de especialidades (ESPECIALIDADES), na ordem dele: código `dentista_` + o
identificador da especialidade (hífen vira sublinhado) e nome "Dentista – " + o nome dela. Uma especialidade nova
ganha o seu cargo sem outra mudança no código.
"""

import re
import unicodedata
from dataclasses import dataclass

TAMANHO = 40  # usuarios.cargo


@dataclass(frozen=True)
class Especialidade:
    id: str  # identificador (minúsculas e hífen)
    nome: str


ESPECIALIDADES: tuple[Especialidade, ...] = (
    Especialidade("ortodontia", "Ortodontia"),
    Especialidade("clinica-geral", "Clínica Geral"),
    Especialidade("dentistica", "Dentística"),
    Especialidade("endodontia", "Endodontia"),
    Especialidade("periodontia", "Periodontia"),
    Especialidade("protese", "Prótese Dentária"),
    Especialidade("cirurgia", "Cirurgia Buco-Maxilo-Facial"),
    Especialidade("odontopediatria", "Odontopediatria"),
    Especialidade("pne", "Pacientes com Necessidades Especiais"),
    Especialidade("estomatologia", "Estomatologia"),
    Especialidade("radiologia", "Radiologia"),
    Especialidade("sorrir-movel", "Sorrir Móvel"),
)


@dataclass(frozen=True)
class Cargo:
    valor: str
    rotulo: str
    grupo: str


def cargos_de_dentista() -> list[tuple[str, str]]:
    return [(f"dentista_{e.id.replace('-', '_')}", f"Dentista – {e.nome}") for e in ESPECIALIDADES]


_GRUPOS: tuple[tuple[str, list[tuple[str, str]]], ...] = (
    ("Direção e gerência", [
        ("direcao_tecnica", "Direção Técnica"),
        ("direcao_clinica", "Direção Clínica"),
        ("direcao_administrativa", "Direção Administrativa"),
        ("direcao_a_externas", "Direção A/Externas"),
        ("gerencia_operacional", "Gerência Operacional"),
    ]),
    ("Administrativo", [
        ("analista_operacional", "Analista Operacional"),
        ("analista_administrativo", "Analista Administrativo"),
        ("prestacao_contas", "Prestação de Contas"),
        ("coordenacao_faturamento", "Coordenação de Faturamento"),
        ("coordenacao_rh", "Coordenação de RH"),
        ("auxiliar_administrativo", "Auxiliar Administrativo"),
    ]),
    ("Tecnologia da informação", [
        ("supervisao_ti", "Supervisão de T.I"),
        ("coordenacao_ti", "Coordenação de T.I"),
        ("tecnico_informatica", "Técnico de Informática"),
    ]),
    ("Qualidade e enfermagem", [
        ("enfermeira_nep_sciras", "Enfermeira do NEP/SCIRAS"),
        ("enfermeira_qualidade", "Enfermeira da Qualidade"),
        ("coordenacao_qualidade", "Coordenação da Qualidade"),
        ("enfermeira_cme", "Enfermeira do CME"),
    ]),
    ("Atendimento", [
        ("supervisao_atendimento", "Supervisão de Atendimento"),
        ("recepcionista", "Recepcionista"),
        ("callcenter", "Call center"),
    ]),
    ("Assistência odontológica", [
        ("auxiliar_bucal", "Auxiliar de Saúde Bucal (ASB)"),
        *cargos_de_dentista(),
    ]),
)

CARGOS: tuple[Cargo, ...] = tuple(Cargo(valor, rotulo, grupo) for grupo, itens in _GRUPOS for valor, rotulo in itens)
POR_VALOR: dict[str, Cargo] = {c.valor: c for c in CARGOS}

if len(POR_VALOR) != len(CARGOS) or any(len(c.valor) > TAMANHO for c in CARGOS):
    raise RuntimeError("Cargos: código repetido ou com mais de 40 caracteres")


def rotulo(valor: str | None) -> str | None:
    """O nome do cargo (None sem cargo). Um código fora da lista aparece como está, para não sumir da tela."""
    if not valor:
        return None
    cargo = POR_VALOR.get(valor)
    return cargo.rotulo if cargo else valor


def validar(valor: str | None) -> str | None:
    """Para gravar: vazio ou None apaga (None); um código da lista é gravado; qualquer outro é recusado."""
    if valor is None or not valor.strip():
        return None
    valor = valor.strip()
    if valor not in POR_VALOR:
        raise ValueError("Cargo inválido")
    return valor


# ---------- Cargo antigo (texto livre, até a migração 0022) → código ----------

_IGNORAR = {"DA", "DE", "DO", "DAS", "DOS", "E", "EM"}
# palavra (sem acento, maiúscula) → forma de comparação: "Tec." e "Técnica" = "Técnico", "Gerente" = "Gerência"…
_SINONIMOS = {
    "TEC": "TECNICO", "TECN": "TECNICO", "TECNICA": "TECNICO",
    "INFO": "INFORMATICA", "INF": "INFORMATICA",
    "GERENTE": "GERENCIA", "GER": "GERENCIA",
    "DIRETOR": "DIRECAO", "DIRETORA": "DIRECAO", "DIR": "DIRECAO",
    "COORDENADOR": "COORDENACAO", "COORDENADORA": "COORDENACAO", "COORD": "COORDENACAO",
    "SUPERVISOR": "SUPERVISAO", "SUPERVISORA": "SUPERVISAO", "SUP": "SUPERVISAO",
    "ENFERMEIRO": "ENFERMEIRA", "ENF": "ENFERMEIRA",
    "AUX": "AUXILIAR", "ADM": "ADMINISTRATIVO", "ADMINISTRATIVA": "ADMINISTRATIVO",
    "RECEPCAO": "RECEPCIONISTA", "ATENDENTE": "RECEPCIONISTA",
}


def _palavras(texto: str) -> frozenset[str]:
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().upper()
    plano = re.sub(r"\bT\.\s?I\b\.?", "TI", plano)
    return frozenset(_SINONIMOS.get(p, p) for p in re.findall(r"[A-Z0-9]+", plano) if p not in _IGNORAR)


def do_texto(texto: str | None) -> str | None:
    """O código do cargo escrito à mão (ex.: "TEC. INFORMATICA" → tecnico_informatica). None se nenhum cargo da
    lista tiver as mesmas palavras (ou o mesmo código, ou a mesma sigla)."""
    if not texto or not texto.strip():
        return None
    if texto.strip() in POR_VALOR:
        return texto.strip()
    palavras = _palavras(texto)
    junto = "".join(sorted(palavras))
    for cargo in CARGOS:
        candidatas = {_palavras(cargo.rotulo), _palavras(cargo.valor.replace("_", " "))}
        sigla = re.search(r"\(([^)]+)\)", cargo.rotulo)  # "Auxiliar de Saúde Bucal (ASB)"
        if sigla:
            candidatas |= {_palavras(sigla.group(1)), _palavras(cargo.rotulo[:sigla.start()])}
        if palavras in candidatas or junto in {"".join(sorted(c)) for c in candidatas}:
            return cargo.valor
    return None
