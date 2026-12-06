"""Cargos da unidade: identificam a pessoa na lista de usuários, no menu e no bloco de assinatura dos documentos.

Cargo não dá acesso a nada: o que a pessoa vê e faz vem do perfil (master) e dos módulos liberados. O que ele muda é
o **registro no conselho de classe**: quem tem um cargo da saúde (dentista, ASB, enfermagem, medicina, radiologia,
direção técnica ou clínica) precisa ter o registro (CRO, COREN, CRM…) no cadastro; sem ele, o sistema pede o
registro no próximo acesso e só libera depois de informado.

- `valor`: o código gravado em `usuarios.cargo`. Não muda nunca.
- `rotulo`: o nome mostrado (e impresso na assinatura dos documentos): o nome do cargo como está na folha de
  pagamento. É o nome padrão: o MASTER pode renomear qualquer cargo na tela de Usuários (tabela `cargos_nomes`,
  migração 0024) sem afetar quem já tem o cargo. Os documentos já emitidos guardam o nome da época.
- `grupo`: só organiza o campo de seleção (um bloco com título por grupo, na ordem da lista). Não é gravado.

Os cargos de dentista saem do catálogo de especialidades (ESPECIALIDADES), na ordem dele: código `dentista_` + o
identificador da especialidade (hífen vira sublinhado) e nome "Cirurgião(ã)-Dentista – " + o nome dela. Uma
especialidade nova ganha o seu cargo (e a exigência do CRO) sem outra mudança no código.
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

ROTULO_DENTISTA = "Cirurgião(ã)-Dentista"


@dataclass(frozen=True)
class Cargo:
    valor: str
    rotulo: str
    grupo: str


def cargos_de_dentista() -> list[tuple[str, str]]:
    return [(f"dentista_{e.id.replace('-', '_')}", f"{ROTULO_DENTISTA} – {e.nome}") for e in ESPECIALIDADES]


_GRUPOS: tuple[tuple[str, list[tuple[str, str]]], ...] = (
    ("Direção e gerência", [
        ("diretor", "Diretor(a)"),
        ("direcao_tecnica", "Diretor(a) Técnico(a)"),
        ("direcao_clinica", "Diretor(a) Clínico(a)"),
        ("direcao_administrativa", "Diretor(a) Administrativo(a)"),
        ("direcao_a_externas", "Diretor(a) A/Externas"),
        ("gerencia_operacional", "Gerente Operacional"),
    ]),
    ("Administrativo", [
        ("analista_operacional", "Analista Operacional"),
        ("analista_administrativo", "Analista Administrativo"),
        ("prestacao_contas", "Analista de Prestação de Contas"),
        ("coordenacao_faturamento", "Coordenador(a) de Faturamento"),
        ("coordenacao_rh", "Coordenador(a) de Recursos Humanos"),
        ("supervisao_suprimentos", "Supervisor(a) de Suprimentos"),
        ("auxiliar_administrativo", "Auxiliar Administrativo"),
    ]),
    ("Tecnologia da informação", [
        ("supervisao_ti", "Supervisor(a) de Informática"),
        ("coordenacao_ti", "Coordenador(a) de Informática"),
        ("tecnico_informatica", "Técnico(a) de Informática"),
    ]),
    ("Enfermagem e qualidade", [
        ("enfermeiro", "Enfermeiro(a)"),
        ("enfermeira_nep_sciras", "Enfermeiro(a) do NEP/SCIRAS"),
        ("enfermeira_qualidade", "Enfermeiro(a) da Qualidade"),
        ("enfermeira_cme", "Enfermeiro(a) do CME"),
        ("coordenacao_qualidade", "Coordenador(a) da Qualidade"),
        ("tecnico_enfermagem", "Técnico(a) de Enfermagem"),
    ]),
    ("Atendimento", [
        ("supervisao_atendimento", "Supervisor(a) de Atendimento"),
        ("recepcionista", "Recepcionista"),
        ("callcenter", "Atendente de Call Center"),
    ]),
    ("Assistência médica", [
        ("medico", "Médico(a)"),
    ]),
    ("Assistência odontológica", [
        ("auxiliar_bucal", "Auxiliar em Saúde Bucal (ASB)"),
        ("tecnico_saude_bucal", "Técnico(a) em Saúde Bucal (TSB)"),
        ("tecnico_radiologia", "Técnico(a) em Radiologia"),
        *cargos_de_dentista(),
    ]),
)

CARGOS: tuple[Cargo, ...] = tuple(Cargo(valor, rotulo, grupo) for grupo, itens in _GRUPOS for valor, rotulo in itens)
POR_VALOR: dict[str, Cargo] = {c.valor: c for c in CARGOS}

if len(POR_VALOR) != len(CARGOS) or any(len(c.valor) > TAMANHO for c in CARGOS):
    raise RuntimeError("Cargos: código repetido ou com mais de 40 caracteres")


# ---------- Nomes dados pelo MASTER (tabela cargos_nomes) ----------

TAMANHO_NOME = 120  # cargo_nome.rotulo e o cargo impresso nos documentos (elaborador_cargo, validador_cargo)

# código → nome dado pelo MASTER. Recarregado do banco a cada requisição autenticada (deps.usuario_atual) e depois de
# cada renomeação: uma consulta pequena, e o nome certo mesmo com mais de um processo servindo a API.
_NOMES: dict[str, str] = {}


def carregar_nomes(db) -> None:
    from app.models import CargoNome  # app.models usa este módulo

    global _NOMES
    _NOMES = {valor: nome for valor, nome in db.query(CargoNome.valor, CargoNome.rotulo) if valor in POR_VALOR}


def esquecer_nomes() -> None:
    """Volta aos nomes padrão (testes)."""
    global _NOMES
    _NOMES = {}


def rotulo_padrao(valor: str) -> str:
    return POR_VALOR[valor].rotulo


def atuais() -> list[Cargo]:
    """A lista na ordem do campo de seleção, com o nome atual de cada cargo."""
    return [Cargo(c.valor, _NOMES.get(c.valor, c.rotulo), c.grupo) for c in CARGOS]


def limpar_nome(texto: str) -> str:
    """Para gravar um nome novo: sem espaços sobrando; recusa vazio e comprido demais."""
    nome = re.sub(r"\s+", " ", texto or "").strip()
    if len(nome) < 2:
        raise ValueError("Informe o nome do cargo")
    if len(nome) > TAMANHO_NOME:
        raise ValueError(f"O nome do cargo tem no máximo {TAMANHO_NOME} caracteres")
    return nome


def rotulo(valor: str | None) -> str | None:
    """O nome do cargo (None sem cargo): o dado pelo MASTER ou o padrão. Um código fora da lista aparece como está,
    para não sumir da tela."""
    if not valor:
        return None
    cargo = POR_VALOR.get(valor)
    if cargo is None:
        return valor
    return _NOMES.get(valor, cargo.rotulo)


def validar(valor: str | None) -> str | None:
    """Para gravar: vazio ou None apaga (None); um código da lista é gravado; qualquer outro é recusado."""
    if valor is None or not valor.strip():
        return None
    valor = valor.strip()
    if valor not in POR_VALOR:
        raise ValueError("Cargo inválido")
    return valor


# ---------- Registro no conselho de classe ----------

CONSELHOS: dict[str, str] = {
    "CRO": "Conselho Regional de Odontologia",
    "COREN": "Conselho Regional de Enfermagem",
    "CRM": "Conselho Regional de Medicina",
    "CRTR": "Conselho Regional de Técnicos em Radiologia",
    "CRF": "Conselho Regional de Farmácia",
    "CRBM": "Conselho Regional de Biomedicina",
    "CRN": "Conselho Regional de Nutricionistas",
    "CRP": "Conselho Regional de Psicologia",
    "CREFITO": "Conselho Regional de Fisioterapia e Terapia Ocupacional",
    "CRESS": "Conselho Regional de Serviço Social",
}
UFS: tuple[str, ...] = ("AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE",
                        "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO")

# Cargo → conselhos aceitos (o primeiro é o sugerido). Os dentistas (dentista_*) exigem o CRO.
_EXIGE: dict[str, tuple[str, ...]] = {
    "direcao_tecnica": ("CRO", "CRM", "COREN"),
    "direcao_clinica": ("CRO", "CRM", "COREN"),
    "enfermeiro": ("COREN",),
    "enfermeira_nep_sciras": ("COREN",),
    "enfermeira_qualidade": ("COREN",),
    "enfermeira_cme": ("COREN",),
    "coordenacao_qualidade": ("COREN",),
    "tecnico_enfermagem": ("COREN",),
    "medico": ("CRM",),
    "auxiliar_bucal": ("CRO",),
    "tecnico_saude_bucal": ("CRO",),
    "tecnico_radiologia": ("CRTR",),
}


def conselhos_exigidos(valor: str | None) -> tuple[str, ...]:
    """Os conselhos aceitos para o cargo; vazio se o cargo não exige registro."""
    if not valor:
        return ()
    if valor.startswith("dentista_"):
        return ("CRO",)
    return _EXIGE.get(valor, ())


def validar_registro(conselho: str | None, numero: str | None, uf: str | None) -> tuple[str | None, str | None,
                                                                                     str | None]:
    """Os três vazios apagam o registro (None, None, None); senão os três são obrigatórios e conferidos."""
    textos = [(v or "").strip() for v in (conselho, numero, uf)]
    if not any(textos):
        return None, None, None
    if not all(textos):
        raise ValueError("Informe o conselho, o número e a UF do registro")
    conselho, numero, uf = textos[0].upper(), re.sub(r"\s+", "", textos[1]).upper(), textos[2].upper()
    if conselho not in CONSELHOS:
        raise ValueError("Conselho inválido")
    if uf not in UFS:
        raise ValueError("UF do registro inválida")
    if not re.fullmatch(r"[0-9A-Z.\-/]{1,20}", numero) or not re.search(r"\d", numero):
        raise ValueError("Número do registro inválido")
    return conselho, numero, uf


def conferir_para_cargo(cargo: str | None, conselho: str | None) -> None:
    """Recusa um registro de conselho que não vale para o cargo (ex.: COREN para dentista)."""
    exigidos = conselhos_exigidos(cargo)
    if conselho and exigidos and conselho not in exigidos:
        raise ValueError(f"Para o cargo {rotulo(cargo)}, o registro é no {' ou '.join(exigidos)}")


def registro(conselho: str | None, numero: str | None, uf: str | None) -> str | None:
    """Como o registro é escrito: "COREN-MA 123456"."""
    return f"{conselho}-{uf} {numero}" if conselho and numero and uf else None


def pendente(cargo: str | None, conselho: str | None, numero: str | None, uf: str | None) -> bool:
    """O cargo exige registro e o cadastro não tem um registro válido para ele."""
    exigidos = conselhos_exigidos(cargo)
    return bool(exigidos) and not (conselho in exigidos and numero and uf)


# ---------- Cargo escrito à mão (texto livre de antes da migração 0022, folha de pagamento) → código ----------

_IGNORAR = {"A", "DA", "DE", "DO", "DAS", "DOS", "E", "EM"}  # "A" some do "Diretor (a)"
# palavra (sem acento, maiúscula) → forma de comparação: "Tec." e "Técnica" = "Técnico", "Gerente" = "Gerência"…
_SINONIMOS = {
    "TEC": "TECNICO", "TECN": "TECNICO", "TECNICA": "TECNICO",
    "INFO": "INFORMATICA", "INF": "INFORMATICA", "TI": "INFORMATICA",
    "GERENTE": "GERENCIA", "GER": "GERENCIA",
    "DIRETOR": "DIRECAO", "DIRETORA": "DIRECAO", "DIR": "DIRECAO",
    "COORDENADOR": "COORDENACAO", "COORDENADORA": "COORDENACAO", "COORD": "COORDENACAO",
    "SUPERVISOR": "SUPERVISAO", "SUPERVISORA": "SUPERVISAO", "SUP": "SUPERVISAO",
    "ENFERMEIRO": "ENFERMEIRA", "ENF": "ENFERMEIRA",
    "AUX": "AUXILIAR", "ADM": "ADMINISTRATIVO", "ADMINISTRATIVA": "ADMINISTRATIVO",
    "RECEPCAO": "RECEPCIONISTA", "ATENDENTE": "RECEPCIONISTA",
    "RH": "RECURSOS HUMANOS",
    "CIRURGIAO": "DENTISTA",  # "Cirurgião-Dentista" = "Dentista"
    "MEDICA": "MEDICO", "CLINICA": "CLINICO",
}


def _palavras(texto: str) -> frozenset[str]:
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().upper()
    plano = re.sub(r"\bT\.\s?I\b\.?", "TI", plano)
    plano = re.sub(r"\(\s*[AO]\s*\)", "", plano)  # "Diretor(a)", "Técnico(a)", "Cirurgião(ã)"
    palavras: set[str] = set()
    for p in re.findall(r"[A-Z0-9]+", plano):
        if p not in _IGNORAR:
            palavras.update(_SINONIMOS.get(p, p).split())
    return frozenset(palavras)


def do_texto(texto: str | None) -> str | None:
    """O código do cargo escrito à mão (ex.: "TEC. INFORMATICA" → tecnico_informatica, "DIRETOR (A)" → diretor).
    None se nenhum cargo da lista tiver as mesmas palavras (ou o mesmo código, ou a mesma sigla)."""
    if not texto or not texto.strip():
        return None
    if texto.strip() in POR_VALOR:
        return texto.strip()
    palavras = _palavras(texto)
    junto = "".join(sorted(palavras))
    for cargo in CARGOS:
        candidatas = {_palavras(cargo.rotulo), _palavras(rotulo(cargo.valor)), _palavras(cargo.valor.replace("_", " "))}
        sigla = re.search(r"\(([^)]{2,})\)", cargo.rotulo)  # "Auxiliar em Saúde Bucal (ASB)"
        if sigla:
            candidatas |= {_palavras(sigla.group(1)), _palavras(cargo.rotulo[:sigla.start()])}
        if palavras in candidatas or junto in {"".join(sorted(c)) for c in candidatas}:
            return cargo.valor
    return None
