"""Setores e hierarquia da unidade (2.8, revista na 2.9): quem vê o quê nos Ofícios e nos Documentos e quem assina
o quê.

Regras definidas pela unidade (08/12/2026):
- Os setores formam uma árvore: Diretoria → Coordenação → Setor (tabela `setores`, cadastrada pelo MASTER).
- Cada pessoa tem um setor e um nível: AUXILIAR (equipe), SUPERVISOR, COORDENADOR ou DIRETOR. O nível sai do cargo
  (NIVEL_DO_CARGO) e o MASTER pode ajustar por pessoa (`usuarios.nivel`).
- O auxiliar vê só o que é dele (e os documentos em que foi chamado a assinar). Do supervisor para cima, a pessoa vê
  também o que é feito no setor dela e em todos os setores abaixo (a subárvore). O MASTER e o administrador do módulo
  continuam vendo tudo.
- Ver não é editar: o ofício e o rascunho continuam sendo alterados só por quem é dono (ou pelo administrador).
- 2.9: os responsáveis pelos setores são o coordenador e o supervisor. O **coordenador é o administrador do seu
  setor** nos Ofícios: altera, corrige e exclui direto os ofícios do seu setor e dos de baixo (os seus inclusive) e
  decide os pedidos de exclusão da equipe. O supervisor acompanha e dá o "De acordo".
- Memorando interno e ofício externo pedem o "De acordo" de quem está acima do autor no setor dele (supervisor ou
  coordenador; chefe imediato: o mais próximo na árvore e, no mesmo nó, o de nível mais baixo acima do autor). Quem
  não tem ninguém acima emite sem ele.
- 2.9: o **diretor é só o aprovador final**: todo documento é aprovado por um ou mais diretores, quaisquer, que
  assinam por último. Ele acompanha (sem alterar) o que é feito abaixo dele na árvore, mas não dá o "De acordo" nem
  decide exclusões.

Enquanto a pessoa não tem setor, ela vê só o que é seu e o De acordo continua opcional; a aprovação da Direção, não.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import ColumnElement, false, select
from sqlalchemy.orm import Session

from app.models import Modulo, NivelHierarquia, Setor, TipoSetor, Usuario

N = NivelHierarquia

# Nível de cada cargo (services/cargos.py). Os que não estão aqui são da equipe (AUXILIAR).
NIVEL_DO_CARGO: dict[str, NivelHierarquia] = {
    "diretor": N.DIRETOR,
    "direcao_tecnica": N.DIRETOR,
    "direcao_clinica": N.DIRETOR,
    "direcao_administrativa": N.DIRETOR,
    "direcao_a_externas": N.DIRETOR,
    "gerencia_operacional": N.COORDENADOR,
    "coordenacao_faturamento": N.COORDENADOR,
    "coordenacao_rh": N.COORDENADOR,
    "coordenacao_ti": N.COORDENADOR,
    "coordenacao_qualidade": N.COORDENADOR,
    "supervisao_suprimentos": N.SUPERVISOR,
    "supervisao_ti": N.SUPERVISOR,
    "supervisao_atendimento": N.SUPERVISOR,
}

ROTULO_NIVEL = {
    N.AUXILIAR: "Auxiliar (equipe)",
    N.SUPERVISOR: "Supervisor(a)",
    N.COORDENADOR: "Coordenador(a)",
    N.DIRETOR: "Diretor(a)",
}

ROTULO_TIPO_SETOR = {TipoSetor.DIRETORIA: "Diretoria", TipoSetor.COORDENACAO: "Coordenação", TipoSetor.SETOR: "Setor"}

# Que tipo de nó pode ficar embaixo de qual (a raiz é sempre uma diretoria)
FILHOS_PERMITIDOS = {
    None: {TipoSetor.DIRETORIA},
    TipoSetor.DIRETORIA: {TipoSetor.DIRETORIA, TipoSetor.COORDENACAO, TipoSetor.SETOR},
    TipoSetor.COORDENACAO: {TipoSetor.COORDENACAO, TipoSetor.SETOR},
    TipoSetor.SETOR: {TipoSetor.SETOR},
}


def nivel_do_cargo(cargo: str | None) -> NivelHierarquia:
    return NIVEL_DO_CARGO.get(cargo or "", N.AUXILIAR)


def nivel_de(usuario: Usuario) -> NivelHierarquia:
    """O nível gravado para a pessoa ou, sem ele, o do cargo."""
    return usuario.nivel or nivel_do_cargo(usuario.cargo)


def chefia(usuario: Usuario) -> bool:
    """Supervisor para cima: vê o setor e os de baixo."""
    return nivel_de(usuario).ordem >= N.SUPERVISOR.ordem


def responsavel(usuario: Usuario) -> bool:
    """Supervisor ou coordenador: os responsáveis pelos setores, que dão o "De acordo" (o diretor só aprova)."""
    return nivel_de(usuario) in (N.SUPERVISOR, N.COORDENADOR)


def administra_setor(usuario: Usuario) -> bool:
    """O coordenador: administrador do seu setor (e dos de baixo) nos Ofícios."""
    return nivel_de(usuario) == N.COORDENADOR


# ---------- a árvore ----------


@dataclass(frozen=True)
class No:
    id: int
    nome: str
    tipo: TipoSetor
    pai_id: int | None
    ativo: bool
    ordem: int


class Arvore:
    """A árvore de setores lida de uma vez (são poucas dezenas de linhas)."""

    def __init__(self, nos: Iterable[No]):
        self.nos: dict[int, No] = {n.id: n for n in nos}
        self.filhos: dict[int | None, list[int]] = {}
        for n in sorted(self.nos.values(), key=lambda n: (n.ordem, n.nome.lower())):
            self.filhos.setdefault(n.pai_id, []).append(n.id)

    def abaixo(self, setor_id: int | None) -> frozenset[int]:
        """O setor e todos os de baixo (inclusive os desativados: o que já foi feito neles continua visível)."""
        if setor_id is None or setor_id not in self.nos:
            return frozenset()
        vistos, fila = set(), [setor_id]
        while fila:
            atual = fila.pop()
            if atual not in vistos:
                vistos.add(atual)
                fila += self.filhos.get(atual, [])
        return frozenset(vistos)

    def caminho(self, setor_id: int | None) -> list[int]:
        """Do setor até a raiz (o próprio setor primeiro)."""
        saida: list[int] = []
        while setor_id is not None and setor_id in self.nos and setor_id not in saida:
            saida.append(setor_id)
            setor_id = self.nos[setor_id].pai_id
        return saida

    def nome_completo(self, setor_id: int | None) -> str | None:
        """"Diretoria Administrativa › Coordenação de RH › Departamento Pessoal"."""
        if setor_id is None or setor_id not in self.nos:
            return None
        return " › ".join(self.nos[i].nome for i in reversed(self.caminho(setor_id)))


def carregar_arvore(db: Session) -> Arvore:
    return Arvore(No(s.id, s.nome, s.tipo, s.pai_id, s.ativo, s.ordem) for s in db.scalars(select(Setor)))


# ---------- o que a pessoa vê ----------

_ATRIBUTO = "_setores_visiveis"  # guardado no objeto do usuário da requisição (deps.usuario_atual)


def preparar(db: Session, usuario: Usuario, arvore: Arvore | None = None) -> frozenset[int]:
    """Calcula (uma vez por requisição) os setores cujo trabalho a pessoa vê além do seu."""
    visiveis = frozenset()
    if usuario.setor_id is not None and chefia(usuario):
        visiveis = (arvore or carregar_arvore(db)).abaixo(usuario.setor_id)
    setattr(usuario, _ATRIBUTO, visiveis)
    return visiveis


def setores_visiveis(usuario: Usuario) -> frozenset[int]:
    """Os setores calculados em `preparar` (nenhum, se não foi chamado: só o que é da pessoa)."""
    return getattr(usuario, _ATRIBUTO, frozenset())


def ve_equipe(usuario: Usuario) -> bool:
    return bool(setores_visiveis(usuario))


def da_equipe(coluna_usuario: ColumnElement, usuario: Usuario) -> ColumnElement[bool]:
    """Condição SQL: a pessoa da coluna (dono do ofício, autor do documento) está num setor que o usuário vê."""
    visiveis = setores_visiveis(usuario)
    if not visiveis:
        return false()
    return coluna_usuario.in_(select(Usuario.id).where(Usuario.setor_id.in_(visiveis)))


def ve_pessoa(usuario: Usuario, outro: Usuario | None) -> bool:
    """O mesmo que `da_equipe`, para um objeto já carregado."""
    return outro is not None and outro.setor_id is not None and outro.setor_id in setores_visiveis(usuario)


def administra_pessoa(usuario: Usuario, outro: Usuario | None) -> bool:
    """O coordenador administra o trabalho de quem está no setor dele e nos de baixo, o dele inclusive (precisa ter
    setor)."""
    return administra_setor(usuario) and ve_pessoa(usuario, outro)


def da_administracao(coluna_usuario: ColumnElement, usuario: Usuario) -> ColumnElement[bool]:
    """Condição SQL de `administra_pessoa`."""
    return da_equipe(coluna_usuario, usuario) if administra_setor(usuario) else false()


# ---------- quem está acima ----------


def superiores(db: Session, autor: Usuario, arvore: Arvore | None = None,
               modulo: Modulo = Modulo.DOCUMENTOS) -> list[Usuario]:
    """Quem pode dar o De acordo no trabalho do autor: supervisores e coordenadores (o diretor só aprova) ativos, do
    módulo, num setor do caminho do autor até a raiz e com nível acima do dele. Em ordem: o chefe imediato primeiro
    (o mais próximo na árvore; no mesmo nó, o de nível mais baixo)."""
    if autor.setor_id is None:
        return []
    caminho = (arvore or carregar_arvore(db)).caminho(autor.setor_id)
    if not caminho:
        return []
    meu = nivel_de(autor).ordem
    pessoas = db.scalars(select(Usuario).where(Usuario.ativo.is_(True), Usuario.setor_id.in_(caminho),
                                               Usuario.id != autor.id)).unique().all()
    acima = [p for p in pessoas
             if nivel_de(p).ordem > meu and responsavel(p) and p.tem_acesso(modulo) and not p.primeiro_acesso_pendente]
    return sorted(acima, key=lambda p: (caminho.index(p.setor_id), nivel_de(p).ordem, p.nome.lower()))


def diretores_para(db: Session, autor: Usuario) -> list[Usuario]:
    """Os diretores que podem aprovar o documento do autor: qualquer diretor ativo do módulo Documentos, menos o próprio
    autor (quem aprova é outra pessoa). Entra também quem ainda não fez o primeiro acesso: o documento sai e espera a
    assinatura dele (sem isso, a aprovação deixaria de ser exigida enquanto nenhum diretor tivesse entrado)."""
    todos = db.scalars(select(Usuario).where(Usuario.ativo.is_(True), Usuario.id != autor.id)
                       .order_by(Usuario.nome)).unique().all()
    return [p for p in todos
            if nivel_de(p) == N.DIRETOR and p.tem_acesso(Modulo.DOCUMENTOS)]


def eh_diretor(usuario: Usuario | None) -> bool:
    return usuario is not None and nivel_de(usuario) == N.DIRETOR


def decide_exclusao_de(usuario: Usuario, solicitante: Usuario | None) -> bool:
    """O coordenador acima de quem pediu a exclusão (o administrador decide todas, à parte; o diretor, não).
    Ninguém decide o próprio pedido: o coordenador exclui o seu ofício direto, e um pedido dele vai para a coordenação
    acima (ou o administrador)."""
    if solicitante is None or solicitante.id == usuario.id:
        return False
    return administra_pessoa(usuario, solicitante)
