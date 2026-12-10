import { useMutation, useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, FileText } from "lucide-react";
import type { ReactNode } from "react";
import { resumoManutencao } from "../../api/endpoints";
import { useToast } from "../../components/Toast";
import { Botao } from "../../components/ui";
import { salvarArquivo } from "../../utils/arquivo";
import type { PrazoChamado, StatusChamado } from "../../types";
import { ROTULO_SITUACAO, ROTULO_STATUS_CHAMADO, textoPrazo } from "../../utils/manutencao";

/** Papel do usuário no módulo (operacional, técnico e empresa, administrador). */
export function useResumoManutencao() {
  return useQuery({ queryKey: ["manutencao-resumo"], queryFn: resumoManutencao, staleTime: 60_000 });
}

type Formato = "pdf" | "xlsx";

/** PDF e Excel do que está na tela. */
export function BotoesExportar({ gerar, desativado }: {
  gerar: (formato: Formato) => Promise<{ blob: Blob; nome: string }>; desativado?: boolean;
}) {
  const avisar = useToast();
  const baixar = useMutation({
    mutationFn: gerar,
    onSuccess: ({ blob, nome }) => salvarArquivo(blob, nome),
    onError: (e) => avisar(e.message, "erro"),
  });
  const botao = (formato: Formato, rotulo: string, icone: ReactNode) => (
    <Botao className="btn btn-secundario btn-pequeno" carregando={baixar.isPending && baixar.variables === formato}
      disabled={desativado || baixar.isPending} onClick={() => baixar.mutate(formato)}>
      {icone} {rotulo}
    </Botao>
  );
  return (
    <div className="grupo exportar-preventivas">
      {botao("pdf", "PDF", <FileText size={15} />)}
      {botao("xlsx", "Excel", <FileSpreadsheet size={15} />)}
    </div>
  );
}

export function BadgeStatusChamado({ status }: { status: StatusChamado }) {
  return <span className={`badge chamado-status-${status}`}>{ROTULO_STATUS_CHAMADO[status]}</span>;
}

export function BadgePrazo({ prazo, comTexto }: { prazo: PrazoChamado; comTexto?: boolean }) {
  const texto = comTexto ? textoPrazo(prazo.situacao, prazo.horas_restantes, prazo.horas_ate_diagnostico) : "";
  return (
    <span className="prazo-chamado">
      <span className={`badge chamado-prazo-${prazo.situacao}`}>{ROTULO_SITUACAO[prazo.situacao]}</span>
      {texto && <small className="texto-suave">{texto}</small>}
    </span>
  );
}
