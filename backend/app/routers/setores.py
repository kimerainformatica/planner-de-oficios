"""Setores da unidade (árvore Diretoria → Coordenação → Setor) e o setor e o nível de cada pessoa (2.8).

Só o MASTER monta a árvore e põe as pessoas nos setores; qualquer usuário consulta a árvore (para ver os nomes). As
regras do que cada nível vê e assina estão em services/hierarquia.py.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import DbDep, MasterDep, UsuarioDep
from app.models import NivelHierarquia, Setor, TipoSetor, Usuario
from app.schemas import Esquema
from app.services import hierarquia
from app.services.auditoria import Acao, registrar

router = APIRouter(prefix="/api/setores", tags=["Setores e hierarquia"])


class SetorOut(Esquema):
    id: int
    nome: str
    tipo: TipoSetor
    pai_id: int | None
    ordem: int
    ativo: bool
    caminho: str  # "Diretoria Administrativa › Coordenação de RH › Departamento Pessoal"
    pessoas: int = 0  # quantas pessoas ativas estão neste nó


class SetorCriar(Esquema):
    nome: Annotated[str, Field(min_length=2, max_length=80)]
    tipo: TipoSetor
    pai_id: int | None = None
    ordem: int = Field(default=0, ge=0, le=999)


class SetorAtualizar(Esquema):
    nome: Annotated[str | None, Field(min_length=2, max_length=80)] = None
    tipo: TipoSetor | None = None
    pai_id: int | None = Field(default=None, description="Para mover o nó (0: vira raiz)")
    ordem: int | None = Field(default=None, ge=0, le=999)
    ativo: bool | None = None


class PessoaHierarquia(Esquema):
    id: int
    nome: str
    login: str
    ativo: bool
    cargo_rotulo: str | None
    setor_id: int | None
    setor_caminho: str | None
    nivel: NivelHierarquia | None  # o gravado (None: vale o do cargo)
    nivel_do_cargo: NivelHierarquia
    nivel_efetivo: NivelHierarquia


class PessoaAtualizar(Esquema):
    setor_id: int | None = Field(default=None, description="null: sem setor")
    nivel: NivelHierarquia | None = Field(default=None, description="null: o nível do cargo")


def _saida(s: Setor, arvore: hierarquia.Arvore, contagem: dict[int, int]) -> SetorOut:
    return SetorOut(id=s.id, nome=s.nome, tipo=s.tipo, pai_id=s.pai_id, ordem=s.ordem, ativo=s.ativo,
                    caminho=arvore.nome_completo(s.id) or s.nome, pessoas=contagem.get(s.id, 0))


def _contagem(db) -> dict[int, int]:
    return dict(db.execute(select(Usuario.setor_id, func.count()).where(Usuario.setor_id.is_not(None),
                                                                         Usuario.ativo.is_(True))
                           .group_by(Usuario.setor_id)).all())


def _setor(db, setor_id: int) -> Setor:
    setor = db.get(Setor, setor_id)
    if setor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Setor não encontrado")
    return setor


def _conferir_posicao(db, tipo: TipoSetor, pai_id: int | None, proprio_id: int | None = None) -> None:
    """A raiz é uma diretoria; coordenação não fica embaixo de setor; o nó não vai para dentro dele mesmo."""
    pai = _setor(db, pai_id) if pai_id is not None else None
    permitidos = hierarquia.FILHOS_PERMITIDOS[pai.tipo if pai else None]
    if tipo not in permitidos:
        onde = f"dentro de {hierarquia.ROTULO_TIPO_SETOR[pai.tipo].lower()}" if pai else "no topo da árvore"
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{hierarquia.ROTULO_TIPO_SETOR[tipo]} não pode ficar {onde}")
    if proprio_id is not None and pai_id is not None:
        if pai_id in hierarquia.carregar_arvore(db).abaixo(proprio_id):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Um setor não pode ir para dentro dele mesmo")


def _conferir_nome(db, nome: str, pai_id: int | None, proprio_id: int | None = None) -> None:
    """A chave única (pai_id, nome) não pega as diretorias do topo (pai nulo): confere aqui."""
    if pai_id is not None:
        return
    repetido = db.scalar(select(Setor.id).where(Setor.pai_id.is_(None), func.lower(Setor.nome) == nome.lower(),
                                                Setor.id != (proprio_id or 0)))
    if repetido is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um setor com esse nome no mesmo lugar")


def _gravar(db) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um setor com esse nome no mesmo lugar") from None


@router.get("", response_model=list[SetorOut], summary="A árvore de setores (na ordem: pai antes dos filhos)")
def listar(db: DbDep, _: UsuarioDep):
    arvore = hierarquia.carregar_arvore(db)
    setores = {s.id: s for s in db.scalars(select(Setor))}
    contagem = _contagem(db)
    saida: list[SetorOut] = []

    def descer(pai_id):
        for i in arvore.filhos.get(pai_id, []):
            saida.append(_saida(setores[i], arvore, contagem))
            descer(i)

    descer(None)
    return saida


@router.post("", response_model=SetorOut, status_code=status.HTTP_201_CREATED, summary="Cria um setor (MASTER)")
def criar(dados: SetorCriar, db: DbDep, quem: MasterDep):
    _conferir_posicao(db, dados.tipo, dados.pai_id)
    _conferir_nome(db, dados.nome.strip(), dados.pai_id)
    setor = Setor(nome=dados.nome.strip(), tipo=dados.tipo, pai_id=dados.pai_id, ordem=dados.ordem)
    db.add(setor)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um setor com esse nome no mesmo lugar") from None
    arvore = hierarquia.carregar_arvore(db)
    registrar(db, quem, Acao.SETOR_CRIADO, f"Criou o setor {arvore.nome_completo(setor.id)}"[:500],
              ref=f"Setor · {setor.nome}")
    _gravar(db)
    return _saida(setor, arvore, {})


@router.patch("/{setor_id}", response_model=SetorOut, summary="Renomeia, move, reordena ou desativa um setor (MASTER)")
def atualizar(setor_id: int, dados: SetorAtualizar, db: DbDep, quem: MasterDep):
    setor = _setor(db, setor_id)
    antes = hierarquia.carregar_arvore(db).nome_completo(setor.id)
    campos = dados.model_fields_set
    novo_pai = (None if not dados.pai_id else dados.pai_id) if "pai_id" in campos else setor.pai_id
    novo_tipo = dados.tipo or setor.tipo
    if novo_pai != setor.pai_id or novo_tipo != setor.tipo:
        _conferir_posicao(db, novo_tipo, novo_pai, setor.id)
        for filho in db.scalars(select(Setor).where(Setor.pai_id == setor.id)):
            if filho.tipo not in hierarquia.FILHOS_PERMITIDOS[novo_tipo]:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                    f"{filho.nome} ({hierarquia.ROTULO_TIPO_SETOR[filho.tipo].lower()}) não pode ficar "
                                    f"dentro de {hierarquia.ROTULO_TIPO_SETOR[novo_tipo].lower()}")
    _conferir_nome(db, (dados.nome or setor.nome).strip(), novo_pai, setor.id)
    setor.pai_id, setor.tipo = novo_pai, novo_tipo
    if dados.nome is not None:
        setor.nome = dados.nome.strip()
    if dados.ordem is not None:
        setor.ordem = dados.ordem
    if dados.ativo is not None:
        setor.ativo = dados.ativo
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um setor com esse nome no mesmo lugar") from None
    depois = hierarquia.carregar_arvore(db).nome_completo(setor.id)
    registrar(db, quem, Acao.SETOR_ALTERADO, f"Alterou o setor {antes}"[:500], ref=f"Setor · {setor.nome}",
              detalhes={"de": antes, "para": depois, "ativo": setor.ativo})
    _gravar(db)
    return _saida(setor, hierarquia.carregar_arvore(db), _contagem(db))


@router.delete("/{setor_id}", status_code=status.HTTP_204_NO_CONTENT,
               summary="Exclui um setor vazio (MASTER); com pessoas ou subsetores, desative")
def excluir(setor_id: int, db: DbDep, quem: MasterDep):
    setor = _setor(db, setor_id)
    if db.scalar(select(func.count()).select_from(Setor).where(Setor.pai_id == setor.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "O setor tem subsetores: mova-os ou desative o setor")
    if db.scalar(select(func.count()).select_from(Usuario).where(Usuario.setor_id == setor.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Há pessoas neste setor: mude-as de setor ou desative o setor")
    nome = hierarquia.carregar_arvore(db).nome_completo(setor.id)
    registrar(db, quem, Acao.SETOR_EXCLUIDO, f"Excluiu o setor {nome}"[:500], ref=f"Setor · {setor.nome}")
    db.delete(setor)
    db.commit()


# ---------- as pessoas na hierarquia ----------


def _pessoa(u: Usuario, arvore: hierarquia.Arvore) -> PessoaHierarquia:
    return PessoaHierarquia(id=u.id, nome=u.nome, login=u.login, ativo=u.ativo, cargo_rotulo=u.cargo_rotulo,
                            setor_id=u.setor_id, setor_caminho=arvore.nome_completo(u.setor_id), nivel=u.nivel,
                            nivel_do_cargo=hierarquia.nivel_do_cargo(u.cargo), nivel_efetivo=hierarquia.nivel_de(u))


@router.get("/pessoas", response_model=list[PessoaHierarquia], summary="Setor e nível de cada pessoa (MASTER)")
def pessoas(db: DbDep, _: MasterDep):
    arvore = hierarquia.carregar_arvore(db)
    usuarios = db.scalars(select(Usuario).order_by(Usuario.ativo.desc(), Usuario.nome)).unique().all()
    return [_pessoa(u, arvore) for u in usuarios if not u.eh_master]


@router.put("/pessoas/{usuario_id}", response_model=PessoaHierarquia,
            summary="Põe a pessoa num setor e, se precisar, ajusta o nível dela (MASTER)")
def definir_pessoa(usuario_id: int, dados: PessoaAtualizar, db: DbDep, quem: MasterDep):
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or usuario.eh_master:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    if dados.setor_id is not None:
        setor = _setor(db, dados.setor_id)
        if not setor.ativo and setor.id != usuario.setor_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Este setor está desativado")
    arvore = hierarquia.carregar_arvore(db)
    antes = {"setor": arvore.nome_completo(usuario.setor_id), "nivel": hierarquia.nivel_de(usuario).value}
    # o nível igual ao do cargo não é gravado: se o cargo mudar, o nível acompanha
    nivel = None if dados.nivel == hierarquia.nivel_do_cargo(usuario.cargo) else dados.nivel
    usuario.setor_id, usuario.nivel = dados.setor_id, nivel
    depois = {"setor": arvore.nome_completo(usuario.setor_id), "nivel": hierarquia.nivel_de(usuario).value}
    if antes != depois:
        registrar(db, quem, Acao.HIERARQUIA_ALTERADA,
                  f"Pôs {usuario.nome} em {depois['setor'] or 'nenhum setor'} como "
                  f"{hierarquia.ROTULO_NIVEL[hierarquia.nivel_de(usuario)].lower()}"[:500],
                  ref=f"Usuário · {usuario.nome}", detalhes={"de": antes, "para": depois})
    db.commit()
    return _pessoa(usuario, arvore)
