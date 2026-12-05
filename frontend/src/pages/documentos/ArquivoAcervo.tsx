import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Ban, Download, Eye, FilePlus2, FileSignature, Hammer, RotateCcw, Save, Trash2,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  alterarArquivoAcervo, construirNoApp, excluirArquivoAcervo, listarPastas, novaVersaoAcervo, obterArquivoAcervo,
  resumoAcervo, tornarObsoleto, tornarVigente, type CamposArquivo,
} from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal } from "../../components/ui";
import type { ArquivoAcervoDetalhe } from "../../types";
import { data, dataHora } from "../../utils/formato";
import { abreNoNavegador, abrirOuBaixar, IconeArquivo, tamanho } from "./Acervo";
import { SeloRevisao } from "./comum";

type Ficha = { titulo: string; codigo: string; tipo: string; setor: string; versao: string; emissao: string;
  validade: string; pasta_id: string; observacao: string };

function fichaDe(a: ArquivoAcervoDetalhe): Ficha {
  return { titulo: a.titulo, codigo: a.codigo ?? "", tipo: a.tipo ?? "", setor: a.setor ?? "", versao: a.versao ?? "",
    emissao: a.emissao ?? "", validade: a.validade ?? "", pasta_id: a.pasta_id ? String(a.pasta_id) : "",
    observacao: a.observacao ?? "" };
}

/** Um arquivo do acervo: a ficha (código, versão, datas, pasta), as versões, as cópias e as ações. */
export function ArquivoAcervo() {
  const id = Number(useParams().id);
  const consulta = useQuery({ queryKey: ["acervo-item", id], queryFn: () => obterArquivoAcervo(id) });
  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) return <ErroBox erro={consulta.error} />;
  return <Detalhe a={consulta.data} />;
}

function Detalhe({ a }: { a: ArquivoAcervoDetalhe }) {
  const qc = useQueryClient();
  const avisar = useToast();
  const navegar = useNavigate();
  const pastas = useQuery({ queryKey: ["pastas-documento"], queryFn: listarPastas });
  const resumo = useQuery({ queryKey: ["acervo-resumo"], queryFn: resumoAcervo });
  const [f, setF] = useState<Ficha>(() => fichaDe(a));
  useEffect(() => setF(fichaDe(a)), [a]);
  const [versaoNova, setVersaoNova] = useState(false);
  const [obsoletando, setObsoletando] = useState(false);
  const [abrindo, setAbrindo] = useState(false);
  const doApp = a.documento_id !== null;
  const editavel = a.pode_editar;
  const muda = (c: keyof Ficha) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [c]: e.target.value }));

  const atualizar = (novo: ArquivoAcervoDetalhe) => {
    qc.setQueryData(["acervo-item", novo.id], novo);
    qc.invalidateQueries({ queryKey: ["acervo"] });
    qc.invalidateQueries({ queryKey: ["acervo-resumo"] });
    qc.invalidateQueries({ queryKey: ["lista-mestra"] });
    qc.invalidateQueries({ queryKey: ["pastas-documento"] });
  };
  const salvar = useMutation({
    mutationFn: () => {
      const texto = (v: string) => v.trim() || null;
      const dados: CamposArquivo = { tipo: texto(f.tipo), setor: texto(f.setor), observacao: texto(f.observacao),
        pasta_id: f.pasta_id ? Number(f.pasta_id) : null };
      if (!doApp) {
        Object.assign(dados, { titulo: f.titulo.trim(), codigo: texto(f.codigo), versao: texto(f.versao),
          emissao: f.emissao || null, validade: f.validade || null });
      }
      return alterarArquivoAcervo(a.id, dados);
    },
    onSuccess: (novo) => { atualizar(novo); avisar("Ficha salva e conferida."); },
  });
  const vigente = useMutation({
    mutationFn: () => tornarVigente(a.id),
    onSuccess: (novo) => { atualizar(novo); avisar("Voltou a valer."); },
    onError: (e) => avisar(e.message, "erro"),
  });
  const construir = useMutation({
    mutationFn: () => construirNoApp(a.id),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["acervo"] });
      qc.invalidateQueries({ queryKey: ["acervo-resumo"] });
      qc.invalidateQueries({ queryKey: ["acervo-item", a.id] });
      qc.invalidateQueries({ queryKey: ["documentos"] });
      const partes = [`${r.secoes} seç${r.secoes === 1 ? "ão" : "ões"}`, `${r.tabelas} tabela${r.tabelas === 1 ? "" : "s"}`,
        `${r.imagens} image${r.imagens === 1 ? "m" : "ns"}`];
      avisar(`Construído: ${partes.join(", ")}${r.ocr ? " (texto lido por OCR: confira com atenção)" : ""}.`);
      navegar(`/documentos/${r.documento_id}`);
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const podeConstruir = !doApp && a.situacao === "VIGENTE" && a.construido_id === null
    && (a.construcao === "DOCUMENTO" || a.construcao === "FORMULARIO");
  const apagar = useMutation({
    mutationFn: () => excluirArquivoAcervo(a.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acervo"] });
      qc.invalidateQueries({ queryKey: ["acervo-resumo"] });
      avisar("Apagado do acervo.");
      navegar("/documentos/acervo", { replace: true });
    },
    onError: (e) => avisar(e.message, "erro"),
  });

  async function abrir() {
    setAbrindo(true);
    try {
      await abrirOuBaixar(a, a.nome_original);
    } catch (e) {
      avisar((e as Error).message, "erro");
    } finally {
      setAbrindo(false);
    }
  }

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to={a.pasta_id ? `/documentos/acervo?pasta=${a.pasta_id}` : "/documentos/acervo"} className="voltar">
            <ArrowLeft size={16} /> Acervo
          </Link>
          <h1 className="titulo-arquivo"><IconeArquivo extensao={a.extensao} size={26} /> {a.titulo}</h1>
          <div className="grupo selos-arquivo">
            {a.codigo && <span className="codigo-qualidade">{a.codigo}</span>}
            {a.versao && <span className="texto-suave">versão {a.versao}</span>}
            <span className={`selo-doc selo-doc-${a.situacao === "VIGENTE" ? "NORMAL" : "CRITICO"}`}>
              {a.situacao === "VIGENTE" ? "Vigente" : "Obsoleto"}
            </span>
            <SeloRevisao arquivo={a} />
            {!a.conferido && <span className="selo-doc selo-doc-ATENCAO">A conferir</span>}
          </div>
        </div>
        <div className="grupo">
          <Botao className="btn btn-primario" carregando={abrindo} onClick={abrir}>
            {abreNoNavegador(a.extensao) ? <><Eye size={18} /> Abrir</> : <><Download size={18} /> Baixar</>}
          </Botao>
          {doApp && (
            <Link className="btn btn-secundario" to={`/documentos/${a.documento_id}`}><FileSignature size={16} /> Abrir o documento</Link>
          )}
          {a.construido_id !== null && (
            <Link className="btn btn-secundario" to={`/documentos/${a.construido_id}`}>
              <FileSignature size={16} /> Abrir o documento construído
            </Link>
          )}
          {podeConstruir && (
            <Botao className="btn btn-secundario" carregando={construir.isPending} onClick={() => construir.mutate()}>
              <Hammer size={16} /> Construir no app
            </Botao>
          )}
          {editavel && a.situacao === "VIGENTE" && !doApp && (
            <button className="btn btn-secundario" onClick={() => setVersaoNova(true)}><FilePlus2 size={16} /> Versão nova</button>
          )}
          {editavel && a.situacao === "VIGENTE" && (
            <button className="btn btn-fantasma" onClick={() => setObsoletando(true)}><Ban size={16} /> Tornar obsoleto</button>
          )}
          {editavel && a.situacao === "OBSOLETO" && (
            <Botao className="btn btn-fantasma" carregando={vigente.isPending} onClick={() => vigente.mutate()}>
              <RotateCcw size={16} /> Voltar a valer
            </Botao>
          )}
          {a.pode_excluir && (
            <button className="btn btn-fantasma btn-perigo" disabled={apagar.isPending}
              onClick={() => { if (confirm(`Apagar ${a.titulo} do acervo? Para tirar de uso e manter o histórico, use “Tornar obsoleto”.`)) apagar.mutate(); }}>
              <Trash2 size={16} /> Apagar
            </button>
          )}
        </div>
      </header>

      {!a.conferido && (
        <div className="alerta-info" role="status">
          <span>
            Importado{a.origem ? <> de <strong className="quebra">{a.origem}</strong></> : null}. O título, o código, a versão
            e as datas foram lidos do nome e do cabeçalho do arquivo: confira e salve a ficha.
          </span>
        </div>
      )}
      {a.situacao === "OBSOLETO" && (
        <div className="alerta-erro" role="status">
          <span>
            Obsoleto{a.obsoleto_em ? ` desde ${dataHora(a.obsoleto_em)}` : ""}{a.observacao ? `: ${a.observacao}` : ""}.
            Continua aqui para consulta; a versão que vale está em Versões.
          </span>
        </div>
      )}

      <div className="documento-grade acervo-detalhe">
        <form className="formulario cartao" onSubmit={(e: FormEvent) => { e.preventDefault(); salvar.mutate(); }}>
          <h2 className="titulo-secao">Ficha</h2>
          {doApp && <p className="texto-suave">Título, código, versão e datas vêm do documento emitido no app.</p>}
          <fieldset disabled={!editavel} className="sem-borda">
            <Campo rotulo="Título *">
              {(i) => <input id={i} className="input" required minLength={2} maxLength={255} value={f.titulo} disabled={doApp}
                onChange={muda("titulo")} />}
            </Campo>
            <div className="grade-3">
              <Campo rotulo="Código">{(i) => <input id={i} className="input" maxLength={60} value={f.codigo} disabled={doApp}
                placeholder="Ex.: POP.CME.001" onChange={muda("codigo")} />}</Campo>
              <Campo rotulo="Versão">{(i) => <input id={i} className="input" maxLength={10} value={f.versao} disabled={doApp}
                onChange={muda("versao")} />}</Campo>
              <Campo rotulo="Pasta">
                {(i) => (
                  <select id={i} className="input" value={f.pasta_id} onChange={muda("pasta_id")}>
                    <option value="">Sem pasta</option>
                    {pastas.data?.filter((p) => p.ativo || String(p.id) === f.pasta_id)
                      .map((p) => <option key={p.id} value={p.id}>{p.caminho}</option>)}
                  </select>
                )}
              </Campo>
            </div>
            <div className="grade-2">
              <Campo rotulo="Emissão">{(i) => <input id={i} className="input" type="date" value={f.emissao} disabled={doApp}
                onChange={muda("emissao")} />}</Campo>
              <Campo rotulo="Próxima revisão" dica="Vencida ou chegando, aparece nos alertas do acervo.">
                {(i) => <input id={i} className="input" type="date" value={f.validade} disabled={doApp} onChange={muda("validade")} />}
              </Campo>
              <Campo rotulo="Tipo">
                {(i) => <><input id={i} className="input" maxLength={60} list="tipos-ficha" value={f.tipo} onChange={muda("tipo")} />
                  <datalist id="tipos-ficha">{resumo.data?.tipos.map((t) => <option key={t} value={t} />)}</datalist></>}
              </Campo>
              <Campo rotulo="Setor">
                {(i) => <><input id={i} className="input" maxLength={80} list="setores-ficha" value={f.setor} onChange={muda("setor")} />
                  <datalist id="setores-ficha">{resumo.data?.setores.map((s) => <option key={s} value={s} />)}</datalist></>}
              </Campo>
            </div>
            <Campo rotulo="Observação">
              {(i) => <input id={i} className="input" maxLength={500} value={f.observacao} onChange={muda("observacao")} />}
            </Campo>
          </fieldset>
          {salvar.isError && <div className="alerta-erro" role="alert">{salvar.error.message}</div>}
          {editavel ? (
            <div className="acoes-form">
              <Botao type="submit" carregando={salvar.isPending}>
                <Save size={16} /> {a.conferido ? "Salvar" : "Salvar e marcar como conferido"}
              </Botao>
            </div>
          ) : <p className="texto-suave">Só quem enviou ou o administrador do módulo muda a ficha.</p>}
        </form>

        <aside className="acervo-lateral">
          {!doApp && a.construcao_motivo && (
            <section className={`cartao cartao-construcao construcao-${a.construido_id ? "feito" : a.construcao}`}>
              <h2 className="titulo-secao">No app</h2>
              {a.construido_id !== null ? (
                <p>
                  Construído: <Link className="link-forte" to={`/documentos/${a.construido_id}`}>{a.construido_titulo}</Link>.
                  Confira com este arquivo e emita: ele vira a versão nova, e este fica obsoleto.
                </p>
              ) : (
                <p>{a.construcao_motivo}.</p>
              )}
              {a.mesmo_que_id !== null && (
                <p><Link className="link" to={`/documentos/acervo/${a.mesmo_que_id}`}>Abrir o arquivo que é construído</Link></p>
              )}
              {podeConstruir && (
                <p className="texto-suave">
                  “Construir no app” lê o arquivo{a.ocr || !a.pesquisavel ? " (digitalizado: por OCR)" : ""} e cria o
                  rascunho da versão seguinte nesta mesma pasta, com as seções, as listas, as tabelas e as figuras.
                </p>
              )}
            </section>
          )}
          <section className="cartao">
            <h2 className="titulo-secao">Arquivo</h2>
            <dl className="dados-documento">
              <dt>Nome</dt><dd className="quebra">{a.nome_original ?? "—"}</dd>
              <dt>Tamanho</dt><dd>{doApp ? "PDF gerado pelo app" : tamanho(a.tamanho_bytes)}</dd>
              <dt>Busca</dt><dd>{a.ocr ? "Acha pelo texto lido por OCR (digitalizado: pode haver letras trocadas)"
                : a.pesquisavel ? "Acha pelo texto do arquivo" : "Sem texto (digitalizado): acha pelo título, código e pasta"}</dd>
              <dt>Enviado</dt><dd>{dataHora(a.criado_em)}{a.enviado_por_nome ? ` por ${a.enviado_por_nome}` : ""}</dd>
              {a.origem && <><dt>Importado de</dt><dd className="quebra">{a.origem}</dd></>}
            </dl>
          </section>
          <section className="cartao">
            <h2 className="titulo-secao">Versões</h2>
            <ul className="lista-versoes">
              {a.versoes.map((v) => (
                <li key={v.id} className={v.id === a.id ? "atual" : ""}>
                  {v.id === a.id ? <strong>Versão {v.versao ?? "—"}</strong>
                    : <Link className="link" to={`/documentos/acervo/${v.id}`}>Versão {v.versao ?? "—"}</Link>}
                  <span className="texto-suave"> · {v.emissao ? data(v.emissao) : "sem data"}</span>
                  <span className={`selo-doc selo-doc-${v.situacao === "VIGENTE" ? "NORMAL" : "NEUTRO"}`}>
                    {v.situacao === "VIGENTE" ? "Vigente" : "Obsoleta"}
                  </span>
                </li>
              ))}
            </ul>
            {editavel && a.situacao === "VIGENTE" && !doApp && (
              <p className="texto-suave">Revisou o documento? Use <strong>Versão nova</strong>: esta fica obsoleta e o histórico continua aqui.</p>
            )}
            {doApp && <p className="texto-suave">A versão nova de um documento emitido no app é feita no documento: “Fazer um novo a partir deste”.</p>}
          </section>
          {a.copias.length > 0 && (
            <section className="cartao">
              <h2 className="titulo-secao">O mesmo arquivo em outras pastas</h2>
              <ul className="lista-simples">
                {a.copias.map((c) => (
                  <li key={c.id}><Link className="link" to={`/documentos/acervo/${c.id}`}>{c.pasta_caminho ?? "Sem pasta"}</Link></li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>

      {versaoNova && <ModalVersaoNova a={a} aoFechar={() => setVersaoNova(false)}
        aoSalvar={(novo) => {
          atualizar(novo);
          setVersaoNova(false);
          avisar(`Versão ${novo.versao ?? "nova"} no acervo.`);
          navegar(`/documentos/acervo/${novo.id}`);
        }} />}
      {obsoletando && <ModalObsoleto a={a} aoFechar={() => setObsoletando(false)}
        aoSalvar={(novo) => { atualizar(novo); setObsoletando(false); avisar("Tornado obsoleto."); }} />}
    </>
  );
}

function proximaVersao(v: string | null): string {
  return v && /^\d+$/.test(v) ? String(Number(v) + 1).padStart(Math.max(2, v.length), "0") : "";
}

function ModalVersaoNova({ a, aoFechar, aoSalvar }: {
  a: ArquivoAcervoDetalhe; aoFechar: () => void; aoSalvar: (novo: ArquivoAcervoDetalhe) => void;
}) {
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [versao, setVersao] = useState(proximaVersao(a.versao));
  const [emissao, setEmissao] = useState(new Date().toISOString().slice(0, 10));
  const [validade, setValidade] = useState("");
  const [observacao, setObservacao] = useState("");
  const enviar = useMutation({
    mutationFn: () => novaVersaoAcervo(a.id, arquivo!, { versao, emissao, validade, observacao }),
    onSuccess: aoSalvar,
  });
  return (
    <Modal titulo={`Versão nova de ${a.titulo}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); if (arquivo) enviar.mutate(); }}>
        <p className="texto-suave">
          A versão {a.versao ?? "atual"} fica obsoleta (continua consultável) e a nova passa a valer, com o mesmo código,
          título e pasta.
        </p>
        <Campo rotulo="Arquivo da versão nova *">
          {(i) => <input id={i} className="input" type="file" required onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} />}
        </Campo>
        <div className="grade-3">
          <Campo rotulo="Versão">{(i) => <input id={i} className="input" maxLength={10} value={versao} onChange={(e) => setVersao(e.target.value)} />}</Campo>
          <Campo rotulo="Emissão">{(i) => <input id={i} className="input" type="date" value={emissao} onChange={(e) => setEmissao(e.target.value)} />}</Campo>
          <Campo rotulo="Próxima revisão" dica="Vazio: o mesmo intervalo da versão anterior.">
            {(i) => <input id={i} className="input" type="date" value={validade} onChange={(e) => setValidade(e.target.value)} />}
          </Campo>
        </div>
        <Campo rotulo="Observação" dica="Ex.: o que mudou nesta versão.">
          {(i) => <input id={i} className="input" maxLength={500} value={observacao} onChange={(e) => setObservacao(e.target.value)} />}
        </Campo>
        {enviar.isError && <div className="alerta-erro" role="alert">{enviar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={enviar.isPending} disabled={!arquivo}>Pôr a versão nova</Botao>
        </div>
      </form>
    </Modal>
  );
}

function ModalObsoleto({ a, aoFechar, aoSalvar }: {
  a: ArquivoAcervoDetalhe; aoFechar: () => void; aoSalvar: (novo: ArquivoAcervoDetalhe) => void;
}) {
  const [motivo, setMotivo] = useState("");
  const enviar = useMutation({ mutationFn: () => tornarObsoleto(a.id, motivo.trim()), onSuccess: aoSalvar });
  return (
    <Modal titulo={`Tornar obsoleto: ${a.titulo}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); enviar.mutate(); }}>
        <p className="texto-suave">Sai da lista mestra e dos alertas de revisão, mas continua no acervo para consulta.</p>
        <Campo rotulo="Motivo">
          {(i) => <input id={i} className="input" maxLength={500} value={motivo} placeholder="Ex.: substituído pelo protocolo novo"
            onChange={(e) => setMotivo(e.target.value)} />}
        </Campo>
        {enviar.isError && <div className="alerta-erro" role="alert">{enviar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={enviar.isPending}><Ban size={16} /> Tornar obsoleto</Botao>
        </div>
      </form>
    </Modal>
  );
}
