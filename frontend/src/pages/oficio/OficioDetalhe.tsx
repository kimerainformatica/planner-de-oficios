// Tela de um ofício: cabeçalho com ações, prazo, dados, documentos, histórico e auditoria.
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileSignature } from "lucide-react";
import { IconeEditar, IconeLixo, IconeRecebimento, IconeResposta, IconeRestaurar } from "../../components/Icones";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import * as ep from "../../api/endpoints";
import { useAuth } from "../../auth/AuthContext";
import { AlertaBadge, Carregando, ErroBox, StatusBadge } from "../../components/ui";
import { ModalDecisao } from "../Exclusoes";
import { data, dataHora, destinatarioTexto, diasCorridos } from "../../utils/formato";
import { useTipos } from "../../utils/tipos";
import { abrirEmNovaAba } from "../documentos/comum";
import { ConteudoEvidencia, LixeiraDoOficio, SlotAnexo } from "./Anexos";
import { BlocoDados, Dado, DataComDias, BarraPrazo } from "./Dados";
import { LinhaDoTempo, RegistroAlteracoes } from "./Historico";
import { ModalCorrigirResposta, ModalCorrigirRecebimento, ModalDesfazer } from "./ModaisCorrecao";
import { ModalEditar, ModalExcluir, AvisoExclusao, ModalPedirExclusao } from "./ModaisOficio";
import { ModalResposta, ModalRecebimento, ModalReabrir } from "./ModaisResposta";
import { type Correcoes, type ModalAberto, ativo, ehResposta, recebimentoAtual, respostaAtual } from "./comum";

export function OficioDetalhe() {
  const id = Number(useParams().id);
  const { ehAdmin, veEquipe, modulos } = useAuth();
  const navegar = useNavigate();
  const [modal, setModal] = useState<ModalAberto>(null);
  const consulta = useQuery({ queryKey: ["oficio", id], queryFn: () => ep.buscarOficio(id) });
  const prazos = useQuery({ queryKey: ["prazos"], queryFn: ep.prazos, staleTime: Infinity });
  const tipos = useTipos();

  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) return <ErroBox erro={consulta.error} />;
  const o = consulta.data;

  // O dono, o admin e o coordenador do setor (2.9: administrador do seu setor) alteram; o supervisor e o diretor
  // só acompanham. Correções e exclusão direta: o admin e o coordenador; os outros pedem a exclusão.
  const podeEditar = ehAdmin || o.pode_alterar !== false;
  const administra = ehAdmin || o.pode_administrar;
  const podeEvidencia = podeEditar;
  const soAcompanha = !podeEditar;
  const pedido = o.exclusao_pendente;
  const reaberto = o.historico.some((h) => h.status_anterior !== null && h.status_novo === "PENDENTE_RESPOSTA");
  const ultimaResposta = [...o.historico].reverse().find((h) => ativo(h) && ehResposta(h));
  const ultimoRecebimento = recebimentoAtual(o);
  const resposta = respostaAtual(o);
  const correcoes: Correcoes | null = administra
    ? {
        respostaId: resposta?.id,
        recebimentoId: ultimoRecebimento?.id,
        desfazerId: (ultimoRecebimento ?? resposta)?.id,
        abrir: setModal,
      }
    : null;
  const itens = tipos.exigeEntrega(o.tipo);
  const pendente = o.status === "PENDENTE_RESPOSTA" || o.status === "PENDENTE_RECEBIMENTO";
  const slotsEvidencia = (ultimaResposta ? 1 : 0) + (ultimoRecebimento || o.status === "PENDENTE_RECEBIMENTO" ? 1 : 0);

  return (
    <>
      <header className="pagina-topo">
        <div>
          <Link to="/oficios" className="link voltar">
            <ArrowLeft size={16} /> Ofícios
          </Link>
          <h1>Ofício nº {o.numero}</h1>
          <div className="grupo">
            <StatusBadge status={o.status} />
            {o.nivel_alerta && <AlertaBadge nivel={o.nivel_alerta} />}
            <span className="badge badge-neutro">{tipos.rotulo(o.tipo)}</span>
          </div>
        </div>
        <div className="grupo acoes-topo">
          {o.documento_id && <BotaoDocumentoGerado oficioId={o.id} documentoId={o.documento_id} />}
          {podeEditar && o.status === "PENDENTE_RESPOSTA" && (
            <button className="btn btn-primario" onClick={() => setModal("resposta")}>
              <IconeResposta /> Registrar resposta
            </button>
          )}
          {podeEditar && o.status === "PENDENTE_RECEBIMENTO" && (
            <button className="btn btn-primario" onClick={() => setModal("recebimento")}>
              <IconeRecebimento /> Confirmar recebimento
            </button>
          )}
          {podeEditar && o.status === "NAO_CONFIRMADO" && (
            <button className="btn btn-primario" onClick={() => setModal("reabrir")}>
              <IconeRestaurar /> Reabrir
            </button>
          )}
          {podeEditar && (
            <button className="btn btn-secundario" onClick={() => setModal("editar")}>
              <IconeEditar tamanho={18} /> Editar
            </button>
          )}
          {administra ? (
            <button className="btn btn-perigo-suave" onClick={() => setModal("excluir")}>
              <IconeLixo tamanho={18} /> Excluir
            </button>
          ) : (
            podeEditar && !pedido && (
              <button className="btn btn-perigo-suave" onClick={() => setModal("pedir-exclusao")}>
                <IconeLixo tamanho={18} /> Solicitar exclusão
              </button>
            )
          )}
        </div>
      </header>

      {pedido && (
        <AvisoExclusao oficioId={o.id} pedido={pedido} ehAdmin={ehAdmin || pedido.pode_decidir}
          podeCancelar={!ehAdmin && podeEditar} aoDecidir={(acao) => setModal(acao)} />
      )}

      {soAcompanha && (
        <p className="aviso-info" role="note">
          Você acompanha este ofício pela sua equipe (cadastrado por {o.dono.nome}): só quem cadastrou ou o
          administrador registra respostas, anexa documentos e altera os dados.
        </p>
      )}

      {pendente && prazos.data && (
        <BarraPrazo dias={o.dias_decorridos} reaberto={reaberto} prazos={prazos.data}
          etapa={o.status === "PENDENTE_RECEBIMENTO" ? "recebimento" : "resposta"} />
      )}

      {/* Dados em três blocos, na ordem do caminho do ofício; campos sem valor não aparecem */}
      <section className="cartao">
        <div className="blocos-dados">
          <BlocoDados titulo="Identificação" etapa="feita">
            <Dado rotulo="Data do ofício" valor={data(o.data_oficio)} />
            <Dado rotulo="Tipo" valor={tipos.rotulo(o.tipo)} />
            {destinatarioTexto(o) && <Dado rotulo="Destinatário" valor={destinatarioTexto(o)} />}
            {o.protocolo && <Dado rotulo="Protocolo" valor={o.protocolo} />}
            {ehAdmin ? <Dado rotulo="Cliente" valor={o.dono.nome} />
              : veEquipe && <Dado rotulo="Cadastrado por" valor={o.dono.nome} />}
            {o.chamado && (
              <Dado rotulo="Chamado (Manutenções Integradas)"
                valor={modulos.includes("MANUTENCAO")
                  ? <Link to={`/manutencao/chamados/${o.chamado.id}`} className="link-forte">{o.chamado.codigo} · {o.chamado.titulo}</Link>
                  : `${o.chamado.codigo} · ${o.chamado.titulo}`} />
            )}
          </BlocoDados>
          <BlocoDados titulo="Resposta" etapa={o.status === "PENDENTE_RESPOSTA" ? "atual" : "feita"}
            ultimo={!(itens || o.data_recebimento)}>
            <Dado
              rotulo={reaberto ? "Prazo reiniciado em" : "Início do prazo"}
              valor={data(o.inicio_prazo)}
            />
            {o.status === "PENDENTE_RESPOSTA" ? (
              <Dado rotulo="Aguardando resposta há" valor={diasCorridos(o.dias_decorridos)} />
            ) : (
              o.data_resposta && (
                <Dado rotulo={o.status === "NAO_CONFIRMADO" ? "Respondido (não confirmado) em" : "Respondido em"}
                  valor={<DataComDias iso={o.data_resposta} dias={o.dias_resposta} />} />
              )
            )}
          </BlocoDados>
          {(itens || o.data_recebimento) && (
            <BlocoDados titulo="Entrega" ultimo
              etapa={o.data_recebimento ? "feita" : o.status === "PENDENTE_RECEBIMENTO" ? "atual" : "futura"}>
              {o.data_recebimento ? (
                <Dado rotulo="Entregue em" valor={<DataComDias iso={o.data_recebimento} dias={o.dias_entrega} />} />
              ) : o.status === "PENDENTE_RECEBIMENTO" ? (
                <Dado rotulo="Aguardando entrega há" valor={diasCorridos(o.dias_decorridos)} />
              ) : (
                <p className="texto-suave">
                  {o.status === "NAO_CONFIRMADO"
                    ? "Sem entrega: a resposta não foi confirmada."
                    : "Começa quando a resposta for confirmada."}
                </p>
              )}
            </BlocoDados>
          )}
        </div>
        {o.observacao && (
          <div className="observacao">
            <span className="rotulo">Observação</span>
            <p>{o.observacao}</p>
          </div>
        )}
        <p className="dados-rodape texto-suave">
          Cadastrado em {dataHora(o.criado_em)} · atualizado em {dataHora(o.atualizado_em)}
        </p>
      </section>

      <section className="painel-bloco">
        <h2>Documentos</h2>
        <div className={slotsEvidencia === 1 ? "grade-3" : "grade-2"}>
          <SlotAnexo oficio={o} tipo="OFICIO" titulo="Documento do ofício" podeEditar={podeEditar} />
          <SlotAnexo oficio={o} tipo="REFERENCIA" titulo="Documento de referência" podeEditar={podeEditar} />
          {ultimaResposta && (
            <div className="cartao anexo anexo-evidencia">
              <span className="rotulo">
                Evidência da resposta{" "}
                <small className="texto-suave">
                  ({ultimaResposta.status_novo === "NAO_CONFIRMADO" ? "não confirmada" : "confirmada"} em{" "}
                  {data(ultimaResposta.data_resposta)})
                </small>
              </span>
              <ConteudoEvidencia oficioId={o.id} evento={ultimaResposta} tipo="RESPOSTA" podeEditar={podeEvidencia}
                podeRemover={ehAdmin} />
            </div>
          )}
          {ultimoRecebimento ? (
            <div className="cartao anexo anexo-entrega">
              <span className="rotulo">
                Evidência da entrega{" "}
                <small className="texto-suave">(recebido em {data(ultimoRecebimento.data_recebimento)})</small>
              </span>
              <ConteudoEvidencia oficioId={o.id} evento={ultimoRecebimento} tipo="RECEBIMENTO"
                podeEditar={podeEvidencia} podeRemover={ehAdmin} />
            </div>
          ) : (
            o.status === "PENDENTE_RECEBIMENTO" && (
              <div className="cartao anexo anexo-entrega">
                <span className="rotulo">Evidência da entrega</span>
                <p className="texto-suave">
                  Aguardando a entrega (dos itens ou do serviço). Anexe o comprovante (canhoto, termo de
                  recebimento, relatório do serviço, foto…) ao confirmar o recebimento.
                </p>
                <div className="grupo">
                  <button className="btn btn-secundario btn-pequeno" onClick={() => setModal("recebimento")}>
                    <IconeRecebimento tamanho={16} /> Confirmar recebimento
                  </button>
                </div>
              </div>
            )
          )}
        </div>
        {ehAdmin && <LixeiraDoOficio oficioId={o.id} />}
      </section>

      <LinhaDoTempo oficioId={o.id} historico={o.historico} podeEvidencia={podeEvidencia} correcoes={correcoes} />

      <RegistroAlteracoes oficioId={o.id} />

      {modal === "resposta" && <ModalResposta oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "recebimento" && <ModalRecebimento oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "corrigir-resposta" && resposta && (
        <ModalCorrigirResposta oficio={o} evento={resposta} aoFechar={() => setModal(null)} />
      )}
      {modal === "corrigir-recebimento" && ultimoRecebimento && (
        <ModalCorrigirRecebimento oficio={o} evento={ultimoRecebimento} aoFechar={() => setModal(null)} />
      )}
      {modal === "desfazer" && <ModalDesfazer oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "reabrir" && <ModalReabrir oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "editar" && <ModalEditar oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "excluir" && <ModalExcluir oficio={o} aoFechar={() => setModal(null)} />}
      {modal === "pedir-exclusao" && <ModalPedirExclusao oficio={o} aoFechar={() => setModal(null)} />}
      {(modal === "aprovar" || modal === "recusar") && pedido && (
        <ModalDecisao pedido={pedido} acao={modal} aoFechar={() => setModal(null)}
          aoConcluir={() => modal === "aprovar" && navegar("/oficios")} />
      )}
    </>
  );
}

/** Ofício redigido no módulo Documentos: quem tem o módulo abre o documento; os outros abrem o PDF. */
function BotaoDocumentoGerado({ oficioId, documentoId }: { oficioId: number; documentoId: number }) {
  const { modulos } = useAuth();
  const [erro, setErro] = useState<string | null>(null);
  if (modulos.includes("DOCUMENTOS")) {
    return (
      <Link className="btn btn-secundario" to={`/documentos/${documentoId}`}>
        <FileSignature size={18} /> Documento gerado
      </Link>
    );
  }
  return (
    <button className="btn btn-secundario" title={erro ?? "PDF do ofício redigido no módulo Documentos"}
      onClick={() => abrirEmNovaAba(() => ep.pdfDocumentoDoOficio(oficioId)).catch((e: Error) => setErro(e.message))}>
      <FileSignature size={18} /> PDF do documento
    </button>
  );
}
