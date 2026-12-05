import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown, ChevronRight, Download, Eye, File, FileImage, FileSpreadsheet, FileText, Folder, FolderOpen, Library,
  ListChecks, Map as IconeMapa, Presentation, Search, Upload,
} from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type MouseEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  baixarArquivoAcervo, enviarAoAcervo, listarAcervo, listarPastas, resumoAcervo, type FiltrosAcervo,
} from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal, Paginacao } from "../../components/ui";
import type { ArquivoAcervo, PastaDocumento, ResumoAcervo } from "../../types";
import { salvarArquivo } from "../../utils/arquivo";
import { abrirEmNovaAba, EtiquetaPasta, SeloRevisao } from "./comum";

const ABRE_NO_NAVEGADOR = new Set([".pdf", ".png", ".jpg", ".jpeg", ".txt"]);
const MIME: Record<string, string> = { ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg", ".txt": "text/plain" };
const REVISAO = { vencidas: "Revisão vencida", chegando: "Revisão chegando", alerta: "Vencida ou chegando",
  sem_validade: "Sem data de revisão" } as const;
type Revisao = keyof typeof REVISAO;

export function IconeArquivo({ extensao, size = 20 }: { extensao: string; size?: number }) {
  if (extensao === ".pdf") return <FileText size={size} aria-hidden className="ic-pdf" />;
  if ([".xls", ".xlsx", ".ods", ".csv"].includes(extensao)) return <FileSpreadsheet size={size} aria-hidden className="ic-planilha" />;
  if ([".ppt", ".pptx", ".odp"].includes(extensao)) return <Presentation size={size} aria-hidden className="ic-apresentacao" />;
  if ([".png", ".jpg", ".jpeg"].includes(extensao)) return <FileImage size={size} aria-hidden className="ic-imagem" />;
  if ([".doc", ".docx", ".odt", ".rtf", ".txt"].includes(extensao)) return <FileText size={size} aria-hidden className="ic-texto" />;
  return <File size={size} aria-hidden />;
}

export function tamanho(bytes: number | null): string {
  if (!bytes) return "—";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`;
}

/** Abre no navegador (PDF, imagem) ou baixa (Word, Excel, PowerPoint). */
export async function abrirOuBaixar(a: Pick<ArquivoAcervo, "id" | "titulo" | "extensao">, nome?: string | null) {
  if (ABRE_NO_NAVEGADOR.has(a.extensao)) {
    await abrirEmNovaAba(() => baixarArquivoAcervo(a.id, MIME[a.extensao]));
  } else {
    salvarArquivo(await baixarArquivoAcervo(a.id), nome || `${a.titulo}${a.extensao}`);
  }
}

export const abreNoNavegador = (extensao: string) => ABRE_NO_NAVEGADOR.has(extensao);

type No = PastaDocumento & { filhos: No[]; total: number };

/** As pastas em árvore, com o total de arquivos de cada uma somando as subpastas. */
function montarArvore(pastas: PastaDocumento[]): { raizes: No[]; pais: Map<number, number | null> } {
  const mapa = new Map<number, No>(pastas.map((p) => [p.id, { ...p, filhos: [], total: 0 }]));
  const raizes: No[] = [];
  for (const no of mapa.values()) {
    const pai = no.pai_id !== null ? mapa.get(no.pai_id) : undefined;
    if (pai) pai.filhos.push(no);
    else raizes.push(no);
  }
  const somar = (n: No): number => (n.total = n.arquivos + n.filhos.reduce((s, f) => s + somar(f), 0));
  raizes.forEach(somar);
  const ordenar = (ns: No[]) => {
    ns.sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR", { numeric: true }));
    ns.forEach((n) => ordenar(n.filhos));
  };
  ordenar(raizes);
  return { raizes, pais: new Map(pastas.map((p) => [p.id, p.pai_id])) };
}

/**
 * Acervo: os arquivos da instituição (importados das pastas da Qualidade ou enviados aqui) e os documentos controlados
 * emitidos no app, nas mesmas pastas e subpastas, com busca também dentro do texto dos arquivos e o controle de
 * revisão (vencida, chegando). Quem usa o módulo consulta e baixa; redator e administrador enviam.
 */
export function Acervo() {
  const [params, setParams] = useSearchParams();
  const navegar = useNavigate();
  const pastaSel = params.get("pasta") ? Number(params.get("pasta")) : undefined;
  const filtros: FiltrosAcervo = {
    pasta_id: pastaSel,
    subpastas: params.get("subpastas") !== "nao",
    busca: params.get("busca") || undefined,
    tipo: params.get("tipo") || undefined,
    setor: params.get("setor") || undefined,
    situacao: (params.get("situacao") as FiltrosAcervo["situacao"]) || undefined,
    revisao: (params.get("revisao") as Revisao) || undefined,
    conferir: params.get("conferir") === "sim" || undefined,
    construcao: (params.get("construcao") as FiltrosAcervo["construcao"]) || undefined,
  };
  const ordem = (params.get("ordem") as "titulo" | "codigo" | "recentes" | "revisao") || "titulo";
  const pagina = Number(params.get("pagina") || 1);
  const [busca, setBusca] = useState(params.get("busca") ?? "");
  const [enviando, setEnviando] = useState(false);

  function mudar(novos: Record<string, string | undefined>) {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(novos)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    if (!("pagina" in novos)) p.delete("pagina");
    setParams(p, { replace: true });
  }

  useEffect(() => {
    const t = setTimeout(() => {
      if ((params.get("busca") ?? "") !== busca.trim()) mudar({ busca: busca.trim() || undefined });
    }, 350);
    return () => clearTimeout(t);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const pastas = useQuery({ queryKey: ["pastas-documento"], queryFn: listarPastas });
  const resumo = useQuery({ queryKey: ["acervo-resumo"], queryFn: resumoAcervo });
  const lista = useQuery({
    queryKey: ["acervo", filtros, ordem, pagina],
    queryFn: () => listarAcervo({ ...filtros, ordem, pagina }),
  });
  const arvore = useMemo(() => montarArvore(pastas.data ?? []), [pastas.data]);
  const caminho = pastaSel ? pastas.data?.find((p) => p.id === pastaSel)?.caminho : undefined;
  const filtrando = Boolean(filtros.busca || filtros.tipo || filtros.setor || filtros.revisao || filtros.conferir
    || filtros.construcao || (filtros.situacao && filtros.situacao !== "VIGENTE"));

  return (
    <>
      <header className="pagina-topo">
        <div>
          <h1>Acervo</h1>
          <p className="texto-suave">
            Os arquivos da instituição nas mesmas pastas da Qualidade, com o controle de documentos: código, versão,
            emissão e próxima revisão. A busca olha também dentro do texto dos arquivos (os digitalizados são lidos por
            OCR). Cada documento pode ser construído no app, na mesma pasta, para ser revisto e emitido aqui.
          </p>
        </div>
        <div className="grupo">
          <Link to="/documentos/acervo/mapa" className="btn btn-secundario"><IconeMapa size={18} /> Mapa da construção</Link>
          <Link to="/documentos/lista-mestra" className="btn btn-secundario"><ListChecks size={18} /> Lista mestra</Link>
          <Botao onClick={() => setEnviando(true)}><Upload size={18} /> Enviar arquivo</Botao>
        </div>
      </header>

      {resumo.data && <Indicadores r={resumo.data} filtros={filtros} mudar={mudar} />}

      <div className="acervo-grade">
        <nav className="cartao arvore-pastas" aria-label="Pastas do acervo">
          <button type="button" className={`no-pasta raiz ${pastaSel === undefined ? "ativo" : ""}`}
            onClick={() => mudar({ pasta: undefined })}>
            <Library size={16} aria-hidden /> <span className="no-nome">Todo o acervo</span>
            {resumo.data && <span className="no-total">{resumo.data.total}</span>}
          </button>
          {pastas.isPending ? <Carregando /> : arvore.raizes.map((n) => (
            <RamoPasta key={n.id} no={n} nivel={0} selecionada={pastaSel} pais={arvore.pais}
              aoEscolher={(id) => mudar({ pasta: String(id) })} />
          ))}
        </nav>

        <section className="acervo-lista">
          <div className="grupo filtros-documentos">
            <div className="busca-documentos">
              <Search size={16} aria-hidden />
              <input className="input" type="search" placeholder="Título, código, setor ou uma palavra do texto" value={busca}
                aria-label="Buscar no acervo" onChange={(e) => setBusca(e.target.value)} />
            </div>
            <select className="input" aria-label="Tipo" value={filtros.tipo ?? ""} onChange={(e) => mudar({ tipo: e.target.value || undefined })}>
              <option value="">Todos os tipos</option>
              {resumo.data?.tipos.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <select className="input" aria-label="Setor" value={filtros.setor ?? ""} onChange={(e) => mudar({ setor: e.target.value || undefined })}>
              <option value="">Todos os setores</option>
              {resumo.data?.setores.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <select className="input" aria-label="Revisão" value={filtros.revisao ?? ""}
              onChange={(e) => mudar({ revisao: e.target.value || undefined })}>
              <option value="">Qualquer revisão</option>
              {(Object.keys(REVISAO) as Revisao[]).map((r) => <option key={r} value={r}>{REVISAO[r]}</option>)}
            </select>
            <select className="input" aria-label="Situação" value={filtros.situacao ?? "VIGENTE"}
              onChange={(e) => mudar({ situacao: e.target.value === "VIGENTE" ? undefined : e.target.value })}>
              <option value="VIGENTE">Vigentes</option>
              <option value="OBSOLETO">Obsoletos</option>
              <option value="TODOS">Vigentes e obsoletos</option>
            </select>
            <select className="input" aria-label="Construção no app" value={filtros.construcao ?? ""}
              onChange={(e) => mudar({ construcao: e.target.value || undefined })}>
              <option value="">No app ou não</option>
              <option value="construidos">Construídos no app</option>
              <option value="a_construir">A construir</option>
              <option value="ficam">Ficam como arquivo</option>
            </select>
            <select className="input" aria-label="Ordem" value={ordem}
              onChange={(e) => mudar({ ordem: e.target.value === "titulo" ? undefined : e.target.value })}>
              <option value="titulo">Por título</option>
              <option value="codigo">Por código</option>
              <option value="revisao">Revisão mais próxima</option>
              <option value="recentes">Mexidos por último</option>
            </select>
          </div>
          <div className="grupo opcoes-acervo">
            {caminho && <span className="texto-suave">Em <strong>{caminho}</strong></span>}
            {pastaSel !== undefined && (
              <label className="checkbox">
                <input type="checkbox" checked={filtros.subpastas} onChange={(e) => mudar({ subpastas: e.target.checked ? undefined : "nao" })} />
                Incluir as subpastas
              </label>
            )}
            <label className="checkbox">
              <input type="checkbox" checked={Boolean(filtros.conferir)} onChange={(e) => mudar({ conferir: e.target.checked ? "sim" : undefined })} />
              Só os importados a conferir
            </label>
          </div>

          {lista.isPending ? <Carregando /> : lista.isError ? <ErroBox erro={lista.error} /> : lista.data.total === 0 ? (
            <div className="aviso-vazio" role="status">
              {filtrando ? "Nenhum arquivo com estes filtros." : "Nenhum arquivo nesta pasta ainda."}
            </div>
          ) : (
            <>
              <p className="texto-suave contagem-acervo">{lista.data.total} arquivo{lista.data.total === 1 ? "" : "s"}</p>
              <ul className="lista-acervo">
                {lista.data.itens.map((a) => (
                  <ItemAcervo key={a.id} a={a} mostrarPasta={filtrando || filtros.subpastas !== false}
                    aoAbrir={() => navegar(`/documentos/acervo/${a.id}`)} />
                ))}
              </ul>
              <Paginacao pagina={pagina} total={lista.data.total} porPagina={lista.data.por_pagina}
                aoMudar={(p) => mudar({ pagina: String(p) })} />
            </>
          )}
        </section>
      </div>

      {enviando && (
        <ModalEnviar pastas={pastas.data ?? []} pastaInicial={pastaSel} resumo={resumo.data}
          aoFechar={() => setEnviando(false)} aoEnviar={(id) => navegar(`/documentos/acervo/${id}`)} />
      )}
    </>
  );
}

function Indicadores({ r, filtros, mudar }: {
  r: ResumoAcervo; filtros: FiltrosAcervo; mudar: (n: Record<string, string | undefined>) => void;
}) {
  const cartao = (rotulo: string, valor: number, classe: string, ativo: boolean, aoClicar: (() => void) | null,
    dica: string) => (
    <button type="button" className={`indicador-acervo ${classe} ${ativo ? "ativo" : ""}`} title={dica}
      aria-pressed={aoClicar ? ativo : undefined} disabled={!aoClicar} onClick={aoClicar ?? undefined}>
      <strong>{valor.toLocaleString("pt-BR")}</strong>
      <span>{rotulo}</span>
    </button>
  );
  return (
    <div className="indicadores-acervo">
      {cartao("vigentes", r.vigentes, "", !filtros.revisao && !filtros.conferir && !filtros.construcao,
        () => mudar({ revisao: undefined, conferir: undefined, situacao: undefined, construcao: undefined }),
        "Todos os arquivos vigentes")}
      {cartao("construídos no app", r.construidos, r.construidos ? "normal" : "", filtros.construcao === "construidos",
        () => mudar({ construcao: "construidos" }), "Já viraram documento do app (rascunho para conferir e emitir)")}
      {cartao("a construir", r.a_construir, "", filtros.construcao === "a_construir",
        () => mudar({ construcao: "a_construir" }), "Documentos e formulários que dá para construir no app")}
      {cartao("revisão vencida", r.revisao_vencida, r.revisao_vencida ? "critico" : "", filtros.revisao === "vencidas",
        () => mudar({ revisao: "vencidas", ordem: "revisao" }), "Vigentes com a data da próxima revisão já passada")}
      {cartao(`revisão em até ${r.dias_revisao} dias`, r.revisao_chegando, r.revisao_chegando ? "atencao" : "",
        filtros.revisao === "chegando", () => mudar({ revisao: "chegando", ordem: "revisao" }),
        "Vigentes com a próxima revisão chegando")}
      {cartao("a conferir", r.a_conferir, r.a_conferir ? "atencao" : "", Boolean(filtros.conferir),
        () => mudar({ conferir: "sim" }), "Importados: os dados vieram do nome e do cabeçalho do arquivo")}
      {cartao("lidos por OCR", r.lidos_por_ocr, "", false, null,
        "Digitalizados: o texto foi lido da imagem e a busca acha por ele (pode haver letras trocadas)")}
      {r.sem_texto > 0 && cartao("sem texto", r.sem_texto, "", false, null,
        "A busca não olha o conteúdo destes (desenhos, fotos): são achados pelo título, código e pasta")}
    </div>
  );
}

function RamoPasta({ no, nivel, selecionada, pais, aoEscolher }: {
  no: No; nivel: number; selecionada: number | undefined; pais: Map<number, number | null>;
  aoEscolher: (id: number) => void;
}) {
  // aberta se a pasta escolhida está dentro dela
  const contemSelecionada = useMemo(() => {
    let atual: number | null = selecionada ?? null;
    for (let guarda = 0; atual !== null && guarda < 50; guarda++) {
      if (atual === no.id) return true;
      atual = pais.get(atual) ?? null;
    }
    return false;
  }, [selecionada, no.id, pais]);
  const [aberta, setAberta] = useState(contemSelecionada);
  useEffect(() => { if (contemSelecionada) setAberta(true); }, [contemSelecionada]);
  const ativa = selecionada === no.id;
  return (
    <div className="ramo-pasta">
      <div className={`no-pasta ${ativa ? "ativo" : ""} ${no.total === 0 ? "vazia" : ""}`}
        style={{ paddingLeft: `${0.35 + nivel * 0.9}rem` }}>
        {no.filhos.length > 0 ? (
          <button type="button" className="no-abrir" aria-label={aberta ? `Fechar ${no.nome}` : `Abrir ${no.nome}`}
            aria-expanded={aberta} onClick={() => setAberta((v) => !v)}>
            {aberta ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          </button>
        ) : <span className="no-abrir" aria-hidden />}
        <button type="button" className="no-escolher" onClick={() => aoEscolher(no.id)} aria-current={ativa ? "true" : undefined}>
          {aberta && no.filhos.length ? <FolderOpen size={16} aria-hidden /> : <Folder size={16} aria-hidden />}
          <span className="no-nome">{no.nome}</span>
          <span className="no-total">{no.total}</span>
        </button>
      </div>
      {aberta && no.filhos.map((f) => (
        <RamoPasta key={f.id} no={f} nivel={nivel + 1} selecionada={selecionada} pais={pais} aoEscolher={aoEscolher} />
      ))}
    </div>
  );
}

function ItemAcervo({ a, mostrarPasta, aoAbrir }: { a: ArquivoAcervo; mostrarPasta: boolean; aoAbrir: () => void }) {
  const avisar = useToast();
  const [abrindo, setAbrindo] = useState(false);
  const abre = ABRE_NO_NAVEGADOR.has(a.extensao);
  async function abrir(e: MouseEvent) {
    e.stopPropagation();
    setAbrindo(true);
    try {
      await abrirOuBaixar(a);
    } catch (erro) {
      avisar((erro as Error).message, "erro");
    } finally {
      setAbrindo(false);
    }
  }
  return (
    <li className={`item-acervo ${a.situacao === "OBSOLETO" ? "obsoleto" : ""}`} onClick={aoAbrir}>
      <span className="item-acervo-icone"><IconeArquivo extensao={a.extensao} /></span>
      <div className="item-acervo-corpo">
        <Link to={`/documentos/acervo/${a.id}`} className="link-forte" onClick={(e) => e.stopPropagation()}>{a.titulo}</Link>
        <div className="item-acervo-meta">
          {a.codigo && <span className="codigo-qualidade">{a.codigo}</span>}
          {a.versao && <span>versão {a.versao}</span>}
          {a.tipo && <span>{a.tipo}</span>}
          {a.setor && <span>{a.setor}</span>}
          {mostrarPasta && a.pasta_caminho && <EtiquetaPasta nome={a.pasta_caminho} />}
        </div>
        {a.trecho && <p className="trecho-busca">{a.trecho}</p>}
      </div>
      <div className="item-acervo-selos">
        {a.situacao === "OBSOLETO" && <span className="selo-doc selo-doc-CRITICO">Obsoleto</span>}
        <SeloRevisao arquivo={a} />
        {!a.conferido && <span className="selo-doc selo-doc-ATENCAO">A conferir</span>}
        {a.documento_id && <span className="selo-doc selo-doc-NORMAL">Emitido no app</span>}
        {a.construido_id && (
          <Link to={`/documentos/${a.construido_id}`} className="selo-doc selo-doc-NORMAL selo-link"
            onClick={(e) => e.stopPropagation()} title="Abrir o documento construído no app">No app</Link>
        )}
        {a.ocr && <span className="selo-doc selo-doc-NEUTRO" title="Texto lido por OCR (digitalizado)">OCR</span>}
      </div>
      <button type="button" className="btn-icone" disabled={abrindo} onClick={abrir}
        title={abre ? "Abrir" : "Baixar"} aria-label={`${abre ? "Abrir" : "Baixar"} ${a.titulo}`}>
        {abre ? <Eye size={17} /> : <Download size={17} />}
      </button>
    </li>
  );
}

function ModalEnviar({ pastas, pastaInicial, resumo, aoFechar, aoEnviar }: {
  pastas: PastaDocumento[]; pastaInicial?: number; resumo?: ResumoAcervo; aoFechar: () => void;
  aoEnviar: (id: number) => void;
}) {
  const qc = useQueryClient();
  const avisar = useToast();
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [campos, setCampos] = useState({ pasta_id: pastaInicial ? String(pastaInicial) : "", titulo: "", codigo: "",
    versao: "", emissao: "", validade: "", tipo: "", setor: "" });
  const muda = (c: keyof typeof campos) => (e: { target: { value: string } }) =>
    setCampos((a) => ({ ...a, [c]: e.target.value }));
  const enviar = useMutation({
    mutationFn: () => enviarAoAcervo(arquivo!, { ...campos, pasta_id: campos.pasta_id ? Number(campos.pasta_id) : null }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["acervo"] });
      qc.invalidateQueries({ queryKey: ["acervo-resumo"] });
      qc.invalidateQueries({ queryKey: ["pastas-documento"] });
      avisar(`${a.titulo} entrou no acervo.`);
      aoEnviar(a.id);
    },
  });
  return (
    <Modal titulo="Enviar arquivo ao acervo" aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e: FormEvent) => { e.preventDefault(); if (arquivo) enviar.mutate(); }}>
        <Campo rotulo="Arquivo *" dica="PDF, Word, Excel, PowerPoint ou imagem.">
          {(i) => <input id={i} className="input" type="file" required
            accept=".pdf,.doc,.docx,.odt,.rtf,.txt,.xls,.xlsx,.ods,.csv,.ppt,.pptx,.odp,.png,.jpg,.jpeg"
            onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} />}
        </Campo>
        <Campo rotulo="Pasta">
          {(i) => (
            <select id={i} className="input" value={campos.pasta_id} onChange={muda("pasta_id")}>
              <option value="">Sem pasta</option>
              {pastas.filter((p) => p.ativo).map((p) => <option key={p.id} value={p.id}>{p.caminho}</option>)}
            </select>
          )}
        </Campo>
        <p className="texto-suave">
          O que ficar em branco sai do nome e do cabeçalho do arquivo (código, versão, emissão e próxima revisão), quando
          houver. Dá para corrigir depois, na ficha.
        </p>
        <div className="grade-2">
          <Campo rotulo="Título">{(i) => <input id={i} className="input" maxLength={255} value={campos.titulo} onChange={muda("titulo")} />}</Campo>
          <Campo rotulo="Código">
            {(i) => <input id={i} className="input" maxLength={60} value={campos.codigo} placeholder="Ex.: POP.CME.001" onChange={muda("codigo")} />}
          </Campo>
          <Campo rotulo="Tipo">
            {(i) => <><input id={i} className="input" maxLength={60} list="tipos-acervo" value={campos.tipo} onChange={muda("tipo")} />
              <datalist id="tipos-acervo">{resumo?.tipos.map((t) => <option key={t} value={t} />)}</datalist></>}
          </Campo>
          <Campo rotulo="Setor">
            {(i) => <><input id={i} className="input" maxLength={80} list="setores-acervo" value={campos.setor} onChange={muda("setor")} />
              <datalist id="setores-acervo">{resumo?.setores.map((s) => <option key={s} value={s} />)}</datalist></>}
          </Campo>
        </div>
        <div className="grade-3">
          <Campo rotulo="Versão">{(i) => <input id={i} className="input" maxLength={10} value={campos.versao} onChange={muda("versao")} />}</Campo>
          <Campo rotulo="Emissão">{(i) => <input id={i} className="input" type="date" value={campos.emissao} onChange={muda("emissao")} />}</Campo>
          <Campo rotulo="Próxima revisão">{(i) => <input id={i} className="input" type="date" value={campos.validade} onChange={muda("validade")} />}</Campo>
        </div>
        {enviar.isError && <div className="alerta-erro" role="alert">{enviar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={enviar.isPending} disabled={!arquivo}><Upload size={16} /> Enviar</Botao>
        </div>
      </form>
    </Modal>
  );
}
