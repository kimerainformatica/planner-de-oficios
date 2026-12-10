import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { exportarCronograma, listarEmpresas, verCronograma } from "../../api/endpoints";
import { Carregando, ErroBox } from "../../components/ui";
import type { DataCronograma, SituacaoPreventiva } from "../../types";
import { data, hojeIso } from "../../utils/formato";
import { ROTULO_PREVENTIVA } from "../../utils/manutencao";
import { BotoesExportar } from "./comum";

const MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
/** A cor da célula é a da situação mais grave do mês. */
const GRAVIDADE: SituacaoPreventiva[] = ["ATRASADA", "NA_JANELA", "NAO_REALIZADA", "REALIZADA_COM_ATRASO", "REALIZADA",
  "PROGRAMADA"];
const MARCA: Partial<Record<SituacaoPreventiva, string>> = {
  ATRASADA: "!", REALIZADA: "✓", REALIZADA_COM_ATRASO: "✓", NAO_REALIZADA: "✕",
};

const pior = (datas: DataCronograma[]) => GRAVIDADE.find((s) => datas.some((d) => d.situacao === s)) ?? "PROJETADA";
const feita = (d: DataCronograma) => d.situacao === "REALIZADA" || d.situacao === "REALIZADA_COM_ATRASO";

/**
 * O ano inteiro de cada rotina, mês a mês: o que foi feito, o que atrasou e o que vem. Clicar num mês abre a agenda
 * dele. As datas mais distantes ainda são calculadas pela periodicidade do plano.
 */
export function Cronograma({ sp, mudar, tecnico }: {
  sp: URLSearchParams; mudar: (novos: Record<string, string | undefined>) => void; tecnico: boolean;
}) {
  const anoAtual = Number(hojeIso().slice(0, 4));
  const ano = Number(sp.get("ano")) || anoAtual;
  const empresaId = sp.get("empresa_id") ? Number(sp.get("empresa_id")) : undefined;
  const filtros = { ano, empresa_id: empresaId };
  const consulta = useQuery({
    queryKey: ["preventivas", "cronograma", filtros], queryFn: () => verCronograma(filtros), placeholderData: keepPreviousData,
  });
  const empresas = useQuery({ queryKey: ["empresas-manutencao"], queryFn: () => listarEmpresas(), enabled: !tecnico });
  const mesAtual = ano === anoAtual ? Number(hojeIso().slice(5, 7)) - 1 : -1;

  return (
    <>
      <div className="grupo filtros-preventivas">
        <div className="navegador-mes navegador-ano" aria-label="Ano">
          <button className="btn-icone" disabled={ano <= 2020} onClick={() => mudar({ ano: String(ano - 1) })} aria-label="Ano anterior">
            <ChevronLeft size={18} />
          </button>
          <strong>{ano}</strong>
          <button className="btn-icone" disabled={ano >= 2100} onClick={() => mudar({ ano: String(ano + 1) })} aria-label="Próximo ano">
            <ChevronRight size={18} />
          </button>
        </div>
        {!tecnico && (
          <select className="input" aria-label="Empresa" value={empresaId ?? ""}
            onChange={(e) => mudar({ empresa_id: e.target.value || undefined })}>
            <option value="">Todas as empresas</option>
            {(empresas.data ?? []).map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
          </select>
        )}
        <BotoesExportar gerar={(f) => exportarCronograma(f, filtros)} desativado={!consulta.data?.linhas.length} />
      </div>

      {consulta.isPending ? <Carregando /> : consulta.isError ? <ErroBox erro={consulta.error} /> : consulta.data.linhas.length === 0 ? (
        <div className="estado">Nenhuma preventiva em {ano}. As datas vêm dos planos (aba Planos).</div>
      ) : (
        <>
          <div className="tabela-box">
            <table className="tabela cronograma">
              <thead>
                <tr>
                  <th scope="col">Rotina</th>
                  {MESES.map((m, i) => <th key={m} scope="col" className={i === mesAtual ? "mes-atual" : ""}>{m}</th>)}
                  <th scope="col" className="num">Feitas</th>
                </tr>
              </thead>
              <tbody>
                {consulta.data.linhas.map((l) => (
                  <tr key={l.plano.id} className={l.ativo ? "" : "linha-inativa"}>
                    <th scope="row">
                      {l.plano.titulo}
                      <small className="celula-sub">
                        {[l.plano.periodicidade, l.plano.local, !tecnico && l.empresa.nome].filter(Boolean).join(" · ")}
                      </small>
                    </th>
                    {l.meses.map((datas, i) => (
                      <td key={MESES[i]} className={i === mesAtual ? "mes-atual" : ""}>
                        {datas.length > 0 && (
                          <CelulaMes datas={datas} titulo={`${l.plano.titulo}, ${MESES[i]} de ${ano}`}
                            aoAbrir={() => mudar({
                              aba: undefined, todos: undefined, situacao: undefined, ateste: undefined,
                              mes: `${ano}-${String(i + 1).padStart(2, "0")}`,
                            })} />
                        )}
                      </td>
                    ))}
                    <td className="num">{l.realizadas} / {l.total}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="legenda-cronograma" aria-label="Legenda">
            <li><span className="cel-mes cel-REALIZADA">12 ✓</span> feita no prazo</li>
            <li><span className="cel-mes cel-REALIZADA_COM_ATRASO">12 ✓</span> feita com atraso</li>
            <li><span className="cel-mes cel-NA_JANELA">12</span> para fazer agora</li>
            <li><span className="cel-mes cel-ATRASADA">12 !</span> atrasada</li>
            <li><span className="cel-mes cel-NAO_REALIZADA">12 ✕</span> não realizada</li>
            <li><span className="cel-mes cel-PROGRAMADA">12</span> programada</li>
            <li><span className="cel-mes cel-PROJETADA">12</span> prevista pela periodicidade</li>
          </ul>
        </>
      )}
    </>
  );
}

function CelulaMes({ datas, titulo, aoAbrir }: { datas: DataCronograma[]; titulo: string; aoAbrir: () => void }) {
  const detalhes = datas.map((d) => `${data(d.data)}: ${d.situacao ? ROTULO_PREVENTIVA[d.situacao].toLowerCase() : "prevista"}`);
  // Rotina diária ou semanal: a contagem no lugar de uma fila de dias
  const texto = datas.length > 2
    ? `${datas.filter(feita).length}/${datas.length}`
    : datas.map((d) => `${Number(d.data.slice(8))}${d.situacao && MARCA[d.situacao] ? ` ${MARCA[d.situacao]}` : ""}`).join(", ");
  const classe = `cel-mes cel-${pior(datas)}`;
  const dica = [titulo, ...detalhes.slice(0, 12), detalhes.length > 12 ? `e mais ${detalhes.length - 12}` : ""].filter(Boolean).join("\n");
  // As só calculadas ainda não estão na agenda: não há o que abrir
  if (datas.every((d) => d.preventiva_id === null)) return <span className={classe} title={dica}>{texto}</span>;
  return (
    <button type="button" className={classe} title={dica} aria-label={`${titulo}: ${detalhes.join("; ")}. Abrir a agenda do mês`}
      onClick={aoAbrir}>
      {texto}
    </button>
  );
}
