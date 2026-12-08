import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import {
  alterarSetor, criarSetor, definirHierarquia, excluirSetor, listarPessoasHierarquia, listarSetores,
} from "../api/endpoints";
import { useToast } from "../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal, Vazio } from "../components/ui";
import type { NivelHierarquia, PessoaHierarquia, Setor, TipoSetor } from "../types";

const ROTULO_NIVEL: Record<NivelHierarquia, string> = {
  AUXILIAR: "Auxiliar",
  SUPERVISOR: "Supervisor",
  COORDENADOR: "Coordenador",
  DIRETOR: "Diretor",
};
const ROTULO_TIPO: Record<TipoSetor, string> = { DIRETORIA: "Diretoria", COORDENACAO: "Coordenação", SETOR: "Setor" };
/** O que pode ficar dentro de cada tipo (igual a FILHOS_PERMITIDOS em services/hierarquia.py). */
const FILHOS: Record<TipoSetor | "RAIZ", TipoSetor[]> = {
  RAIZ: ["DIRETORIA"],
  DIRETORIA: ["DIRETORIA", "COORDENACAO", "SETOR"],
  COORDENACAO: ["COORDENACAO", "SETOR"],
  SETOR: ["SETOR"],
};
const NIVEIS: NivelHierarquia[] = ["AUXILIAR", "SUPERVISOR", "COORDENADOR", "DIRETOR"];

/** O que cada nível vê e faz (o resumo que o MASTER consulta ao montar a hierarquia). */
const REGRAS: { nivel: NivelHierarquia; texto: string }[] = [
  { nivel: "AUXILIAR", texto: "vê e altera só os próprios ofícios e documentos; memorando e ofício precisam do “De acordo” de quem está acima." },
  { nivel: "SUPERVISOR", texto: "responsável pelo setor: acompanha (sem alterar) os ofícios e documentos do seu setor e dos de baixo e dá o “De acordo” da equipe." },
  { nivel: "COORDENADOR", texto: "administrador do seu setor: tudo do supervisor e ainda altera, corrige e exclui direto os ofícios do setor e decide os pedidos de exclusão da equipe." },
  { nivel: "DIRETOR", texto: "só aprova: assina por último a Aprovação da Direção de qualquer documento (um ou mais diretores por documento) e acompanha, sem alterar, o que é feito abaixo dele. Não dá o “De acordo” nem decide exclusões." },
];

type Edicao = { setor: Setor | null; pai: Setor | null };

/** Setores em árvore (Diretoria → Coordenação → Setor) e o setor e o nível de cada pessoa. Só o MASTER. */
export function Setores() {
  const avisar = useToast();
  const queryClient = useQueryClient();
  const setores = useQuery({ queryKey: ["setores"], queryFn: listarSetores });
  const pessoas = useQuery({ queryKey: ["setores-pessoas"], queryFn: listarPessoasHierarquia });
  const [edicao, setEdicao] = useState<Edicao | null>(null);

  const recarregar = () => {
    for (const chave of ["setores", "setores-pessoas", "oficios", "documentos", "exclusoes", "exclusoes-pendentes"]) {
      queryClient.invalidateQueries({ queryKey: [chave] });
    }
  };

  const lista = useMemo(() => setores.data ?? [], [setores.data]);
  const profundidade = useMemo(() => {
    const porId = new Map(lista.map((s) => [s.id, s]));
    const nivel = new Map<number, number>();
    for (const s of lista) {
      let d = 0;
      for (let p = s.pai_id; p != null && d < 50; p = porId.get(p)?.pai_id ?? null) d++;
      nivel.set(s.id, d);
    }
    return nivel;
  }, [lista]);
  const temFilho = new Set(lista.map((s) => s.pai_id).filter((p): p is number => p != null));

  const ativar = useMutation({
    mutationFn: (s: Setor) => alterarSetor(s.id, { ativo: !s.ativo }),
    onSuccess: (s) => {
      recarregar();
      avisar(`${s.nome} ${s.ativo ? "reativado" : "desativado"}.`);
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const apagar = useMutation({
    mutationFn: (s: Setor) => excluirSetor(s.id),
    onSuccess: () => {
      recarregar();
      avisar("Setor excluído.");
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const definir = useMutation({
    mutationFn: ({ p, setor_id, nivel }: { p: PessoaHierarquia; setor_id: number | null; nivel: NivelHierarquia | null }) =>
      definirHierarquia(p.id, { setor_id, nivel }),
    onSuccess: (p) => {
      recarregar();
      avisar(`${p.nome}: ${p.setor_caminho ?? "sem setor"} · ${ROTULO_NIVEL[p.nivel_efetivo].toLowerCase()}.`);
    },
    onError: (e) => avisar(e.message, "erro"),
  });

  return (
    <>
      <header className="pagina-topo">
        <div>
          <h1>Setores e hierarquia</h1>
          <p className="texto-suave">
            Monte a árvore da unidade e ponha cada pessoa no seu setor. Supervisores, coordenadores e diretores
            acompanham o que é do seu setor e dos setores abaixo; quem não tem setor continua vendo só o que é seu.
          </p>
        </div>
        <div className="grupo acoes-topo">
          <button className="btn btn-primario" onClick={() => setEdicao({ setor: null, pai: null })}>
            <Plus size={16} /> Nova diretoria
          </button>
        </div>
      </header>

      <section className="painel-bloco">
        <h2>O que cada nível pode e deve fazer</h2>
        <ul className="regras-niveis">
          {REGRAS.map((r) => (
            <li key={r.nivel}>
              <strong>{ROTULO_NIVEL[r.nivel]}:</strong> {r.texto}
            </li>
          ))}
        </ul>
        <p className="texto-suave">
          Todo documento é aprovado por um ou mais diretores, quaisquer, que assinam por último. Memorando e ofício
          também precisam do “De acordo” do supervisor ou coordenador acima de quem escreveu (o chefe imediato). O
          nível vem do cargo; ajuste na tabela de pessoas quando alguém tiver um nível diferente do cargo.
        </p>
      </section>

      <section className="painel-bloco">
        <h2>Árvore de setores</h2>
        {setores.isPending ? (
          <Carregando />
        ) : setores.isError ? (
          <ErroBox erro={setores.error} />
        ) : lista.length === 0 ? (
          <Vazio>Nenhum setor ainda. Comece pela diretoria (botão “Nova diretoria”).</Vazio>
        ) : (
          <div className="tabela-mini-box">
            <table className="tabela tabela-setores">
              <thead>
                <tr>
                  <th>Setor</th>
                  <th>Tipo</th>
                  <th className="num">Pessoas</th>
                  <th>Situação</th>
                  <th aria-label="Ações" />
                </tr>
              </thead>
              <tbody>
                {lista.map((s) => {
                  const d = profundidade.get(s.id) ?? 0;
                  return (
                    <tr key={s.id} className={s.ativo ? "" : "linha-inativa"}>
                      <td title={s.caminho}>
                        <span style={{ paddingLeft: d * 22 }}>
                          {d > 0 && <span className="texto-suave">└ </span>}
                          <strong>{s.nome}</strong>
                        </span>
                      </td>
                      <td>{ROTULO_TIPO[s.tipo]}</td>
                      <td className="num">{s.pessoas}</td>
                      <td>
                        <label className="checkbox">
                          <input type="checkbox" checked={s.ativo} disabled={ativar.isPending}
                            onChange={() => ativar.mutate(s)} />
                          {s.ativo ? "Ativo" : "Desativado"}
                        </label>
                      </td>
                      <td>
                        <span className="grupo grupo-justo">
                          {s.ativo && (
                            <button className="btn-icone" aria-label={`Criar dentro de ${s.nome}`} title="Criar dentro deste"
                              onClick={() => setEdicao({ setor: null, pai: s })}>
                              <Plus size={15} />
                            </button>
                          )}
                          <button className="btn-icone" aria-label={`Editar ${s.nome}`}
                            onClick={() => setEdicao({ setor: s, pai: null })}>
                            <Pencil size={15} />
                          </button>
                          {!temFilho.has(s.id) && s.pessoas === 0 && (
                            <button className="btn-icone texto-perigo" aria-label={`Excluir ${s.nome}`}
                              onClick={() => confirm(`Excluir "${s.caminho}"?`) && apagar.mutate(s)}>
                              <Trash2 size={15} />
                            </button>
                          )}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="painel-bloco">
        <h2>Pessoas</h2>
        {pessoas.isPending ? (
          <Carregando />
        ) : pessoas.isError ? (
          <ErroBox erro={pessoas.error} />
        ) : (
          <div className="tabela-mini-box">
            <table className="tabela tabela-pessoas-hierarquia">
              <thead>
                <tr>
                  <th>Pessoa</th>
                  <th>Cargo</th>
                  <th>Setor</th>
                  <th>Nível</th>
                </tr>
              </thead>
              <tbody>
                {(pessoas.data ?? []).map((p) => (
                  <tr key={p.id} className={p.ativo ? "" : "linha-inativa"}>
                    <td>
                      <strong>{p.nome}</strong>
                      <small className="celula-sub">{p.login}</small>
                    </td>
                    <td>{p.cargo_rotulo ?? "—"}</td>
                    <td>
                      <select aria-label={`Setor de ${p.nome}`} value={p.setor_id ?? ""} disabled={definir.isPending}
                        onChange={(e) =>
                          definir.mutate({ p, setor_id: e.target.value ? Number(e.target.value) : null, nivel: p.nivel })}>
                        <option value="">Sem setor</option>
                        {lista.filter((s) => s.ativo || s.id === p.setor_id).map((s) => (
                          <option key={s.id} value={s.id}>{s.caminho}</option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <select aria-label={`Nível de ${p.nome}`} value={p.nivel ?? ""} disabled={definir.isPending}
                        onChange={(e) =>
                          definir.mutate({ p, setor_id: p.setor_id, nivel: (e.target.value || null) as NivelHierarquia | null })}>
                        <option value="">Do cargo ({ROTULO_NIVEL[p.nivel_do_cargo].toLowerCase()})</option>
                        {NIVEIS.filter((n) => n !== p.nivel_do_cargo).map((n) => (
                          <option key={n} value={n}>{ROTULO_NIVEL[n]}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {edicao && <ModalSetor edicao={edicao} setores={lista} aoFechar={() => setEdicao(null)} aoSalvar={recarregar} />}
    </>
  );
}

function ModalSetor({
  edicao,
  setores,
  aoFechar,
  aoSalvar,
}: {
  edicao: Edicao;
  setores: Setor[];
  aoFechar: () => void;
  aoSalvar: () => void;
}) {
  const avisar = useToast();
  const { setor, pai } = edicao;
  const tipoDoPai = (id: number | null): TipoSetor | "RAIZ" => setores.find((s) => s.id === id)?.tipo ?? "RAIZ";
  const [nome, setNome] = useState(setor?.nome ?? "");
  const [paiId, setPaiId] = useState<number | null>(setor ? setor.pai_id : (pai?.id ?? null));
  const [tipo, setTipo] = useState<TipoSetor>(() => {
    if (setor) return setor.tipo;
    const ok = FILHOS[tipoDoPai(pai?.id ?? null)];
    return ok[ok.length - 1];
  });
  const permitidos = FILHOS[tipoDoPai(paiId)];

  // Não pode ir para dentro dele mesmo nem de um setor abaixo dele
  const abaixo = useMemo(() => {
    const fora = new Set<number>();
    if (!setor) return fora;
    fora.add(setor.id);
    let mudou = true;
    while (mudou) {
      mudou = false;
      for (const s of setores) {
        if (s.pai_id != null && fora.has(s.pai_id) && !fora.has(s.id)) {
          fora.add(s.id);
          mudou = true;
        }
      }
    }
    return fora;
  }, [setor, setores]);

  const salvar = useMutation({
    mutationFn: () =>
      setor
        ? alterarSetor(setor.id, { nome: nome.trim(), tipo, pai_id: paiId ?? 0 })
        : criarSetor({ nome: nome.trim(), tipo, pai_id: paiId }),
    onSuccess: (s) => {
      aoSalvar();
      avisar(setor ? `${s.nome} atualizado.` : `${s.nome} criado.`);
      aoFechar();
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const valido = nome.trim().length >= 2 && permitidos.includes(tipo);

  function enviar(e: FormEvent) {
    e.preventDefault();
    if (valido) salvar.mutate();
  }

  return (
    <Modal
      titulo={setor ? `Editar ${setor.nome}` : pai ? `Novo dentro de ${pai.nome}` : "Nova diretoria"}
      aoFechar={aoFechar}
      rodape={
        <>
          <button className="btn btn-secundario" onClick={aoFechar}>Cancelar</button>
          <Botao carregando={salvar.isPending} disabled={!valido} onClick={() => salvar.mutate()}>
            Salvar
          </Botao>
        </>
      }
    >
      <form onSubmit={enviar} className="formulario">
        <Campo rotulo="Nome *">
          {(id) => <input id={id} value={nome} maxLength={80} autoFocus onChange={(e) => setNome(e.target.value)} />}
        </Campo>
        <Campo rotulo="Fica dentro de">
          {(id) => (
            <select id={id} value={paiId ?? ""} onChange={(e) => {
              const novo = e.target.value ? Number(e.target.value) : null;
              setPaiId(novo);
              const ok = FILHOS[tipoDoPai(novo)];
              if (!ok.includes(tipo)) setTipo(ok[ok.length - 1]);
            }}>
              <option value="">Topo da árvore (diretoria)</option>
              {setores.filter((s) => !abaixo.has(s.id) && (s.ativo || s.id === paiId)).map((s) => (
                <option key={s.id} value={s.id}>{s.caminho}</option>
              ))}
            </select>
          )}
        </Campo>
        <Campo rotulo="Tipo">
          {(id) => (
            <select id={id} value={tipo} onChange={(e) => setTipo(e.target.value as TipoSetor)}>
              {permitidos.map((t) => (
                <option key={t} value={t}>{ROTULO_TIPO[t]}</option>
              ))}
            </select>
          )}
        </Campo>
      </form>
    </Modal>
  );
}
