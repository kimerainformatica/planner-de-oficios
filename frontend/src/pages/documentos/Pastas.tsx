import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, Pencil, Power, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { atualizarPasta, criarPasta, excluirPasta, listarPastas } from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal } from "../../components/ui";
import type { PastaDocumento } from "../../types";

/** Pastas para organizar os documentos (só o administrador do módulo Documentos cria e muda). */
export function Pastas() {
  const qc = useQueryClient();
  const avisar = useToast();
  const consulta = useQuery({ queryKey: ["pastas-documento"], queryFn: listarPastas });
  const [nome, setNome] = useState("");
  const [descricao, setDescricao] = useState("");
  const [pai, setPai] = useState("");
  const [editando, setEditando] = useState<PastaDocumento | null>(null);
  const depois = () => {
    qc.invalidateQueries({ queryKey: ["pastas-documento"] });
    qc.invalidateQueries({ queryKey: ["documentos"] });
    qc.invalidateQueries({ queryKey: ["documento"] });
    qc.invalidateQueries({ queryKey: ["acervo"] });
  };
  const criar = useMutation({
    mutationFn: () => criarPasta({ nome: nome.trim(), descricao: descricao.trim() || null, pai_id: pai ? Number(pai) : null }),
    onSuccess: (p) => { depois(); setNome(""); setDescricao(""); avisar(`Pasta ${p.caminho} criada.`); },
  });
  const alternar = useMutation({
    mutationFn: (p: PastaDocumento) => atualizarPasta(p.id, { ativo: !p.ativo }),
    onSuccess: (p) => { depois(); avisar(`Pasta ${p.nome} ${p.ativo ? "reativada" : "desativada"}.`); },
    onError: (e) => avisar(e.message, "erro"),
  });
  const apagar = useMutation({
    mutationFn: (p: PastaDocumento) => excluirPasta(p.id),
    onSuccess: () => { depois(); avisar("Pasta apagada."); },
    onError: (e) => avisar(e.message, "erro"),
  });

  function confirmarApagar(p: PastaDocumento) {
    if (p.subpastas) {
      avisar("A pasta tem subpastas: apague ou mude de lugar as de dentro antes.", "erro");
      return;
    }
    const soltos = [p.documentos && `${p.documentos} documento(s)`, p.arquivos && `${p.arquivos} arquivo(s)`].filter(Boolean);
    const aviso = soltos.length ? ` ${soltos.join(" e ")} dela ficam sem pasta (nada é apagado).` : "";
    if (confirm(`Apagar a pasta ${p.caminho}?${aviso}`)) apagar.mutate(p);
  }

  return (
    <>
      <header className="pagina-topo">
        <div>
          <h1>Pastas</h1>
          <p className="texto-suave">
            Para organizar os documentos e os arquivos do acervo por setor, assunto ou projeto, com subpastas. Cada
            documento fica em uma pasta ou em nenhuma; a pasta não muda quem pode ver o quê. Desativar tira a pasta da
            escolha sem mexer no que está dentro dela.
          </p>
        </div>
      </header>

      <div className="duas-colunas colunas-pastas">
        <section className="painel-bloco">
          <h2>Nova pasta</h2>
          <form className="formulario" onSubmit={(e: FormEvent) => { e.preventDefault(); criar.mutate(); }}>
            <Campo rotulo="Nome *">
              {(i) => <input id={i} className="input" required minLength={2} maxLength={80} value={nome}
                placeholder="Ex.: Recursos Humanos" onChange={(e) => setNome(e.target.value)} />}
            </Campo>
            <Campo rotulo="Dentro de">
              {(i) => (
                <select id={i} className="input" value={pai} onChange={(e) => setPai(e.target.value)}>
                  <option value="">Primeiro nível</option>
                  {consulta.data?.filter((p) => p.ativo).map((p) => <option key={p.id} value={p.id}>{p.caminho}</option>)}
                </select>
              )}
            </Campo>
            <Campo rotulo="Descrição">
              {(i) => <input id={i} className="input" maxLength={200} value={descricao} onChange={(e) => setDescricao(e.target.value)} />}
            </Campo>
            {criar.isError && <div className="alerta-erro" role="alert">{criar.error.message}</div>}
            <div className="acoes-form">
              <Botao type="submit" carregando={criar.isPending} disabled={nome.trim().length < 1}>
                <FolderPlus size={16} /> Criar pasta
              </Botao>
            </div>
          </form>
        </section>

        <section className="painel-bloco">
          <h2>Pastas cadastradas</h2>
          {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroBox erro={consulta.error} /> : consulta.data.length === 0 ? (
            <p className="texto-suave">Nenhuma pasta ainda.</p>
          ) : (
            <div className="tabela-mini-box">
              <table className="tabela tabela-pastas">
                <thead>
                  <tr>
                    <th>Pasta</th>
                    <th className="num">Documentos</th>
                    <th className="num">Arquivos</th>
                    <th>Situação</th>
                    <th aria-label="Ações" />
                  </tr>
                </thead>
                <tbody>
                  {consulta.data.map((p) => (
                    <tr key={p.id} className={p.ativo ? "" : "linha-inativa"}>
                      <td style={{ paddingLeft: `${0.75 + (p.caminho.split(" / ").length - 1) * 1.1}rem` }}>
                        <strong>{p.nome}</strong>
                        {p.subpastas > 0 && <small className="texto-suave"> · {p.subpastas} subpasta{p.subpastas === 1 ? "" : "s"}</small>}
                        {p.descricao && <small className="celula-sub">{p.descricao}</small>}
                      </td>
                      <td className="num">
                        {p.documentos ? <Link className="link" to={`/documentos?pasta=${p.id}`}>{p.documentos}</Link> : 0}
                      </td>
                      <td className="num">
                        {p.arquivos ? <Link className="link" to={`/documentos/acervo?pasta=${p.id}&subpastas=nao`}>{p.arquivos}</Link> : 0}
                      </td>
                      <td>{p.ativo ? "Ativa" : "Desativada"}</td>
                      <td>
                        <span className="grupo grupo-justo">
                          <button className="btn-icone" aria-label={`Renomear ${p.nome}`} title="Renomear" onClick={() => setEditando(p)}>
                            <Pencil size={15} />
                          </button>
                          <button className="btn-icone" aria-label={`${p.ativo ? "Desativar" : "Reativar"} ${p.nome}`}
                            title={p.ativo ? "Desativar" : "Reativar"} disabled={alternar.isPending} onClick={() => alternar.mutate(p)}>
                            <Power size={15} />
                          </button>
                          <button className="btn-icone btn-perigo" aria-label={`Apagar ${p.nome}`} title="Apagar"
                            disabled={apagar.isPending} onClick={() => confirmarApagar(p)}>
                            <Trash2 size={15} />
                          </button>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {editando && (
        <ModalPasta pasta={editando} todas={consulta.data ?? []} aoFechar={() => setEditando(null)}
          aoSalvar={(p) => { depois(); setEditando(null); avisar(`Pasta ${p.caminho} salva.`); }} />
      )}
    </>
  );
}

function ModalPasta({ pasta, todas, aoFechar, aoSalvar }: {
  pasta: PastaDocumento; todas: PastaDocumento[]; aoFechar: () => void; aoSalvar: (p: PastaDocumento) => void;
}) {
  const [nome, setNome] = useState(pasta.nome);
  const [descricao, setDescricao] = useState(pasta.descricao ?? "");
  const [pai, setPai] = useState(pasta.pai_id ? String(pasta.pai_id) : "");
  // não pode ir para dentro de si mesma nem de uma subpasta dela
  const dentro = (p: PastaDocumento) => p.id === pasta.id || p.caminho.startsWith(`${pasta.caminho} / `);
  const salvar = useMutation({
    mutationFn: () => atualizarPasta(pasta.id, { nome: nome.trim(), descricao: descricao.trim() || null,
      pai_id: pai ? Number(pai) : null }),
    onSuccess: aoSalvar,
  });
  return (
    <Modal titulo={`Pasta ${pasta.nome}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
        <Campo rotulo="Nome *">
          {(i) => <input id={i} className="input" required minLength={1} maxLength={80} autoFocus value={nome}
            onChange={(e) => setNome(e.target.value)} />}
        </Campo>
        <Campo rotulo="Dentro de">
          {(i) => (
            <select id={i} className="input" value={pai} onChange={(e) => setPai(e.target.value)}>
              <option value="">Primeiro nível</option>
              {todas.filter((p) => !dentro(p) && (p.ativo || String(p.id) === pai))
                .map((p) => <option key={p.id} value={p.id}>{p.caminho}</option>)}
            </select>
          )}
        </Campo>
        <Campo rotulo="Descrição">
          {(i) => <input id={i} className="input" maxLength={200} value={descricao} onChange={(e) => setDescricao(e.target.value)} />}
        </Campo>
        {salvar.isError && <div className="alerta-erro" role="alert">{salvar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={salvar.isPending} disabled={nome.trim().length < 2}>Salvar</Botao>
        </div>
      </form>
    </Modal>
  );
}
