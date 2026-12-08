import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, BadgeCheck, Ban, CircleCheckBig, Copy, Download, ExternalLink, FileCheck2, Hourglass, ImagePlus, RefreshCw,
  RotateCcw, Signature, Trash2, Upload, X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  assinarDocumento, cancelarDocumento, concluirDocumento, descartarDocumento, duplicarDocumento, emitirDocumento,
  enviarAssinado, enviarImagemDocumento, listarAssinantes, listarTipos, obterDocumento, pdfAssinado, pdfDocumento,
  reabrirDocumento, salvarDocumento,
} from "../../api/endpoints";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal } from "../../components/ui";
import type {
  AprovadorDocumento, CamposDocumento, ControleDocumento, Destinatario, Documento as Doc, FormaAssinatura,
  PapelAssinatura,
} from "../../types";
import { salvarArquivo } from "../../utils/arquivo";
import { data, dataHora, ROTULO_DESTINATARIO } from "../../utils/formato";
import { abrirEmNovaAba, CartaoOrganizacao, ROTULO_FORMA, SeloEtapa, URL_ASSINADOR, URL_VALIDADOR } from "./comum";

const CAMPOS: (keyof CamposDocumento)[] = [
  "assunto", "vocativo", "corpo", "fecho", "dest_tratamento", "dest_nome", "dest_cargo", "dest_endereco", "de", "para",
  "registrar_no_planner", "oficio_tipo", "destinatario_tipo", "destinatario_setor", "elaborador_cargo", "elaborador_ident", "validador_id",
  "validador_nome", "validador_cargo", "validador_ident", "forma_assinatura", "controle", "aprovadores",
];

function camposDe(d: Doc): CamposDocumento {
  return Object.fromEntries(CAMPOS.map((c) => [c, d[c]])) as unknown as CamposDocumento;
}

function nomeArquivo(d: Doc) {
  const base = d.titulo.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return `${base.replace(/^-|-$/g, "")}${d.numero_formatado ? "" : `-${d.id}`}.pdf`;
}

/** Prévia do PDF (o mesmo arquivo que sai para impressão), num quadro ao lado. */
function PreviaPdf({ doc, versao }: { doc: Doc; versao: number }) {
  const [url, setUrl] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  useEffect(() => {
    let ativo = true;
    let criada: string | null = null;
    pdfDocumento(doc.id)
      .then((blob) => {
        if (!ativo) return;
        criada = URL.createObjectURL(blob);
        setUrl(criada);
        setErro(null);
      })
      .catch((e: Error) => ativo && setErro(e.message));
    return () => {
      ativo = false;
      if (criada) setTimeout(() => URL.revokeObjectURL(criada!), 1000);
    };
  }, [doc.id, versao]);
  if (erro) return <div className="alerta-erro">{erro}</div>;
  if (!url) return <Carregando texto="Montando o PDF…" />;
  return <iframe className="previa-pdf" src={`${url}#view=FitH&toolbar=0`} title={`Prévia do ${doc.titulo}`} />;
}

export function Documento() {
  const id = Number(useParams().id);
  const consulta = useQuery({ queryKey: ["documento", id], queryFn: () => obterDocumento(id) });
  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) return <ErroBox erro={consulta.error} />;
  return consulta.data.pode_editar ? <Editor doc={consulta.data} /> : <Visao doc={consulta.data} />;
}

// ---------- rascunho ----------

/** Documento controlado: código, versão, próxima revisão e o que muda nesta versão (vai para o histórico). */
function CartaoControle({ controle, aoMudar, meses, capa }: {
  controle: ControleDocumento; aoMudar: (c: ControleDocumento) => void; meses: number; capa: boolean;
}) {
  const muda = <K extends keyof ControleDocumento>(campo: K) => (valor: ControleDocumento[K]) =>
    aoMudar({ ...controle, [campo]: valor });
  return (
    <section className="cartao">
      <h2 className="titulo-secao">Controle do documento</h2>
      <p className="texto-suave">
        Sai no cabeçalho de todas as páginas e na lista mestra. Emitido, o documento entra no acervo como a versão
        vigente deste código, e a versão anterior fica obsoleta.
      </p>
      <div className="grade-3">
        <Campo rotulo="Código *" dica="Conforme a Norma Zero. Ex.: POP.CME.001">
          {(i) => <input id={i} className="input" maxLength={60} value={controle.codigo}
            onChange={(e) => muda("codigo")(e.target.value.toUpperCase())} />}
        </Campo>
        <Campo rotulo="Versão *">
          {(i) => <input id={i} className="input" maxLength={10} value={controle.versao}
            onChange={(e) => muda("versao")(e.target.value)} />}
        </Campo>
        <Campo rotulo="Próxima revisão *" dica={`Sugerida: a emissão + ${meses} meses.`}>
          {(i) => <input id={i} className="input" type="date" value={controle.validade ?? ""}
            onChange={(e) => muda("validade")(e.target.value || null)} />}
        </Campo>
      </div>
      <div className="grade-2">
        <Campo rotulo="Distribuído para" dica="Setor ou unidade (sai na capa).">
          {(i) => <input id={i} className="input" maxLength={160} value={controle.distribuido_para}
            onChange={(e) => muda("distribuido_para")(e.target.value)} />}
        </Campo>
        <Campo rotulo="Item alterado" dica="Na versão nova: o que foi mexido (ex.: item 5).">
          {(i) => <input id={i} className="input" maxLength={160} value={controle.item_alterado}
            onChange={(e) => muda("item_alterado")(e.target.value)} />}
        </Campo>
      </div>
      <Campo rotulo="O que muda nesta versão *" dica="Vai para o histórico de revisões. Na primeira: “Elaboração do documento.”">
        {(i) => <input id={i} className="input" maxLength={500} value={controle.alteracao}
          onChange={(e) => muda("alteracao")(e.target.value)} />}
      </Campo>
      {capa && (
        <Campo rotulo="Aprovação (texto)"
          dica="Só para quem não assina no app: um por linha, “Nome | Cargo”. Com diretores na Aprovação da Direção (abaixo), a capa mostra eles. Vazio: os do modelo.">
          {(i) => <textarea id={i} className="input" rows={3} maxLength={2000} value={controle.aprovadores ?? ""}
            placeholder="Nome do diretor | Diretor Geral" onChange={(e) => muda("aprovadores")(e.target.value)} />}
        </Campo>
      )}
      <label className="checkbox">
        <input type="checkbox" checked={Boolean(controle.paisagem)} onChange={(e) => muda("paisagem")(e.target.checked)} />
        Página deitada (para tabela larga: matriz, planilha, SIPOC)
      </label>
      {controle.historico.length > 0 && (
        <>
          <h3 className="subtitulo-secao">Versões anteriores</h3>
          <ul className="lista-simples">
            {controle.historico.map((h, n) => (
              <li key={n}>
                <strong>Versão {h.versao || "—"}</strong> · {h.data ? data(h.data) : "—"} · {h.revisor || "—"}
                {h.descricao && <small className="celula-sub">{h.descricao}</small>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Editor({ doc }: { doc: Doc }) {
  const qc = useQueryClient();
  const avisar = useToast();
  const navegar = useNavigate();
  const estrutura = doc.modelo.estrutura;
  const externo = estrutura === "EXTERNO";
  const controlado = estrutura === "CONTROLADO";
  const [f, setF] = useState<CamposDocumento>(() => camposDe(doc));
  const salvo = useRef(JSON.stringify(camposDe(doc)));
  const [versaoPrevia, setVersaoPrevia] = useState(0);
  const [emitindo, setEmitindo] = useState(false);
  const [descartando, setDescartando] = useState(false);
  const tipos = useQuery({ queryKey: ["tipos"], queryFn: listarTipos, enabled: doc.integra_planner && doc.usa_planner });
  const assinantes = useQuery({ queryKey: ["assinantes", "validador"], queryFn: () => listarAssinantes() });
  // a Aprovação da Direção (2.9: todo documento, um ou mais diretores, que assinam por último)
  const diretores = useQuery({ queryKey: ["assinantes", "aprovador"], queryFn: () => listarAssinantes("aprovador") });

  const salvar = useMutation({
    mutationFn: (dados: CamposDocumento) => {
      // só o que mudou desde o último salvamento
      const antes = JSON.parse(salvo.current) as CamposDocumento;
      const mudou = Object.fromEntries(CAMPOS.filter((c) => JSON.stringify(antes[c]) !== JSON.stringify(dados[c]))
        .map((c) => [c, dados[c]]));
      return salvarDocumento(doc.id, mudou);
    },
    onSuccess: (novo, enviado) => {
      // compara com o que foi enviado (o servidor guarda texto vazio como nulo; assim não fica salvando em laço)
      const antes = JSON.parse(salvo.current) as CamposDocumento;
      // trocou a pessoa do "De acordo" ou da Direção: o servidor completa cargo e ID com o cadastro dela
      const sinc: Partial<CamposDocumento> = {
        ...(antes.validador_id !== enviado.validador_id
          ? { validador_id: novo.validador_id, validador_nome: novo.validador_nome,
              validador_cargo: novo.validador_cargo, validador_ident: novo.validador_ident }
          : {}),
        ...(JSON.stringify(antes.aprovadores) !== JSON.stringify(enviado.aprovadores)
          ? { aprovadores: novo.aprovadores }
          : {}),
      };
      salvo.current = JSON.stringify({ ...enviado, ...sinc });
      if (Object.keys(sinc).length) setF((a) => ({ ...a, ...sinc }));
      qc.setQueryData(["documento", doc.id], novo);
    },
    onError: (e) => avisar(e.message, "erro"),
  });
  const pendente = JSON.stringify(f) !== salvo.current;

  // salva sozinho um pouco depois da última alteração
  useEffect(() => {
    if (!pendente) return;
    const t = setTimeout(() => salvar.mutate(f), 900);
    return () => clearTimeout(t);
  }, [f]); // eslint-disable-line react-hooks/exhaustive-deps

  const salvarAgora = useCallback(async () => {
    if (JSON.stringify(f) !== salvo.current) await salvar.mutateAsync(f);
  }, [f, salvar]);

  const atual = (qc.getQueryData(["documento", doc.id]) as Doc | undefined) ?? doc;
  const pendencias = atual.pendencias;
  const muda = <K extends keyof CamposDocumento>(campo: K) => (valor: CamposDocumento[K]) =>
    setF((a) => ({ ...a, [campo]: valor }));

  async function atualizarPrevia() {
    await salvarAgora();
    setVersaoPrevia((v) => v + 1);
  }

  const escolhaDeAcordo = f.validador_id ? String(f.validador_id) : f.validador_nome !== null ? "outra" : "";
  const diretoresLivres = diretores.data?.filter((p) => !f.aprovadores.some((a) => a.usuario_id === p.id)) ?? [];
  const mudaDiretor = (n: number, valor: Partial<AprovadorDocumento>) =>
    muda("aprovadores")(f.aprovadores.map((a, k) => (k === n ? { ...a, ...valor } : a)));
  const acimaDeMim = assinantes.data?.filter((p) => p.acima) ?? [];
  const outrasPessoas = assinantes.data?.filter((p) => !p.acima) ?? [];

  // imagem no texto: enviada e posta como "[imagem N]" numa linha própria, onde está o cursor
  const texto = useRef<HTMLTextAreaElement>(null);
  const [enviandoImagem, setEnviandoImagem] = useState(false);
  async function inserirImagem(arquivo: File) {
    setEnviandoImagem(true);
    try {
      const { linha } = await enviarImagemDocumento(arquivo);
      const pos = texto.current?.selectionStart ?? f.corpo.length;
      const antes = f.corpo.slice(0, pos);
      const depois = f.corpo.slice(pos);
      const corpo = `${antes}${antes && !antes.endsWith("\n") ? "\n" : ""}${linha}${depois.startsWith("\n") || !depois ? "" : "\n"}${depois}`;
      muda("corpo")(corpo);
      avisar("Imagem inserida no texto.");
    } catch (e) {
      avisar((e as Error).message, "erro");
    } finally {
      setEnviandoImagem(false);
    }
  }

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to="/documentos" className="voltar"><ArrowLeft size={16} /> Documentos</Link>
          <h1>{doc.tipo_nome} <SeloEtapa etapa="RASCUNHO" /></h1>
          <p className="texto-suave" aria-live="polite">
            {salvar.isPending ? "Salvando…" : pendente ? "Alterações ainda não salvas" : `Rascunho salvo · ${dataHora(atual.atualizado_em)}`}
            {" · "}O número e a data saem na emissão.
          </p>
        </div>
        <div className="grupo">
          <button className="btn btn-fantasma btn-perigo" onClick={() => setDescartando(true)}><Trash2 size={16} /> Descartar</button>
          <Botao className="btn btn-secundario" onClick={() => atualizarPrevia()}><RefreshCw size={16} /> Atualizar prévia</Botao>
          <Botao disabled={pendencias.length > 0 && !pendente} onClick={async () => { await salvarAgora(); setEmitindo(true); }}>
            <FileCheck2 size={18} /> Emitir
          </Botao>
        </div>
      </header>

      <div className="documento-grade">
        <form className="formulario documento-form" onSubmit={(e: FormEvent) => { e.preventDefault(); salvarAgora(); }}>
          {externo && (
            <section className="cartao">
              <h2 className="titulo-secao">Destinatário</h2>
              <div className="grade-2">
                <Campo rotulo="Tratamento">
                  {(i) => <input id={i} className="input" maxLength={60} value={f.dest_tratamento ?? ""}
                    placeholder="A/C sr. (sra.)" onChange={(e) => muda("dest_tratamento")(e.target.value)} />}
                </Campo>
                <Campo rotulo="Nome *">
                  {(i) => <input id={i} className="input" maxLength={160} value={f.dest_nome ?? ""}
                    onChange={(e) => muda("dest_nome")(e.target.value)} />}
                </Campo>
                <Campo rotulo="Cargo ou função">
                  {(i) => <input id={i} className="input" maxLength={160} value={f.dest_cargo ?? ""}
                    onChange={(e) => muda("dest_cargo")(e.target.value)} />}
                </Campo>
                <Campo rotulo="Órgão ou empresa e endereço">
                  {(i) => <input id={i} className="input" maxLength={300} value={f.dest_endereco ?? ""}
                    onChange={(e) => muda("dest_endereco")(e.target.value)} />}
                </Campo>
              </div>
              {doc.integra_planner && (<>
              <h3 className="subtitulo-secao">Integração com o módulo Ofícios</h3>
              <label className="checkbox">
                <input type="checkbox" checked={f.registrar_no_planner} disabled={!doc.usa_planner}
                  onChange={(e) => muda("registrar_no_planner")(e.target.checked)} />
                Registrar no módulo Ofícios ao emitir
              </label>
              <p className="texto-suave">
                {!doc.usa_planner
                  ? "Você não usa o módulo Ofícios. Para registrar os ofícios lá, peça o acesso a um administrador."
                  : f.registrar_no_planner
                    ? "Na emissão o ofício entra nos Ofícios com o mesmo número, e os prazos de resposta começam a contar."
                    : "O ofício sai só como documento, sem acompanhamento de prazo nos Ofícios."}
              </p>
              {f.registrar_no_planner && doc.usa_planner && <div className="grade-3">
                <Campo rotulo="Tipo de ofício *">
                  {(i) => (
                    <select id={i} className="input" value={f.oficio_tipo ?? ""} onChange={(e) => muda("oficio_tipo")(e.target.value || null)}>
                      <option value="">Escolha…</option>
                      {tipos.data?.filter((t) => t.ativo || t.codigo === f.oficio_tipo).map((t) => <option key={t.codigo} value={t.codigo}>{t.nome}</option>)}
                    </select>
                  )}
                </Campo>
                <Campo rotulo="Destinatário nos Ofícios">
                  {(i) => (
                    <select id={i} className="input" value={f.destinatario_tipo ?? ""}
                      onChange={(e) => setF((a) => ({ ...a, destinatario_tipo: (e.target.value || null) as Destinatario | null,
                        destinatario_setor: e.target.value ? a.destinatario_setor : null }))}>
                      <option value="">Não informar</option>
                      {(Object.keys(ROTULO_DESTINATARIO) as Destinatario[]).map((d) => <option key={d} value={d}>{ROTULO_DESTINATARIO[d]}</option>)}
                    </select>
                  )}
                </Campo>
                {f.destinatario_tipo && (
                  <Campo rotulo={f.destinatario_tipo === "OUTROS" ? "Destino *" : "Setor *"}>
                    {(i) => <input id={i} className="input" maxLength={120} value={f.destinatario_setor ?? ""}
                      onChange={(e) => muda("destinatario_setor")(e.target.value)} />}
                  </Campo>
                )}
              </div>}
              </>)}
            </section>
          )}
          {estrutura === "INTERNO" && (
            <section className="cartao">
              <h2 className="titulo-secao">Setores</h2>
              <div className="grade-2">
                <Campo rotulo="De *">
                  {(i) => <input id={i} className="input" maxLength={160} value={f.de ?? ""} placeholder="Setor de quem envia"
                    onChange={(e) => muda("de")(e.target.value)} />}
                </Campo>
                <Campo rotulo="Para *">
                  {(i) => <input id={i} className="input" maxLength={160} value={f.para ?? ""} placeholder="Setor de destino"
                    onChange={(e) => muda("para")(e.target.value)} />}
                </Campo>
              </div>
            </section>
          )}

          {doc.acervo_origem_id && (
            <div className={doc.acervo_origem_ocr ? "alerta-erro" : "alerta-info"} role="status">
              <span>
                Construído a partir do arquivo <strong className="quebra">{doc.acervo_origem_nome}</strong> do acervo
                (<Link className="link" to={`/documentos/acervo/${doc.acervo_origem_id}`}>abrir o original</Link>).
                {doc.acervo_origem_ocr
                  ? " O texto foi lido por OCR de um digitalizado: confira palavra por palavra (letras trocadas, tabelas e figuras)."
                  : " Confira o texto, as tabelas e as figuras com o original."}
                {" "}Emitido, este documento vira a versão nova, e o arquivo fica obsoleto.
              </span>
            </div>
          )}
          {controlado && f.controle && (
            <CartaoControle controle={f.controle} aoMudar={(c) => setF((a) => ({ ...a, controle: c }))}
              meses={doc.modelo.validade_meses} capa={doc.modelo.capa !== false} />
          )}

          <section className="cartao">
            <h2 className="titulo-secao">Texto</h2>
            <Campo rotulo={controlado ? "Título do documento *" : "Assunto *"} dica={controlado
              ? "Sai na capa e no cabeçalho de controle de todas as páginas."
              : !doc.modelo.mostrar_assunto
                ? "Este modelo não imprime o assunto: ele serve para achar o documento nas listas."
                : externo ? "Sai em negrito, depois de “Assunto:”." : undefined}>
              {(i) => <input id={i} className="input" maxLength={300} value={f.assunto} onChange={(e) => muda("assunto")(e.target.value)} />}
            </Campo>
            {!controlado && (
              <Campo rotulo="Vocativo">
                {(i) => <input id={i} className="input" maxLength={160} value={f.vocativo} onChange={(e) => muda("vocativo")(e.target.value)} />}
              </Campo>
            )}
            <Campo rotulo="Corpo do texto *"
              dica={controlado
                ? `Uma linha que começa com “# ” abre uma seção (${doc.modelo.capa !== false ? "numerada: 1 OBJETIVO, 2 RESPONSÁVEIS…, e no sumário; Referências, Anexos e Siglas saem sem número" : "em negrito"}) e “## ”, uma subseção (2.1). “- ” é item de lista (“  - ”, com dois espaços, o subitem) e “1. ” ou “a) ”, passo numerado. As linhas seguidas que começam com “|” são uma tabela (“| A | B |”; a linha “|---|---|” separa o cabeçalho; a célula “<” junta com a da esquerda e “^” com a de cima). “[imagem 12]” mostra a imagem 12, e **palavra** sai em negrito. ${doc.modelo.capa !== false ? "A capa, o sumário e o histórico de revisões são montados sozinhos." : "O cabeçalho de controle e o título são montados sozinhos."}`
                : `Cada linha vira um parágrafo, em Times New Roman 12, justificado, com recuo de ${doc.modelo.recuo_cm.toLocaleString("pt-BR")} cm. Uma linha que começa com “# ” vira título de seção, e com “- ”, item de lista. Linguagem direta, frases curtas, sem negrito, sublinhado ou exclamação.`}>
              {(i) => <textarea id={i} ref={texto} className="input texto-documento" rows={controlado ? 18 : 12}
                maxLength={controlado ? 400000 : 30000} value={f.corpo} onChange={(e) => muda("corpo")(e.target.value)} />}
            </Campo>
            {controlado && (
              <div className="grupo">
                <label className="btn btn-fantasma btn-pequeno">
                  <ImagePlus size={15} /> {enviandoImagem ? "Enviando a imagem…" : "Inserir imagem"}
                  <input type="file" accept="image/png,image/jpeg" hidden disabled={enviandoImagem}
                    onChange={(e) => { const a = e.target.files?.[0]; e.target.value = ""; if (a) inserirImagem(a); }} />
                </label>
                <span className="texto-suave">A imagem entra onde está o cursor, numa linha própria.</span>
              </div>
            )}
            {!controlado && (
              <Campo rotulo="Fecho">
                {(i) => <input id={i} className="input" maxLength={120} value={f.fecho} onChange={(e) => muda("fecho")(e.target.value)} />}
              </Campo>
            )}
          </section>

          <section className="cartao">
            <h2 className="titulo-secao">Assinaturas</h2>
            <div className="opcoes-forma" role="radiogroup" aria-label="Assinatura eletrônica">
              {(["APP", "GOVBR"] as FormaAssinatura[]).map((forma) => (
                <label key={forma} className={`opcao-forma ${f.forma_assinatura === forma ? "ativa" : ""}`}>
                  <input type="radio" name="forma-assinatura" checked={f.forma_assinatura === forma}
                    onChange={() => muda("forma_assinatura")(forma)} />
                  <span>
                    <strong>{ROTULO_FORMA[forma]}</strong>
                    <small className="texto-suave">{forma === "GOVBR"
                      ? "Com o certificado do governo (conta prata ou ouro): vale fora da unidade e se confere em validar.iti.gov.br."
                      : "Confirmando a senha do app: para o uso interno."}</small>
                  </span>
                </label>
              ))}
            </div>
            <p className="texto-suave">
              {f.forma_assinatura === "GOVBR"
                ? "O PDF sai com o espaço para assinar à mão. Para assinar pela internet, depois de emitir, cada pessoa assina o PDF no portal GOV.BR (conta prata ou ouro) e envia o arquivo de volta aqui. Use uma forma só: à mão ou GOV.BR."
                : "O PDF sai com o espaço para assinar à mão. Depois de emitido, cada pessoa também pode assinar aqui no app, com a senha: a assinatura eletrônica aparece no lugar da assinatura à mão."}
            </p>
            <h3 className="subtitulo-secao">Quem elaborou</h3>
            <div className="grade-3">
              <Campo rotulo="Nome">{(i) => <input id={i} className="input" value={atual.elaborador_nome} readOnly disabled />}</Campo>
              <Campo rotulo="Cargo *">
                {(i) => <input id={i} className="input" maxLength={120} value={f.elaborador_cargo ?? ""}
                  onChange={(e) => muda("elaborador_cargo")(e.target.value)} />}
              </Campo>
              <Campo rotulo={doc.modelo.rotulo_ident || "Matrícula"}>
                {(i) => <input id={i} className="input" maxLength={30} value={f.elaborador_ident ?? ""}
                  onChange={(e) => muda("elaborador_ident")(e.target.value)} />}
              </Campo>
            </div>
            <h3 className="subtitulo-secao">{controlado ? "Revisão" : "De acordo"}</h3>
            {!controlado && atual.de_acordo_obrigatorio && (
              <p className="texto-suave">
                Obrigatório: o “De acordo” é de quem está acima de você no setor (o chefe imediato aparece primeiro).
              </p>
            )}
            <Campo rotulo={controlado ? "Quem revisa (sai na capa e no histórico)" : atual.de_acordo_obrigatorio ? "Quem valida *" : "Quem valida"}>
              {(i) => (
                <select id={i} className="input" value={escolhaDeAcordo} onChange={(e) => {
                  const v = e.target.value;
                  if (!v) setF((a) => ({ ...a, validador_id: null, validador_nome: null, validador_cargo: null, validador_ident: null }));
                  else if (v === "outra") setF((a) => ({ ...a, validador_id: null, validador_nome: "", validador_cargo: null, validador_ident: null }));
                  else {
                    const p = assinantes.data?.find((x) => x.id === Number(v));
                    setF((a) => ({ ...a, validador_id: Number(v), validador_nome: p?.nome ?? a.validador_nome,
                      validador_cargo: p?.cargo ?? null, validador_ident: p?.matricula ?? null }));
                  }
                }}>
                  <option value="">{controlado ? "Sem revisão" : "Sem “De acordo”"}</option>
                  {acimaDeMim.length > 0 && (
                    <optgroup label="Acima de você no setor">
                      {acimaDeMim.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.nome}{p.cargo ? ` · ${p.cargo}` : ""}{p.sugerido ? " (chefe imediato)" : ""}
                        </option>
                      ))}
                    </optgroup>
                  )}
                  {outrasPessoas.length > 0 && (acimaDeMim.length > 0 ? (
                    <optgroup label="Outras pessoas">
                      {outrasPessoas.map((p) => <option key={p.id} value={p.id}>{p.nome}{p.cargo ? ` · ${p.cargo}` : ""}</option>)}
                    </optgroup>
                  ) : outrasPessoas.map((p) => <option key={p.id} value={p.id}>{p.nome}{p.cargo ? ` · ${p.cargo}` : ""}</option>))}
                  <option value="outra">
                    {f.forma_assinatura === "GOVBR" ? "Outra pessoa (GOV.BR ou à mão)" : "Outra pessoa (só assinatura à mão)"}
                  </option>
                </select>
              )}
            </Campo>
            {escolhaDeAcordo && (
              <div className="grade-3">
                <Campo rotulo="Nome *">
                  {(i) => <input id={i} className="input" maxLength={120} value={f.validador_nome ?? ""}
                    onChange={(e) => muda("validador_nome")(e.target.value)} />}
                </Campo>
                <Campo rotulo="Cargo *">
                  {(i) => <input id={i} className="input" maxLength={120} value={f.validador_cargo ?? ""}
                    onChange={(e) => muda("validador_cargo")(e.target.value)} />}
                </Campo>
                <Campo rotulo={doc.modelo.rotulo_ident || "Matrícula"}>
                  {(i) => <input id={i} className="input" maxLength={30} value={f.validador_ident ?? ""}
                    onChange={(e) => muda("validador_ident")(e.target.value)} />}
                </Campo>
              </div>
            )}
            {((diretores.data?.length ?? 0) > 0 || f.aprovadores.length > 0) && (
              <>
                <h3 className="subtitulo-secao">Aprovação da Direção</h3>
                <p className="texto-suave">
                  {atual.diretor_obrigatorio
                    ? "Obrigatória: um ou mais diretores aprovam o documento e assinam por último, depois de quem elaborou e do “De acordo”."
                    : "Dispensada: não há outro diretor no módulo Documentos."}
                </p>
                {f.aprovadores.map((a, n) => (
                  <div className="grade-3 linha-diretor" key={a.usuario_id ?? n}>
                    <Campo rotulo={n === 0 ? "Diretor" : `Diretor ${n + 1}`}>
                      {(i) => <input id={i} className="input" value={a.nome} readOnly disabled />}
                    </Campo>
                    <Campo rotulo="Cargo *">
                      {(i) => <input id={i} className="input" maxLength={120} value={a.cargo ?? ""}
                        onChange={(e) => mudaDiretor(n, { cargo: e.target.value })} />}
                    </Campo>
                    <div className="campo-com-acao">
                      <Campo rotulo={doc.modelo.rotulo_ident || "Matrícula"}>
                        {(i) => <input id={i} className="input" maxLength={30} value={a.ident ?? ""}
                          onChange={(e) => mudaDiretor(n, { ident: e.target.value })} />}
                      </Campo>
                      <button type="button" className="btn-icone" title={`Tirar ${a.nome}`} aria-label={`Tirar ${a.nome}`}
                        onClick={() => muda("aprovadores")(f.aprovadores.filter((_, k) => k !== n))}>
                        <X size={16} />
                      </button>
                    </div>
                  </div>
                ))}
                {diretoresLivres.length > 0 && f.aprovadores.length < 9 && (
                  <Campo rotulo={f.aprovadores.length ? "Acrescentar outro diretor" : atual.diretor_obrigatorio ? "Diretor *" : "Diretor"}>
                    {(i) => (
                      <select id={i} className="input" value="" onChange={(e) => {
                        const p = diretoresLivres.find((x) => x.id === Number(e.target.value));
                        if (p) muda("aprovadores")([...f.aprovadores,
                          { usuario_id: p.id, nome: p.nome, cargo: p.cargo ?? null, ident: p.matricula ?? null }]);
                      }}>
                        <option value="">{f.aprovadores.length ? "Escolha para acrescentar" : "Escolha o diretor"}</option>
                        {diretoresLivres.map((p) => <option key={p.id} value={p.id}>{p.nome}{p.cargo ? ` · ${p.cargo}` : ""}</option>)}
                      </select>
                    )}
                  </Campo>
                )}
              </>
            )}
          </section>

          <CartaoOrganizacao doc={atual} aoMudar={(d) => qc.setQueryData(["documento", d.id], d)} />

          {pendencias.length > 0 && !pendente && (
            <div className="alerta-info" role="status">Para emitir, falta preencher {pendencias.join(", ")}.</div>
          )}
        </form>

        <aside className="cartao documento-previa">
          <div className="grupo documento-previa-topo">
            <strong>Prévia</strong>
            <button className="btn btn-fantasma btn-pequeno" onClick={() => abrirEmNovaAba(() => pdfDocumento(doc.id)).catch((e) => avisar(e.message, "erro"))}>
              <ExternalLink size={15} /> Abrir
            </button>
          </div>
          <PreviaPdf doc={doc} versao={versaoPrevia} />
        </aside>
      </div>

      {emitindo && (
        <ModalEmitir doc={atual} aoFechar={() => setEmitindo(false)} aoEmitir={(d) => {
          qc.setQueryData(["documento", d.id], d);
          qc.invalidateQueries({ queryKey: ["documentos"] });
          qc.invalidateQueries({ queryKey: ["oficios"] });
          avisar(`${d.titulo} emitido.`);
        }} />
      )}
      {descartando && (
        <Modal titulo="Descartar o rascunho" aoFechar={() => setDescartando(false)}>
          <p>O rascunho será apagado. Como ele ainda não tem número, nenhuma numeração fica para trás.</p>
          <div className="acoes-form">
            <button className="btn btn-secundario" onClick={() => setDescartando(false)}>Voltar</button>
            <Botao className="btn btn-perigo" onClick={async () => {
              try {
                await descartarDocumento(doc.id);
                qc.invalidateQueries({ queryKey: ["documentos"] });
                navegar("/documentos");
              } catch (e) { avisar((e as Error).message, "erro"); }
            }}>Descartar</Botao>
          </div>
        </Modal>
      )}
    </>
  );
}

function ModalEmitir({ doc, aoFechar, aoEmitir }: { doc: Doc; aoFechar: () => void; aoEmitir: (d: Doc) => void }) {
  const emitir = useMutation({ mutationFn: () => emitirDocumento(doc.id), onSuccess: (d) => { aoEmitir(d); aoFechar(); } });
  return (
    <Modal titulo={`Emitir: ${doc.tipo_nome}`} aoFechar={aoFechar}>
      {doc.pendencias.length > 0 ? (
        <div className="alerta-info">Para emitir, falta preencher {doc.pendencias.join(", ")}.</div>
      ) : (
        <ul className="lista-explicacao">
          <li>Recebe o próximo número da sua sequência e a data de hoje.</li>
          <li>O texto fica travado. Para corrigir depois, cancele e faça um novo a partir dele.</li>
          <li>Ganha um código de verificação e um QR code no rodapé.</li>
          {doc.forma_assinatura === "GOVBR" && <li>O PDF fica guardado e pronto para ser assinado no GOV.BR.</li>}
          {doc.integra_planner && doc.registrar_no_planner && <li>Entra no módulo Ofícios como pendente de resposta, com o PDF ligado a ele.</li>}
        </ul>
      )}
      {emitir.isError && <div className="alerta-erro">{emitir.error.message}</div>}
      <div className="acoes-form">
        <button className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
        <Botao carregando={emitir.isPending} disabled={doc.pendencias.length > 0} onClick={() => emitir.mutate()}>
          <FileCheck2 size={16} /> Emitir agora
        </Botao>
      </div>
    </Modal>
  );
}

// ---------- emitido, cancelado ou rascunho de outra pessoa ----------

const ROTULO_PAPEL: Record<PapelAssinatura, string> = {
  ELABORADOR: "Quem elaborou", VALIDADOR: "De acordo", APROVADOR: "Aprovação da Direção",
};

function Visao({ doc }: { doc: Doc }) {
  const usaPlanner = useAuth().modulos.includes("OFICIOS");
  const qc = useQueryClient();
  const avisar = useToast();
  const navegar = useNavigate();
  const [assinando, setAssinando] = useState(false);
  const [cancelando, setCancelando] = useState(false);
  const atualizar = (d: Doc) => {
    qc.setQueryData(["documento", d.id], d);
    qc.invalidateQueries({ queryKey: ["documentos"] });
    qc.invalidateQueries({ queryKey: ["documentos-resumo"] });
  };
  const baixar = useMutation({
    mutationFn: () => pdfDocumento(doc.id),
    onSuccess: (blob) => salvarArquivo(blob, nomeArquivo(doc)),
    onError: (e) => avisar(e.message, "erro"),
  });
  const duplicar = useMutation({
    mutationFn: () => duplicarDocumento(doc.id),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ["documentos"] }); navegar(`/documentos/${d.id}`); },
    onError: (e) => avisar(e.message, "erro"),
  });
  const concluir = useMutation({
    mutationFn: () => concluirDocumento(doc.id),
    onSuccess: (d) => { atualizar(d); avisar(`${d.titulo} concluído.`); },
    onError: (e) => avisar(e.message, "erro"),
  });
  const reabrir = useMutation({
    mutationFn: () => reabrirDocumento(doc.id),
    onSuccess: (d) => { atualizar(d); avisar(`${d.titulo} reaberto.`); },
    onError: (e) => avisar(e.message, "erro"),
  });
  // na Direção, uma assinatura por diretor
  const chave = (papel: PapelAssinatura, usuarioId: number | null) => (papel === "APROVADOR" ? `${papel}-${usuarioId}` : papel);
  const feitas = new Map(doc.assinaturas.map((a) => [chave(a.papel, a.usuario_id), a]));
  const blocos: { papel: PapelAssinatura; nome: string; cargo: string | null; chave: string }[] = [
    { papel: "ELABORADOR", nome: doc.elaborador_nome, cargo: doc.elaborador_cargo, chave: "ELABORADOR" },
    ...(doc.validador_nome
      ? [{ papel: "VALIDADOR" as const, nome: doc.validador_nome, cargo: doc.validador_cargo, chave: "VALIDADOR" }] : []),
    ...doc.aprovadores.map((a) => ({ papel: "APROVADOR" as const, nome: a.nome, cargo: a.cargo,
      chave: chave("APROVADOR", a.usuario_id) })),
  ];

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to="/documentos" className="voltar"><ArrowLeft size={16} /> Documentos</Link>
          <h1>{doc.titulo} <SeloEtapa etapa={doc.etapa} /></h1>
          <p className="texto-suave">{doc.assunto}</p>
        </div>
        <div className="grupo">
          {doc.assinar_como && doc.forma_assinatura === "APP" && (
            <button className="btn btn-primario" onClick={() => setAssinando(true)}><Signature size={18} /> Assinar no app</button>
          )}
          {doc.pode_concluir && (
            <Botao className="btn btn-secundario" carregando={concluir.isPending} onClick={() => concluir.mutate()}>
              <CircleCheckBig size={16} /> Concluir
            </Botao>
          )}
          {doc.pode_reabrir && (
            <Botao className="btn btn-fantasma" carregando={reabrir.isPending} onClick={() => reabrir.mutate()}>
              <RotateCcw size={16} /> Reabrir
            </Botao>
          )}
          <Botao className="btn btn-secundario" carregando={baixar.isPending} onClick={() => baixar.mutate()}><Download size={16} /> Baixar PDF</Botao>
          <button className="btn btn-secundario" onClick={() => abrirEmNovaAba(() => pdfDocumento(doc.id)).catch((e) => avisar(e.message, "erro"))}>
            <ExternalLink size={16} /> Abrir para imprimir
          </button>
          {doc.status !== "RASCUNHO" && (
            <Botao className="btn btn-fantasma" carregando={duplicar.isPending} onClick={() => duplicar.mutate()}><Copy size={16} /> Fazer um novo a partir deste</Botao>
          )}
          {doc.pode_cancelar && (
            <button className="btn btn-fantasma btn-perigo" onClick={() => setCancelando(true)}><Ban size={16} /> Cancelar</button>
          )}
        </div>
      </header>

      <div className="documento-grade">
        <div className="documento-form">
          {doc.status === "RASCUNHO" && (
            <div className="alerta-info">Rascunho em elaboração por {doc.elaborador_nome}. Ele ainda pode mudar e não tem número.</div>
          )}
          {doc.status === "CANCELADO" && (
            <div className="alerta-erro">
              Cancelado em {doc.cancelado_em ? dataHora(doc.cancelado_em) : "—"}{doc.cancelado_por_nome ? ` por ${doc.cancelado_por_nome}` : ""}:
              {" "}{doc.motivo_cancelamento}. A verificação pelo código mostra o cancelamento.
            </div>
          )}
          {doc.pode_enviar_assinado && (
            <AssinarGovBr doc={doc} baixando={baixar.isPending} aoBaixar={() => baixar.mutate()}
              aoReceber={(d) => { atualizar(d); avisar("Assinatura conferida e registrada."); }} />
          )}
          <section className="cartao">
            <h2 className="titulo-secao">Dados</h2>
            <dl className="dados-documento">
              <dt>Modelo</dt><dd>{doc.tipo_nome}</dd>
              <dt>Data</dt><dd>{doc.data_documento ? data(doc.data_documento) : "—"}</dd>
              {doc.modelo.estrutura === "EXTERNO" && (
                <><dt>Destinatário</dt><dd>{[doc.dest_nome, doc.dest_cargo].filter(Boolean).join(" · ")}</dd></>
              )}
              {doc.modelo.estrutura === "INTERNO" && <><dt>De → Para</dt><dd>{`${doc.de ?? "—"} → ${doc.para ?? "—"}`}</dd></>}
              {doc.controle && (<>
                <dt>Código da Qualidade</dt><dd><strong>{doc.controle.codigo || "—"}</strong> · versão {doc.controle.versao || "—"}</dd>
                <dt>Próxima revisão</dt><dd>{doc.controle.validade ? data(doc.controle.validade) : "—"}</dd>
                {doc.acervo_id && (<><dt>No acervo</dt><dd>
                  <Link className="link-forte" to={`/documentos/acervo/${doc.acervo_id}`}>Abrir no acervo e na lista mestra</Link>
                </dd></>)}
              </>)}
              {doc.codigo && (<><dt>Código de verificação</dt><dd><strong className="codigo-verificacao">{doc.codigo}</strong>{" "}
                <Link to={`/verificar/${doc.codigo}`} target="_blank" className="link">conferir</Link></dd></>)}
              {doc.emitido_em && (<><dt>Emitido em</dt><dd>{dataHora(doc.emitido_em)}</dd></>)}
              {doc.concluido_em && (<><dt>Concluído em</dt><dd>{dataHora(doc.concluido_em)}
                {doc.concluido_por_nome ? ` por ${doc.concluido_por_nome}` : ""}</dd></>)}
              {doc.oficio_id && (<><dt>No Planner</dt><dd>{usaPlanner
                ? <Link className="link-forte" to={`/oficios/${doc.oficio_id}`}>Abrir o ofício e acompanhar os prazos</Link>
                : "Registrado no módulo Ofícios"}</dd></>)}
            </dl>
            {doc.pode_concluir && (
              <p className="texto-suave">
                Quando o documento já tiver sido assinado (à mão ou eletronicamente) e entregue, ou o assunto estiver
                resolvido, use <strong>Concluir</strong>: ele sai das pendências e o prazo para de contar.
              </p>
            )}
          </section>
          <CartaoOrganizacao doc={doc} aoMudar={atualizar} />
          <section className="cartao">
            <h2 className="titulo-secao">Assinaturas</h2>
            <ul className="lista-assinaturas">
              {blocos.map((b) => {
                const a = feitas.get(b.chave);
                return (
                  <li key={b.chave}>
                    <span className="assinatura-icone" aria-hidden>{a ? <BadgeCheck size={20} /> : <Hourglass size={18} />}</span>
                    <div>
                      <strong>{b.nome}</strong>{b.cargo && <span className="texto-suave"> · {b.cargo}</span>}
                      <small className="texto-suave"><br />{ROTULO_PAPEL[b.papel]} · {a
                        ? `assinado ${a.forma === "GOVBR" ? "pelo GOV.BR" : "eletronicamente no app"} em ${dataHora(a.assinado_em)}`
                        : doc.status !== "EMITIDO" ? "—"
                          : doc.forma_assinatura === "GOVBR" ? "falta a assinatura pelo GOV.BR (ou à mão no papel)"
                            : "assinatura à mão no papel ou aqui no app"}
                        {a?.cert_nome && <><br />Certificado de {a.cert_nome} · {a.cert_emissor}</>}</small>
                    </div>
                  </li>
                );
              })}
            </ul>
            {doc.tem_assinado && (
              <p className="texto-suave">
                O original é o arquivo PDF assinado; impresso, ele é uma cópia. Quem recebe confere em{" "}
                <a className="link" href={URL_VALIDADOR} target="_blank" rel="noreferrer">validar.iti.gov.br</a>.
                {doc.status === "CANCELADO" && (<>{" "}
                  <button type="button" className="link" onClick={() => pdfAssinado(doc.id)
                    .then((b) => salvarArquivo(b, `assinado-${nomeArquivo(doc)}`)).catch((e: Error) => avisar(e.message, "erro"))}>
                    Baixar o arquivo que foi assinado
                  </button></>)}
              </p>
            )}
          </section>
        </div>
        <aside className="cartao documento-previa">
          <PreviaPdf doc={doc} versao={doc.assinaturas.length + (doc.status === "CANCELADO" ? 100 : 0)} />
        </aside>
      </div>

      {assinando && doc.assinar_como && (
        <ModalAssinar doc={doc} papel={doc.assinar_como} aoFechar={() => setAssinando(false)}
          aoAssinar={(d) => { atualizar(d); avisar("Documento assinado."); }} />
      )}
      {cancelando && (
        <ModalCancelar doc={doc} aoFechar={() => setCancelando(false)} aoCancelar={(d) => { atualizar(d); avisar(`${d.titulo} cancelado.`); }} />
      )}
    </>
  );
}

/** Ofício: baixar o PDF, assinar no portal GOV.BR e enviar o arquivo assinado, que o servidor confere. */
function AssinarGovBr({ doc, baixando, aoBaixar, aoReceber }: {
  doc: Doc; baixando: boolean; aoBaixar: () => void; aoReceber: (d: Doc) => void;
}) {
  const campo = useRef<HTMLInputElement>(null);
  const enviar = useMutation({
    mutationFn: (arquivo: File) => enviarAssinado(doc.id, arquivo),
    onSuccess: aoReceber,
    onSettled: () => { if (campo.current) campo.current.value = ""; }, // permite escolher o mesmo arquivo de novo
  });
  const jaTem = doc.assinaturas.length > 0;
  return (
    <section className="cartao">
      <h2 className="titulo-secao">Assinar pelo GOV.BR</h2>
      <p className="texto-suave">
        {doc.assinar_como
          ? "Falta a sua assinatura."
          : "Falta a assinatura de outra pessoa. Se você recebeu o PDF assinado por ela, pode enviá-lo aqui."}
        {jaTem && " Baixe sempre a versão mais recente: ela já traz a assinatura anterior."}
      </p>
      <ol className="passos-govbr">
        <li>
          <span><strong>Baixe o PDF</strong> e não imprima, não converta nem salve de novo em outro programa.</span>
          <Botao className="btn btn-secundario btn-pequeno" carregando={baixando} onClick={aoBaixar}><Download size={15} /> Baixar o PDF</Botao>
        </li>
        <li>
          <span><strong>Assine no portal</strong> com a conta GOV.BR prata ou ouro e baixe o arquivo assinado.</span>
          <a className="btn btn-secundario btn-pequeno" href={URL_ASSINADOR} target="_blank" rel="noreferrer">
            <ExternalLink size={15} /> Abrir o portal
          </a>
        </li>
        <li>
          <span><strong>Envie o arquivo assinado.</strong> O sistema confere a assinatura, a pessoa e o documento.</span>
          <input ref={campo} type="file" accept="application/pdf,.pdf" hidden aria-label="PDF assinado"
            onChange={(e) => { const arquivo = e.target.files?.[0]; if (arquivo) enviar.mutate(arquivo); }} />
          <Botao className="btn btn-primario btn-pequeno" carregando={enviar.isPending} onClick={() => campo.current?.click()}>
            <Upload size={15} /> Enviar o PDF assinado
          </Botao>
        </li>
      </ol>
      {enviar.isError && <div className="alerta-erro" role="alert">{enviar.error.message}</div>}
    </section>
  );
}

function ModalAssinar({ doc, papel, aoFechar, aoAssinar }: {
  doc: Doc; papel: PapelAssinatura; aoFechar: () => void; aoAssinar: (d: Doc) => void;
}) {
  const [senha, setSenha] = useState("");
  const assinar = useMutation({ mutationFn: () => assinarDocumento(doc.id, senha), onSuccess: (d) => { aoAssinar(d); aoFechar(); } });
  const { usuario } = useAuth();
  const nome = papel === "ELABORADOR" ? doc.elaborador_nome
    : papel === "APROVADOR" ? doc.aprovadores.find((a) => a.usuario_id === usuario?.id)?.nome ?? usuario?.nome
      : doc.validador_nome;
  return (
    <Modal titulo={`Assinar o ${doc.titulo}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); assinar.mutate(); }}>
        <p>
          Você assina como <strong>{nome}</strong> ({papel === "ELABORADOR" ? "quem elaborou" : papel === "APROVADOR" ? "Aprovação da Direção, por último" : "De acordo"}). A assinatura fica
          registrada com data, hora e o computador usado, e aparece no PDF no lugar da assinatura à mão.
        </p>
        <Campo rotulo="Confirme a sua senha">
          {(i) => <input id={i} className="input" type="password" autoComplete="current-password" required autoFocus
            value={senha} onChange={(e) => setSenha(e.target.value)} />}
        </Campo>
        {assinar.isError && <div className="alerta-erro">{assinar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={assinar.isPending}><Signature size={16} /> Assinar</Botao>
        </div>
      </form>
    </Modal>
  );
}

function ModalCancelar({ doc, aoFechar, aoCancelar }: { doc: Doc; aoFechar: () => void; aoCancelar: (d: Doc) => void }) {
  const [motivo, setMotivo] = useState("");
  const cancelar = useMutation({ mutationFn: () => cancelarDocumento(doc.id, motivo.trim()), onSuccess: (d) => { aoCancelar(d); aoFechar(); } });
  return (
    <Modal titulo={`Cancelar o ${doc.titulo}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); cancelar.mutate(); }}>
        <p>
          O documento continua registrado, mas passa a sair marcado como cancelado, e a verificação pelo código mostra o motivo.
          {doc.oficio_id && " O ofício registrado nos Ofícios não é apagado: se ele não vale mais, peça a exclusão por lá."}
        </p>
        <Campo rotulo="Motivo *">
          {(i) => <textarea id={i} className="input" rows={3} minLength={5} maxLength={500} required autoFocus
            value={motivo} onChange={(e) => setMotivo(e.target.value)} />}
        </Campo>
        {cancelar.isError && <div className="alerta-erro">{cancelar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" className="btn btn-perigo" carregando={cancelar.isPending} disabled={motivo.trim().length < 5}>
            Cancelar o documento
          </Botao>
        </div>
      </form>
    </Modal>
  );
}
