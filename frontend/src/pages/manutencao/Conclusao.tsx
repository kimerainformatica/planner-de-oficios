import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileDown } from "lucide-react";
import { useState } from "react";
import { baixarRelatorioAtendimento, concluirChamado } from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao, Campo, Modal } from "../../components/ui";
import type { ChamadoDetalhe as Detalhe, ResultadoChamado, SituacaoEquipamento } from "../../types";
import { salvarArquivo } from "../../utils/arquivo";
import { dataHora } from "../../utils/formato";
import {
  agoraLocal, CLASSE_RESULTADO, horas, paraInputLocal, ROTULO_EQUIPAMENTO, ROTULO_RESULTADO,
} from "../../utils/manutencao";
import { Dado } from "../oficio/Dados";

const EXPLICACAO: Record<ResultadoChamado, string> = {
  RESOLVIDO: "O problema acabou.",
  PROVISORIO: "Voltou a funcionar, mas falta algo.",
  NAO_RESOLVIDO: "O problema continua.",
};

/** Relatório de atendimento: o chamado inteiro num PDF só, com os relatórios externos no fim. */
export function BotaoAtendimento({ chamado }: { chamado: Detalhe }) {
  const avisar = useToast();
  const baixar = useMutation({
    mutationFn: () => baixarRelatorioAtendimento(chamado.id),
    onSuccess: ({ blob, nome }) => salvarArquivo(blob, nome),
    onError: (e) => avisar(e.message, "erro"),
  });
  return (
    <Botao className="btn btn-secundario" carregando={baixar.isPending} onClick={() => baixar.mutate()}
      title="O chamado inteiro num PDF: prazos, diagnóstico, peças, conclusão, fotos e os relatórios externos">
      <FileDown size={17} /> Relatório (PDF)
    </Botao>
  );
}

/** Como o chamado terminou. */
export function SecaoConclusao({ chamado: c }: { chamado: Detalhe }) {
  return (
    <section className="painel-bloco secao-conclusao">
      <div className="bloco-topo">
        <h2><CheckCircle2 size={20} aria-hidden /> Conclusão</h2>
        {c.resultado && <span className={`badge ${CLASSE_RESULTADO[c.resultado]}`}>{ROTULO_RESULTADO[c.resultado]}</span>}
      </div>
      <dl className="dados dados-chamado">
        {c.concluido_em && <Dado rotulo="Concluído em" valor={dataHora(c.concluido_em)} />}
        {c.concluido_por && <Dado rotulo="Concluído por" valor={c.concluido_por.nome} />}
        {c.situacao_final && <Dado rotulo="Situação final do equipamento" valor={ROTULO_EQUIPAMENTO[c.situacao_final]} />}
        {c.solucao_horas_corridas !== null && (
          <Dado rotulo="Tempo de solução após o diagnóstico" valor={horas(c.solucao_horas_corridas)} />
        )}
      </dl>
      {c.solucao ? (
        <div>
          <h3 className="titulo-descricao">O que foi feito</h3>
          <p className="texto-livre">{c.solucao}</p>
        </div>
      ) : (
        <p className="texto-suave">O que foi escrito ao concluir está na linha do tempo, abaixo.</p>
      )}
      {c.pendencias && (
        <div>
          <h3 className="titulo-descricao">Pendências</h3>
          <p className="texto-livre">{c.pendencias}</p>
        </div>
      )}
    </section>
  );
}

/** Conclusão do chamado. Começa com o que o técnico já escreveu no último relatório. */
export function ModalConcluir({ chamado, aoFechar, aoSalvar }: {
  chamado: Detalhe; aoFechar: () => void; aoSalvar: (c: Detalhe) => void;
}) {
  const avisar = useToast();
  const relatorio = [...chamado.interacoes].reverse().find((i) => i.relatorio)?.relatorio;
  const [resultado, setResultado] = useState<ResultadoChamado | null>(null);
  const [texto, setTexto] = useState(relatorio?.servico_executado ?? "");
  const [situacao, setSituacao] = useState<SituacaoEquipamento | "">(relatorio?.situacao_equipamento ?? "");
  const [pendencias, setPendencias] = useState("");
  const [abertura] = useState(agoraLocal);
  const [quando, setQuando] = useState(abertura);
  const ultimoRegistro = chamado.interacoes
    .filter((i) => (i.tipo === "DIAGNOSTICO" || i.tipo === "RELATORIO") && i.ocorrido_em)
    .map((i) => i.ocorrido_em as string)
    .concat(chamado.diagnosticado_em ?? chamado.aberto_em)
    .sort()
    .at(-1) as string;
  const falta = resultado !== null && resultado !== "RESOLVIDO";

  const salvar = useMutation({
    mutationFn: () => concluirChamado(chamado.id, {
      texto: texto.trim(), resultado: resultado as ResultadoChamado, situacao_final: situacao || null,
      pendencias: pendencias.trim() || null, concluido_em: quando === abertura ? null : quando,
    }),
    onSuccess: (c) => {
      aoSalvar(c);
      avisar("Chamado concluído. O relatório em PDF já pode ser baixado.");
      aoFechar();
    },
  });

  function escolher(r: ResultadoChamado) {
    setResultado(r);
    if (r !== "RESOLVIDO" && !pendencias.trim()) setPendencias(relatorio?.recomendacoes ?? "");
  }

  return (
    <Modal titulo={`Concluir chamado · ${chamado.codigo}`} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={(e) => { e.preventDefault(); salvar.mutate(); }}>
        {chamado.oficios_pendentes > 0 && (
          <div className="aviso-pendencia">
            <AlertTriangle size={17} aria-hidden />
            <span>
              {chamado.oficios_pendentes === 1
                ? "Há um pedido de peças ainda não entregue."
                : `Há ${chamado.oficios_pendentes} pedidos de peças ainda não entregues.`}
              {" "}Se o serviço depende deles, marque "Resolvido provisoriamente" e diga o que falta.
            </span>
          </div>
        )}
        <div className="campo" role="radiogroup" aria-label="Como ficou o problema">
          <span className="rotulo">Como ficou o problema? *</span>
          <div className="opcoes-resultado">
            {(Object.keys(ROTULO_RESULTADO) as ResultadoChamado[]).map((r) => (
              <label key={r} className={`opcao-resultado ${resultado === r ? `ativa ${CLASSE_RESULTADO[r]}` : ""}`}>
                <input type="radio" name="resultado" required checked={resultado === r} onChange={() => escolher(r)} />
                <span>
                  <strong>{ROTULO_RESULTADO[r]}</strong>
                  <small>{EXPLICACAO[r]}</small>
                </span>
              </label>
            ))}
          </div>
        </div>
        <Campo rotulo="O que foi feito *"
          dica={relatorio?.servico_executado ? `Veio do relatório ${relatorio.codigo}; ajuste se precisar.` : undefined}>
          {(id) => <textarea id={id} className="input" rows={4} required minLength={5} maxLength={5000} value={texto}
            onChange={(e) => setTexto(e.target.value)} />}
        </Campo>
        {falta && (
          <Campo rotulo="O que ficou pendente *">
            {(id) => <textarea id={id} className="input" rows={3} required minLength={3} maxLength={5000} value={pendencias}
              onChange={(e) => setPendencias(e.target.value)} />}
          </Campo>
        )}
        <div className="grade-2">
          <Campo rotulo="Situação final do equipamento">
            {(id) => (
              <select id={id} className="input" value={situacao} onChange={(e) => setSituacao(e.target.value as SituacaoEquipamento | "")}>
                <option value="">Não informada</option>
                {Object.entries(ROTULO_EQUIPAMENTO).map(([k, r]) => <option key={k} value={k}>{r}</option>)}
              </select>
            )}
          </Campo>
          <Campo rotulo="Serviço terminado em *" dica="Conta para o tempo de solução.">
            {(id) => <input id={id} className="input" type="datetime-local" required min={paraInputLocal(ultimoRegistro)}
              max={agoraLocal()} value={quando} onChange={(e) => setQuando(e.target.value)} />}
          </Campo>
        </div>
        {salvar.isError && <div className="alerta-erro">{salvar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Voltar</button>
          <Botao type="submit" carregando={salvar.isPending}><CheckCircle2 size={16} /> Concluir chamado</Botao>
        </div>
      </form>
    </Modal>
  );
}
