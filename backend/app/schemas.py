from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import (
    Destinatario, Modulo, NivelAlerta, NivelHierarquia, Perfil, StatusOficio, StatusSolicitacao, TipoAnexo,
)
from app.services import cargos, hierarquia
from app.services.assinatura_govbr import cpf_valido, mascarar_cpf


class Esquema(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


# ---------- Usuários / autenticação ----------


class AcessoModulo(Esquema):
    """Papel do usuário em um módulo: ADMIN ou CLIENTE e, nas Manutenções Integradas, também TECNICO (com a empresa).
    Na saída o MASTER aparece como MASTER em todos os módulos."""

    modulo: Modulo
    perfil: Perfil
    empresa_id: int | None = None  # obrigatório para TECNICO
    empresa_nome: str | None = None  # só na saída


class UsuarioOut(Esquema):
    id: int
    nome: str
    login: str
    perfil: Perfil  # global: MASTER ou CLIENTE (o papel em cada módulo está em `modulos`)
    ativo: bool
    cargo: str | None = None  # código do cargo da unidade (GET /api/usuarios/cargos)
    cargo_rotulo: str | None = None  # o nome do cargo: lista, menu e bloco de assinatura dos documentos
    matricula: str | None = None
    cpf_mascarado: str | None = None  # o CPF nunca sai inteiro da API
    # Registro no conselho de classe (CRO, COREN, CRM…) e o texto pronto ("COREN-MA 123456")
    conselho: str | None = None
    conselho_numero: str | None = None
    conselho_uf: str | None = None
    conselho_registro: str | None = None
    conselhos_exigidos: list[str] = []  # os conselhos aceitos para o cargo (vazio: o cargo não exige registro)
    conselho_pendente: bool = False  # o cargo exige registro e o cadastro não tem: pedido no próximo acesso
    cpf_pendente: bool = False  # o cadastro não tem o CPF: pedido no próximo acesso (2.10)
    trocar_senha: bool = False  # senha provisória: troca obrigatória no próximo acesso
    # Hierarquia (2.8): setor, nível (o gravado ou o do cargo) e se a pessoa vê o trabalho da equipe (só no /me)
    setor_id: int | None = None
    setor_nome: str | None = None
    nivel: NivelHierarquia | None = None
    ve_equipe: bool = False
    modulos: list[AcessoModulo] = []

    @model_validator(mode="before")
    @classmethod
    def _modulos_efetivos(cls, v):
        # Lê do modelo: o MASTER enxerga todos os módulos
        if hasattr(v, "modulos_efetivos"):
            return {
                "id": v.id, "nome": v.nome, "login": v.login, "perfil": v.perfil, "ativo": v.ativo,
                "cargo": v.cargo, "cargo_rotulo": v.cargo_rotulo, "matricula": v.matricula, "cpf_mascarado": mascarar_cpf(v.cpf),
                "conselho": v.conselho, "conselho_numero": v.conselho_numero, "conselho_uf": v.conselho_uf,
                "conselho_registro": v.conselho_registro, "conselhos_exigidos": list(cargos.conselhos_exigidos(v.cargo)),
                "conselho_pendente": v.conselho_pendente, "cpf_pendente": v.cpf_pendente,
                "trocar_senha": bool(v.trocar_senha),
                "setor_id": v.setor_id, "setor_nome": v.setor.nome if v.setor else None,
                "nivel": hierarquia.nivel_de(v), "ve_equipe": hierarquia.ve_equipe(v),
                "modulos": [
                    {"modulo": a.modulo, "perfil": a.perfil, "empresa_id": a.empresa_id,
                     "empresa_nome": a.empresa.nome if a.empresa else None}
                    for a in v.modulos_efetivos
                ],
            }
        return v


def _validar_cpf(cpf: str | None) -> str | None:
    if not cpf:
        return cpf  # None não muda; texto vazio apaga
    digitos = "".join(c for c in cpf if c not in ".-/ ")
    if not cpf_valido(digitos):
        raise ValueError("CPF inválido")
    return digitos


def _validar_cargo(valor: str | None) -> str | None:
    return cargos.validar(valor)  # vazio ou null apaga; fora da lista: "Cargo inválido"


class CargoOut(Esquema):
    valor: str  # o código gravado no usuário (não muda nunca)
    rotulo: str  # o nome mostrado (o dado pelo MASTER ou o padrão)
    rotulo_padrao: str  # o nome que vem no sistema (para voltar a ele)
    grupo: str  # só organiza o campo de seleção
    conselhos: list[str] = []  # registro obrigatório nesses conselhos (o primeiro é o sugerido); vazio: não exige


class CargoRenomear(Esquema):
    """Nome novo de um cargo (só o MASTER). Vazio volta ao nome padrão."""

    rotulo: str = Field(default="", max_length=200)


class RegistroConselho(Esquema):
    """O registro no conselho de classe: os três juntos; os três vazios apagam (só no cadastro)."""

    conselho: str | None = Field(default=None, max_length=10, description="CRO, COREN, CRM, CRTR…")
    numero: str | None = Field(default=None, max_length=20)
    uf: str | None = Field(default=None, max_length=2)

    @model_validator(mode="after")
    def _conferir(self):
        self.conselho, self.numero, self.uf = cargos.validar_registro(self.conselho, self.numero, self.uf)
        return self


class TrocaSenha(Esquema):
    senha_atual: str = Field(min_length=1, max_length=128)
    senha_nova: str = Field(min_length=8, max_length=128)


class PrimeiroAcesso(Esquema):
    """Pedido no primeiro acesso: a senha nova (se a atual é provisória), o registro no conselho (se o cargo exige) e o
    CPF (se o cadastro não tem)."""

    senha_atual: str | None = Field(default=None, max_length=128, description="Obrigatória para trocar a senha")
    senha_nova: str | None = Field(default=None, min_length=8, max_length=128)
    registro: RegistroConselho | None = None
    cpf: str | None = Field(default=None, max_length=20, description="Só quando o cadastro ainda não tem")

    validar_cpf = field_validator("cpf")(_validar_cpf)


def _validar_acessos(modulos: list[AcessoModulo] | None) -> list[AcessoModulo] | None:
    if modulos is None:
        return None
    if any(a.perfil == Perfil.MASTER for a in modulos):
        raise ValueError("O perfil de um módulo é ADMIN, CLIENTE ou TECNICO (MASTER é global)")
    if len({a.modulo for a in modulos}) != len(modulos):
        raise ValueError("Módulo repetido")
    for a in modulos:
        if a.perfil == Perfil.TECNICO:
            if a.modulo != Modulo.MANUTENCAO:
                raise ValueError("O perfil técnico só existe no módulo Manutenções Integradas")
            if a.empresa_id is None:
                raise ValueError("Informe a empresa do técnico")
        elif a.empresa_id is not None:
            raise ValueError("Só o técnico é vinculado a uma empresa")
        if a.modulo.da_visao_clinica and a.perfil == Perfil.ADMIN and a.modulo != Modulo.VC_AUDITORIAS:
            raise ValueError("Na Visão Clínica, além de usar, só existe \"aprova relatórios\", no módulo Auditorias")
    return modulos


class UsuarioCriar(Esquema):
    nome: str = Field(min_length=1, max_length=120)
    login: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    senha: str = Field(min_length=8, max_length=128)
    master: bool = False  # acesso total a todos os módulos (só o MASTER concede)
    cargo: str | None = Field(default=None, description="Código do cargo (GET /api/usuarios/cargos); vazio: sem cargo")
    matricula: str | None = Field(default=None, max_length=30)
    cpf: str | None = Field(default=None, max_length=20, description="Confere quem assinou pelo GOV.BR")
    # Registro no conselho: opcional aqui; se o cargo exige e ficar vazio, a pessoa informa no primeiro acesso
    registro: RegistroConselho | None = None
    # módulos habilitados e o papel em cada um (os da Visão Clínica, VC_*, só o MASTER informa)
    modulos: list[AcessoModulo] = []

    validar_cargo = field_validator("cargo")(_validar_cargo)
    validar_cpf = field_validator("cpf")(_validar_cpf)
    validar_modulos = field_validator("modulos")(_validar_acessos)

    @model_validator(mode="after")
    def _registro_do_cargo(self):
        cargos.conferir_para_cargo(self.cargo, self.registro.conselho if self.registro else None)
        return self


class UsuarioAtualizar(Esquema):
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    login: str | None = Field(default=None, min_length=3, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    senha: str | None = Field(default=None, min_length=8, max_length=128)
    master: bool | None = None
    cargo: str | None = Field(default=None, description="Código do cargo; vazio ou null apaga; ausente mantém")
    matricula: str | None = Field(default=None, max_length=30, description="Texto vazio apaga")
    cpf: str | None = Field(default=None, max_length=20, description="Texto vazio apaga")
    registro: RegistroConselho | None = Field(default=None, description="Ausente mantém; os três vazios apagam")
    # Pede a troca da senha no próximo acesso (redefinir a senha de outra pessoa já pede sozinho)
    exigir_troca_senha: bool | None = None
    # Se vier, define o acesso nos módulos informados e remove o dos módulos que o editor administra e
    # que não vieram na lista. Os módulos que o editor não administra nunca são tocados.
    modulos: list[AcessoModulo] | None = None
    ativo: bool | None = None

    validar_cargo = field_validator("cargo")(_validar_cargo)
    validar_cpf = field_validator("cpf")(_validar_cpf)
    validar_modulos = field_validator("modulos")(_validar_acessos)


class ModuloDisponivel(Esquema):
    modulo: Modulo
    nome: str
    descricao: str
    rota: str
    perfil: Perfil  # o papel de quem pergunta neste módulo


class Token(Esquema):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


# ---------- Ofícios ----------


class OficioCriar(Esquema):
    numero: str = Field(min_length=1, max_length=30)
    data_oficio: date
    tipo: str = Field(min_length=1, max_length=40, description="Código de um tipo ativo (GET /api/tipos)")
    protocolo: str | None = Field(default=None, max_length=50)
    destinatario_tipo: Destinatario | None = None
    destinatario_setor: str | None = Field(default=None, max_length=120)
    observacao: str | None = Field(default=None, max_length=5000)
    dono_id: int | None = Field(
        default=None, description="Só para admin: cadastra em nome de um cliente. Ignorado para clientes."
    )

    @field_validator("protocolo", "destinatario_setor", "observacao", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("data_oficio")
    @classmethod
    def nao_futura(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("A data do ofício não pode estar no futuro")
        return v

    @model_validator(mode="after")
    def destinatario_completo(self):
        validar_destinatario(self.destinatario_tipo, self.destinatario_setor)
        return self


def validar_destinatario(tipo: Destinatario | None, setor: str | None) -> None:
    if tipo and not setor:
        alvo = "o destino" if tipo == Destinatario.OUTROS else "o setor"
        raise ValueError(f"Informe {alvo} do destinatário {tipo.value}")
    if setor and not tipo:
        raise ValueError("Escolha o destinatário (SES, ACQUA ou Outros)")


class OficioAtualizar(Esquema):
    """Campos omitidos não mudam. protocolo, destinatário e observação aceitam null para apagar."""

    numero: str | None = Field(default=None, min_length=1, max_length=30)
    data_oficio: date | None = None
    tipo: str | None = Field(default=None, min_length=1, max_length=40)
    protocolo: str | None = Field(default=None, max_length=50)
    destinatario_tipo: Destinatario | None = None
    destinatario_setor: str | None = Field(default=None, max_length=120)
    observacao: str | None = Field(default=None, max_length=5000)

    @field_validator("protocolo", "destinatario_setor", "observacao", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("data_oficio")
    @classmethod
    def nao_futura(cls, v: date | None) -> date | None:
        if v is not None and v > date.today():
            raise ValueError("A data do ofício não pode estar no futuro")
        return v


class StatusAlterar(Esquema):
    """CONFIRMADO em ofício com etapa de entrega vira PENDENTE_RECEBIMENTO; RECEBIDO pede data_recebimento."""

    status: StatusOficio
    data_resposta: date | None = None
    data_recebimento: date | None = None
    observacao: str | None = Field(default=None, max_length=500)


class RespostaCorrigir(Esquema):
    """Admin: corrige a resposta do ciclo atual. Campos omitidos não mudam."""

    status: StatusOficio | None = Field(default=None, description="CONFIRMADO ou NAO_CONFIRMADO")
    data_resposta: date | None = None
    observacao: str | None = Field(default=None, max_length=500)

    @field_validator("observacao", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class RecebimentoCorrigir(Esquema):
    """Admin: corrige o recebimento registrado. Campos omitidos não mudam."""

    data_recebimento: date | None = None
    observacao: str | None = Field(default=None, max_length=500)

    @field_validator("observacao", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class EtapaDesfazer(Esquema):
    motivo: str = Field(min_length=5, max_length=500)


class AnexoOut(Esquema):
    id: int
    tipo: TipoAnexo
    historico_id: int | None = None
    nome_original: str
    mime_type: str
    tamanho_bytes: int
    enviado_em: datetime


class HistoricoOut(Esquema):
    id: int
    status_anterior: StatusOficio | None
    status_novo: StatusOficio
    data_resposta: date | None
    data_recebimento: date | None = None
    observacao: str | None
    alterado_em: datetime
    usuario_nome: str | None = None
    evidencia: AnexoOut | None = None
    anulado_em: datetime | None = None
    anulado_por_nome: str | None = None
    anulado_motivo: str | None = None


class DonoOut(Esquema):
    id: int
    nome: str


class ChamadoRef(Esquema):
    """Chamado das Manutenções Integradas ligado ao ofício (solicitação feita pelo chamado ou ofício vinculado depois)."""

    id: int
    codigo: str
    titulo: str


class OficioOut(Esquema):
    id: int
    dono: DonoOut
    chamado: ChamadoRef | None = None
    numero: str
    data_oficio: date
    tipo: str | None
    protocolo: str | None
    destinatario_tipo: Destinatario | None
    destinatario_setor: str | None
    status: StatusOficio
    inicio_prazo: date
    data_resposta: date | None
    data_recebimento: date | None = None
    observacao: str | None
    criado_em: datetime
    atualizado_em: datetime
    dias_decorridos: int = Field(description="Da etapa atual: aguardando resposta/entrega, ou até a resposta")
    dias_resposta: int | None = Field(default=None, description="Dias corridos do início do prazo até a resposta")
    dias_entrega: int | None = Field(default=None, description="Dias corridos da resposta até a entrega (recebidos)")
    nivel_alerta: NivelAlerta | None
    anexos: list[AnexoOut]
    pode_alterar: bool = True  # False: a pessoa acompanha o ofício pela equipe (é de alguém do setor dela)
    # 2.9: correções e exclusão direta (o administrador do módulo ou o coordenador do setor de quem cadastrou)
    pode_administrar: bool = False


class SolicitacaoOut(Esquema):
    id: int
    oficio_id: int | None
    referencia: str
    motivo: str
    status: StatusSolicitacao
    resposta: str | None
    criado_em: datetime
    decidido_em: datetime | None
    solicitante_nome: str | None = None
    decidido_por_nome: str | None = None
    pode_decidir: bool = False  # quem pergunta pode aprovar ou recusar (admin, coordenador ou diretor acima)


class SolicitacaoCriar(Esquema):
    motivo: str = Field(min_length=5, max_length=1000)


class SolicitacaoDecidir(Esquema):
    resposta: str | None = Field(default=None, max_length=1000)


class OficioDetalhe(OficioOut):
    historico: list[HistoricoOut]
    exclusao_pendente: SolicitacaoOut | None = None
    documento_id: int | None = None  # ofício redigido e emitido no app (Documentos)


class AuditoriaOut(Esquema):
    id: int
    criado_em: datetime
    usuario_id: int | None
    usuario_nome: str | None = None
    acao: str
    descricao: str
    referencia: str | None
    oficio_id: int | None
    detalhes: dict | None


class PaginaAuditoria(Esquema):
    itens: list[AuditoriaOut]
    total: int
    pagina: int
    por_pagina: int


class PaginaOficios(Esquema):
    itens: list[OficioOut]
    total: int
    pagina: int
    por_pagina: int


class ResumoDashboard(Esquema):
    data_referencia: date
    total: int
    confirmados: int
    nao_confirmados: int
    pendentes: int
    pendentes_normal: int
    pendentes_atencao: int
    pendentes_critico: int
    pendentes_recebimento: int
    recebidos: int


# ---------- Feriados ----------


class FeriadoCriar(Esquema):
    data: date
    descricao: str = Field(min_length=1, max_length=120)


class FeriadoOut(FeriadoCriar):
    id: int


# ---------- Filtros e análise (lista, painel e exportações usam os mesmos filtros) ----------


class FiltrosConsulta(BaseModel):
    status: StatusOficio | None = None
    alerta: NivelAlerta | None = None
    busca: str | None = Field(default=None, max_length=80, description="Número, protocolo, setor/destino ou observação")
    dono_id: int | None = Field(default=None, description="Admin: só os ofícios de um cliente")
    tipo: str | None = Field(default=None, max_length=40)
    destinatario_tipo: Destinatario | None = None
    data_inicio: date | None = Field(default=None, description="Data do ofício a partir de")
    data_fim: date | None = Field(default=None, description="Data do ofício até")


class Indicadores(Esquema):
    total: int
    pendentes: int
    pendentes_normal: int
    pendentes_atencao: int
    pendentes_critico: int
    pendentes_recebimento: int
    recebimento_normal: int
    recebimento_atencao: int
    recebimento_critico: int
    confirmados: int = Field(description="Status CONFIRMADO (tipos que não exigem recebimento)")
    recebidos: int
    nao_confirmados: int
    taxa_confirmacao: float | None = Field(
        description="Respostas confirmadas (inclusive as que aguardam ou já tiveram recebimento) ÷ respondidos"
    )
    tempo_medio_resposta: float | None = Field(description="Média de dias corridos até a resposta")
    respondidos_no_prazo: float | None = Field(description="Fração respondida antes do nível de atenção")
    tempo_medio_entrega: float | None = Field(description="Média de dias corridos da resposta até o recebimento")
    entregues_no_prazo: float | None = Field(description="Fração entregue antes do nível de atenção (desde a resposta)")
    concluidos: int = Field(description="Encerrados com sucesso: recebidos + confirmados sem etapa de entrega")


class Grupo(Esquema):
    chave: str | None
    rotulo: str
    total: int
    pendentes: int
    pendentes_recebimento: int
    confirmados: int
    recebidos: int
    nao_confirmados: int
    atencao: int  # pendentes de resposta ou de recebimento
    criticos: int
    tempo_medio_resposta: float | None
    tempo_medio_entrega: float | None


class Mes(Esquema):
    mes: str  # "2026-10"
    cadastrados: int
    respondidos: int
    recebidos: int


class Prazos(Esquema):
    """Dias corridos em que o ofício pendente entra em atenção e fica crítico (configuração do servidor)."""

    dias_atencao: int
    dias_critico: int


class Analise(Esquema):
    data_referencia: date
    prazos: Prazos
    indicadores: Indicadores
    por_tipo: list[Grupo]
    por_destinatario: list[Grupo]
    por_setor: list[Grupo]
    por_cliente: list[Grupo]
    por_mes: list[Mes]


class ConsultaLista(FiltrosConsulta):
    ordem: Literal["recentes", "antigos"] = "recentes"
    pagina: int = Field(default=1, ge=1)
    por_pagina: int = Field(default=20, ge=1, le=100)


class ConsultaExportacao(FiltrosConsulta):
    formato: Literal["xlsx", "pdf"]


# ---------- Tipos de ofício (cadastro dos administradores) ----------


class TipoOficioOut(Esquema):
    codigo: str
    nome: str
    nome_curto: str | None
    exige_entrega: bool
    ativo: bool
    ordem: int
    em_uso: int = Field(default=0, description="Quantos ofícios usam o tipo")


class TipoOficioCriar(Esquema):
    nome: str = Field(min_length=2, max_length=80)
    nome_curto: str | None = Field(default=None, max_length=40)
    exige_entrega: bool = True

    @field_validator("nome_curto", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class TipoOficioAtualizar(Esquema):
    """Campos omitidos não mudam; nome_curto aceita null para apagar."""

    nome: str | None = Field(default=None, min_length=2, max_length=80)
    nome_curto: str | None = Field(default=None, max_length=40)
    exige_entrega: bool | None = None
    ativo: bool | None = None
    ordem: int | None = Field(default=None, ge=0, le=999)

    @field_validator("nome_curto", mode="before")
    @classmethod
    def vazio_vira_nulo(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


# ---------- Lixeira de anexos e verificação dos arquivos ----------


class AnexoLixeiraOut(Esquema):
    id: int
    oficio_id: int
    oficio_numero: str = ""
    tipo: TipoAnexo
    historico_id: int | None
    nome_original: str
    mime_type: str
    tamanho_bytes: int
    enviado_em: datetime
    motivo: Literal["SUBSTITUIDO", "REMOVIDO"]
    descartado_em: datetime
    descartado_por_nome: str | None = None


class ProblemaArquivo(Esquema):
    origem: Literal["anexo", "lixeira"]
    id: int
    oficio_id: int
    oficio_numero: str
    nome_original: str
    problema: Literal["AUSENTE", "ALTERADO"]


class VerificacaoArquivos(Esquema):
    verificado_em: datetime
    arquivos: int = Field(description="Arquivos conferidos (anexos + lixeira)")
    problemas: list[ProblemaArquivo]
    sem_registro: int = Field(description="Arquivos na pasta que nenhum anexo usa (sobras; não são apagados)")
