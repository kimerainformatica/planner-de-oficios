"""Catálogo dos módulos da plataforma e regras de quem pode gerenciar o acesso a eles."""

from dataclasses import dataclass

from app.models import Modulo, Perfil, Usuario


@dataclass(frozen=True)
class InfoModulo:
    modulo: Modulo
    nome: str
    descricao: str
    rota: str  # onde o módulo abre no front-end


CATALOGO: dict[Modulo, InfoModulo] = {
    Modulo.OFICIOS: InfoModulo(
        Modulo.OFICIOS, "Ofícios", "Cadastro, prazos e entregas dos ofícios.", "/"
    ),
    Modulo.MANUTENCAO: InfoModulo(
        Modulo.MANUTENCAO, "Manutenções Integradas", "Gestão da manutenção de equipamentos clínicos.", "/manutencao"
    ),
    Modulo.DOCUMENTOS: InfoModulo(
        Modulo.DOCUMENTOS, "Documentos",
        "Ofícios e memorandos no modelo da unidade, com assinatura e verificação; integrado aos Ofícios.", "/documentos"
    ),
    # Visão Clínica (outra aplicação, login único): abrem pelo passe de entrada, não por uma rota daqui
    Modulo.VC_CLINICA: InfoModulo(
        Modulo.VC_CLINICA, "Visão Clínica", "Pacientes do SISREG por especialidade: atendimentos, faltas e retorno.", ""
    ),
    Modulo.VC_FATURAMENTO: InfoModulo(
        Modulo.VC_FATURAMENTO, "Faturamento Clínico", "Conferência do faturamento do mês e corretor do BPA.", ""
    ),
    Modulo.VC_AUDITORIAS: InfoModulo(
        Modulo.VC_AUDITORIAS, "Auditorias", "Auditorias dos setores e relatórios oficiais.", ""
    ),
}


def nome_modulo(modulo: Modulo) -> str:
    return CATALOGO[modulo].nome


def modulos_que_administra(usuario: Usuario) -> set[Modulo]:
    """Módulos cujo acesso o usuário gerencia: o MASTER, todos; o ADMIN de um módulo daqui, esse módulo. Os da Visão
    Clínica só o MASTER libera (lá ficam dados de pacientes); "aprova relatórios" não dá gestão de usuários."""
    if usuario.eh_master:
        return set(Modulo)
    return {m for m in Modulo if not m.da_visao_clinica and usuario.eh_admin_no(m)}


def eh_gestor(usuario: Usuario) -> bool:
    """MASTER ou admin de pelo menos um módulo: pode abrir a gestão de usuários."""
    return bool(modulos_que_administra(usuario))


def eh_admin_em_algum(usuario: Usuario) -> bool:
    """Tem papel ADMIN em algum módulo (o MASTER não entra: ele é tratado à parte)."""
    return any(a.perfil == Perfil.ADMIN for a in usuario.modulos)
