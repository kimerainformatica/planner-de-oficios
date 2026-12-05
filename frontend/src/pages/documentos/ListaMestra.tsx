import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileDown, Search, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listaMestra, listaMestraExcel } from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Carregando, ErroBox } from "../../components/ui";
import { salvarArquivo } from "../../utils/arquivo";
import { data } from "../../utils/formato";
import { SeloRevisao } from "./comum";

const semAcento = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/**
 * Lista mestra (controle de documentos da acreditação): uma linha por código vigente, com a versão, a emissão e a
 * próxima revisão; mais de um vigente com o mesmo código e conteúdo diferente aparece como conflito. Sai em Excel.
 */
export function ListaMestra() {
  const navegar = useNavigate();
  const avisar = useToast();
  const consulta = useQuery({ queryKey: ["lista-mestra"], queryFn: listaMestra });
  const [busca, setBusca] = useState("");
  const [tipo, setTipo] = useState("");
  const [so, setSo] = useState<"" | "vencidas" | "chegando" | "conflitos">("");
  const excel = useMutation({
    mutationFn: listaMestraExcel,
    onSuccess: (blob) => salvarArquivo(blob, `lista-mestra-${new Date().toISOString().slice(0, 10)}.xlsx`),
    onError: (e) => avisar(e.message, "erro"),
  });
  const linhas = useMemo(() => consulta.data ?? [], [consulta.data]);
  const tipos = useMemo(() => [...new Set(linhas.map((l) => l.tipo).filter(Boolean) as string[])].sort(), [linhas]);
  const filtradas = linhas.filter((l) => {
    if (tipo && l.tipo !== tipo) return false;
    if (so === "vencidas" && l.alerta_revisao !== "ATRASADO") return false;
    if (so === "chegando" && l.alerta_revisao !== "ATENCAO") return false;
    if (so === "conflitos" && !l.conflito) return false;
    if (!busca.trim()) return true;
    const alvo = semAcento(`${l.codigo} ${l.titulo} ${l.setor ?? ""} ${l.pasta_caminho ?? ""}`);
    return semAcento(busca).split(/\s+/).every((p) => alvo.includes(p));
  });
  const vencidas = linhas.filter((l) => l.alerta_revisao === "ATRASADO").length;
  const chegando = linhas.filter((l) => l.alerta_revisao === "ATENCAO").length;
  const conflitos = linhas.filter((l) => l.conflito).length;

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to="/documentos/acervo" className="voltar"><ArrowLeft size={16} /> Acervo</Link>
          <h1>Lista mestra</h1>
          <p className="texto-suave">
            Os documentos vigentes com código: a versão que vale, quando saiu e quando deve ser revista. É a lista para a
            auditoria da acreditação; o documento sem código não entra (dá para pôr o código na ficha dele).
          </p>
        </div>
        <Botao className="btn btn-secundario" carregando={excel.isPending} onClick={() => excel.mutate()}>
          <FileDown size={18} /> Baixar em Excel
        </Botao>
      </header>

      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroBox erro={consulta.error} /> : (
        <>
          <div className="grupo filtros-documentos">
            <div className="busca-documentos">
              <Search size={16} aria-hidden />
              <input className="input" type="search" placeholder="Código, título, setor ou pasta" value={busca}
                aria-label="Filtrar a lista mestra" onChange={(e) => setBusca(e.target.value)} />
            </div>
            <select className="input" aria-label="Tipo" value={tipo} onChange={(e) => setTipo(e.target.value)}>
              <option value="">Todos os tipos</option>
              {tipos.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <select className="input" aria-label="Mostrar" value={so} onChange={(e) => setSo(e.target.value as typeof so)}>
              <option value="">Todos os {linhas.length}</option>
              <option value="vencidas">Revisão vencida ({vencidas})</option>
              <option value="chegando">Revisão chegando ({chegando})</option>
              <option value="conflitos">Conflito de versões ({conflitos})</option>
            </select>
          </div>
          {conflitos > 0 && (
            <div className="alerta-info" role="status">
              <TriangleAlert size={16} aria-hidden /> {conflitos} código{conflitos === 1 ? "" : "s"} com versões diferentes
              valendo ao mesmo tempo. Abra e deixe só a que vale: a outra fica obsoleta ou recebe o código certo. (O mesmo
              documento em Word e em PDF, na mesma versão, não é conflito.)
            </div>
          )}
          {filtradas.length === 0 ? (
            <div className="aviso-vazio" role="status">
              {linhas.length === 0 ? "Nenhum documento vigente com código ainda." : "Nenhum documento com estes filtros."}
            </div>
          ) : (
            <div className="tabela-box">
              <table className="tabela tabela-lista-mestra">
                <thead>
                  <tr>
                    <th>Código</th>
                    <th>Título</th>
                    <th>Versão</th>
                    <th>Emissão</th>
                    <th>Próxima revisão</th>
                  </tr>
                </thead>
                <tbody>
                  {filtradas.map((l) => (
                    <tr key={l.codigo} className="linha-clicavel" onClick={() => navegar(`/documentos/acervo/${l.id}`)}>
                      <td className="sem-quebra">
                        <span className="codigo-qualidade">{l.codigo}</span>
                        {l.conflito && <span className="selo-doc selo-doc-ATENCAO selo-assinar">Conflito</span>}
                      </td>
                      <td>
                        <Link to={`/documentos/acervo/${l.id}`} className="link-forte" onClick={(e) => e.stopPropagation()}>{l.titulo}</Link>
                        <small className="celula-sub">{[l.tipo, l.setor].filter(Boolean).join(" · ")}
                          {l.arquivos > 1 ? ` · ${l.arquivos} arquivos` : ""}{l.documento_id ? " · emitido no app" : ""}</small>
                      </td>
                      <td className="sem-quebra">{l.versao ?? "—"}</td>
                      <td className="sem-quebra">{l.emissao ? data(l.emissao) : "—"}</td>
                      <td className="sem-quebra">{l.validade ? <SeloRevisao arquivo={l} /> : <span className="texto-suave">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
