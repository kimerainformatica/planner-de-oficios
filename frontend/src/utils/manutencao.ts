import type {
  Perfil, ResultadoChamado, ResultadoItem, SituacaoEquipamento, SituacaoPrazo, SituacaoPreventiva, StatusChamado,
  TipoInteracao, UnidadePeriodo,
} from "../types";

export const ROTULO_STATUS_CHAMADO: Record<StatusChamado, string> = {
  ABERTO: "Aberto",
  EM_ATENDIMENTO: "Em atendimento",
  CONCLUIDO: "Concluído",
  CANCELADO: "Cancelado",
};

export const ROTULO_SITUACAO: Record<SituacaoPrazo, string> = {
  NO_PRAZO: "No prazo",
  VENCENDO: "Vencendo",
  ATRASADO: "Atrasado",
  CUMPRIDO: "Diagnóstico no prazo",
  CUMPRIDO_COM_ATRASO: "Diagnóstico com atraso",
  SUSPENSO: "Sem prazo (cancelado)",
};

export const ROTULO_INTERACAO: Record<TipoInteracao, string> = {
  ABERTURA: "Chamado aberto",
  COMENTARIO: "Comentário",
  DIAGNOSTICO: "Resposta técnica",
  RELATORIO: "Relatório técnico",
  ASSUMIDO: "Chamado assumido",
  CONCLUSAO: "Chamado concluído",
  REABERTURA: "Chamado reaberto",
  CANCELAMENTO: "Chamado cancelado",
  OFICIO: "Solicitação de peças / equipamentos",
  CORRECAO: "Correção",
};

export const ROTULO_EQUIPAMENTO: Record<SituacaoEquipamento, string> = {
  OPERANDO: "Operando normalmente",
  OPERANDO_COM_RESTRICAO: "Operando com restrição",
  PARADO: "Parado / fora de operação",
  AGUARDANDO_PECA: "Aguardando peça",
  NAO_SE_APLICA: "Não se aplica",
};

export const ROTULO_RESULTADO: Record<ResultadoChamado, string> = {
  RESOLVIDO: "Resolvido",
  PROVISORIO: "Resolvido provisoriamente",
  NAO_RESOLVIDO: "Não resolvido",
};

export const CLASSE_RESULTADO: Record<ResultadoChamado, string> = {
  RESOLVIDO: "chamado-prazo-CUMPRIDO",
  PROVISORIO: "chamado-prazo-VENCENDO",
  NAO_RESOLVIDO: "chamado-prazo-ATRASADO",
};

export const ROTULO_ITEM: Record<ResultadoItem, string> = {
  C: "Conforme",
  NC: "Não conforme",
  PC: "Parcialmente conforme",
  NA: "Não se aplica",
};

/** Papel nas Manutenções Integradas: o cliente é o "operacional". */
export const ROTULO_PAPEL_MANUTENCAO: Record<Perfil, string> = {
  MASTER: "Master",
  ADMIN: "Administrador",
  CLIENTE: "Operacional",
  TECNICO: "Técnico",
};

/** Duração em dias, horas e minutos: 1,5 → "1 h 30 min"; 26 → "1 dia 2 h"; 72 → "3 dias". O mesmo texto do servidor (texto_horas). */
export function horas(h: number): string {
  const total = Math.round(Math.abs(h) * 60);
  const dias = Math.floor(total / 1440);
  const hh = Math.floor((total % 1440) / 60);
  const mm = total % 60;
  const partes = [];
  if (dias) partes.push(dias === 1 ? "1 dia" : `${dias} dias`);
  if (hh) partes.push(`${hh} h`);
  if (mm || !total) partes.push(`${mm} min`);
  return partes.join(" ");
}

/** Prazo definido em horas: 12 → "12 h"; 24 → "1 dia (24 h)". */
export function prazoHoras(h: number): string {
  return h < 24 ? `${h} h` : `${horas(h)} (${h} h)`;
}

/** Texto curto do prazo de um chamado ainda sem diagnóstico. */
export function textoPrazo(situacao: SituacaoPrazo, restantes: number | null, diagnostico: number | null): string {
  if (situacao === "ATRASADO" && restantes !== null) return `atrasado há ${horas(restantes)}`;
  if ((situacao === "NO_PRAZO" || situacao === "VENCENDO") && restantes !== null) return `restam ${horas(restantes)}`;
  if ((situacao === "CUMPRIDO" || situacao === "CUMPRIDO_COM_ATRASO") && diagnostico !== null)
    return `diagnóstico em ${horas(diagnostico)}`;
  return "";
}

/** Data e hora local no formato do <input type="datetime-local"> (yyyy-mm-ddThh:mm). */
export function agoraLocal(): string {
  return paraInputLocal(new Date().toISOString());
}

/** Data e hora da API ("2026-10-21T08:30:00", hora local) ou ISO completo no formato do <input type="datetime-local">. */
export function paraInputLocal(valor: string): string {
  const d = new Date(valor);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const ROTULO_PREVENTIVA: Record<SituacaoPreventiva, string> = {
  PROGRAMADA: "Programada",
  NA_JANELA: "Para realizar agora",
  ATRASADA: "Atrasada",
  REALIZADA: "Realizada no prazo",
  REALIZADA_COM_ATRASO: "Realizada com atraso",
  NAO_REALIZADA: "Não realizada",
};

/** Cor do selo da preventiva (reaproveita as cores do prazo dos chamados). */
export const CLASSE_PREVENTIVA: Record<SituacaoPreventiva, string> = {
  PROGRAMADA: "prev-programada",
  NA_JANELA: "chamado-prazo-VENCENDO",
  ATRASADA: "chamado-prazo-ATRASADO",
  REALIZADA: "chamado-prazo-CUMPRIDO",
  REALIZADA_COM_ATRASO: "chamado-prazo-CUMPRIDO_COM_ATRASO",
  NAO_REALIZADA: "chamado-prazo-SUSPENSO",
};

export const ROTULO_UNIDADE_PERIODO: Record<UnidadePeriodo, string> = { DIAS: "dias", SEMANAS: "semanas", MESES: "meses" };

/** "faltam 3 dias", "é hoje", "há 5 dias", a partir dos dias até a data prevista. */
export function textoDias(dias: number): string {
  if (dias === 0) return "é hoje";
  const n = Math.abs(dias);
  return dias > 0 ? `faltam ${n} ${n === 1 ? "dia" : "dias"}` : `há ${n} ${n === 1 ? "dia" : "dias"}`;
}
