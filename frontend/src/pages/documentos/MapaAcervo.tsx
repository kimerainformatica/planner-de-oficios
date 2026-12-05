import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FileDown, Hammer, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { construirNoApp, mapaAcervo, mapaAcervoExcel } from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Carregando, ErroBox } from "../../components/ui";
import type { AcaoConstrucao, LinhaMapaAcervo } from "../../types";
import { salvarArquivo } from "../../utils/arquivo";
import { IconeArquivo } from "./Acervo";

const semAcento = (t: string) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const ROTULO: Record<AcaoConstrucao, string> = {
  DOCUMENTO: "Documento", FORMULARIO: "Formulário", ARQUIVO: "Fica como arquivo",
};
type Mostrar = "" | "construidos" | "DOCUMENTO" | "FORMULARIO" | "ARQUIVO";

function situacao(l: LinhaMapaAcervo): Mostrar {
  return l.construido_id ? "construidos" : l.acao;
}

/**
 * O mapa da construção: o que cada arquivo vigente do acervo vira no app. Documento (com capa, sumário e histórico),
 * formulário (só o cabeçalho de controle e o título) ou fica como arquivo (desenho, apresentação, registro do que já
 * aconteceu, outro formato do mesmo documento), sempre com o porquê. Sai em Excel.
 */
export function MapaAcervo() {
  const qc = useQueryClient();
  const avisar = useToast();
  const navegar = useNavigate();
  const consulta = useQuery({ queryKey: ["acervo-mapa"], queryFn: mapaAcervo });
  const [busca, setBusca] = useState("");
  const [mostrar, setMostrar] = useState<Mostrar>("");
  const [limite, setLimite] = useState(150);
  const excel = useMutation({
    mutationFn: mapaAcervoExcel,
    onSuccess: (blob) => salvarArquivo(blob, `mapa-do-acervo-${new Date().toISOString().slice(0, 10)}.xlsx`),
    onError: (e) => avisar(e.message, "erro"),
  });
  const construir = useMutation({
    mutationFn: (id: number) => construirNoApp(id),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["acervo-mapa"] });
      qc.invalidateQueries({ queryKey: ["acervo-resumo"] });
      qc.invalidateQueries({ queryKey: ["acervo"] });
      avisar(`Construído (documento nº ${r.documento_id}).`);
      navegar(`/documentos/${r.documento_id}`);
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const linhas = useMemo(() => consulta.data ?? [], [consulta.data]);
  const contagem = useMemo(() => {
    const c: Record<string, number> = {};
    for (const l of linhas) c[situacao(l)] = (c[situacao(l)] ?? 0) + 1;
    return c;
  }, [linhas]);
  const filtradas = linhas.filter((l) => {
    if (mostrar && situacao(l) !== mostrar) return false;
    if (!busca.trim()) return true;
    const alvo = semAcento(`${l.titulo} ${l.nome_original ?? ""} ${l.pasta_caminho ?? ""} ${l.modelo ?? ""} ${l.motivo}`);
    return semAcento(busca).split(/\s+/).every((p) => alvo.includes(p));
  });

  const cartao = (valor: Mostrar, rotulo: string, classe = "") => (
    <button type="button" className={`indicador-acervo ${classe} ${mostrar === valor ? "ativo" : ""}`}
      aria-pressed={mostrar === valor} onClick={() => setMostrar(mostrar === valor ? "" : valor)}>
      <strong>{(valor ? contagem[valor] ?? 0 : linhas.length).toLocaleString("pt-BR")}</strong>
      <span>{rotulo}</span>
    </button>
  );

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to="/documentos/acervo" className="voltar"><ArrowLeft size={16} /> Acervo</Link>
          <h1>Mapa da construção</h1>
          <p className="texto-suave">
            O que cada arquivo do acervo vira no app, na mesma pasta: <strong>documento</strong> (POP, protocolo,
            política…: com capa, sumário e histórico), <strong>formulário</strong> (checklist, ficha, matriz, SIPOC…:
            só o cabeçalho de controle e o título) ou <strong>fica como arquivo</strong> (desenhos, apresentações, os
            registros do que já aconteceu e o mesmo documento em outro formato).
          </p>
        </div>
        <Botao className="btn btn-secundario" carregando={excel.isPending} onClick={() => excel.mutate()}>
          <FileDown size={18} /> Baixar em Excel
        </Botao>
      </header>

      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroBox erro={consulta.error} /> : (
        <>
          <div className="indicadores-acervo">
            {cartao("", "arquivos vigentes")}
            {cartao("construidos", "construídos no app", "normal")}
            {cartao("DOCUMENTO", "a construir: documento")}
            {cartao("FORMULARIO", "a construir: formulário")}
            {cartao("ARQUIVO", "ficam como arquivo")}
          </div>
          <div className="grupo filtros-documentos">
            <div className="busca-documentos">
              <Search size={16} aria-hidden />
              <input className="input" type="search" placeholder="Arquivo, pasta, modelo ou o motivo" value={busca}
                aria-label="Filtrar o mapa" onChange={(e) => { setBusca(e.target.value); setLimite(150); }} />
            </div>
          </div>
          {filtradas.length === 0 ? (
            <div className="aviso-vazio" role="status">Nenhum arquivo com estes filtros.</div>
          ) : (
            <div className="tabela-box">
              <table className="tabela tabela-mapa">
                <thead>
                  <tr>
                    <th>Arquivo</th>
                    <th>O que vira</th>
                    <th>Por quê</th>
                    <th aria-label="Ação" />
                  </tr>
                </thead>
                <tbody>
                  {filtradas.slice(0, limite).map((l) => (
                    <tr key={l.id}>
                      <td>
                        <div className="mapa-arquivo">
                          <IconeArquivo extensao={l.extensao} size={18} />
                          <div>
                            <Link to={`/documentos/acervo/${l.id}`} className="link-forte">{l.nome_original ?? l.titulo}</Link>
                            <small className="celula-sub quebra">{l.pasta_caminho ?? "Sem pasta"}
                              {l.texto === "OCR" ? " · texto por OCR" : l.texto === "não" ? " · sem texto" : ""}</small>
                          </div>
                        </div>
                      </td>
                      <td className="sem-quebra">
                        {l.construido_id
                          ? <span className="selo-doc selo-doc-NORMAL">Construído</span>
                          : <span className={`selo-doc selo-mapa-${l.acao}`}>{ROTULO[l.acao]}</span>}
                        {l.modelo && <small className="celula-sub">{l.modelo}</small>}
                      </td>
                      <td className="mapa-motivo">{l.motivo}</td>
                      <td className="sem-quebra">
                        {l.construido_id ? (
                          <Link className="btn btn-fantasma btn-pequeno" to={`/documentos/${l.construido_id}`}>Abrir</Link>
                        ) : l.acao !== "ARQUIVO" ? (
                          <Botao className="btn btn-secundario btn-pequeno"
                            carregando={construir.isPending && construir.variables === l.id}
                            disabled={construir.isPending} onClick={() => construir.mutate(l.id)}>
                            <Hammer size={14} /> Construir
                          </Botao>
                        ) : l.mesmo_que_id ? (
                          <Link className="link" to={`/documentos/acervo/${l.mesmo_que_id}`}>Ver o construído</Link>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {filtradas.length > limite && (
            <div className="acoes-form">
              <button type="button" className="btn btn-fantasma" onClick={() => setLimite((n) => n + 150)}>
                Mostrar mais ({filtradas.length - limite} restantes)
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}
