import type {
  AcessoModulo,
  NivelHierarquia,
  PessoaHierarquia,
  Setor,
  TipoSetor,
  CargoUsuario,
  RegistroConselho,
  Analise,
  AnexoOficio,
  Anexo,
  AnexoLixeira,
  Atividade,
  Chamado,
  ChamadoDetalhe,
  EmpresaManutencao,
  FiltrosChamado,
  Interacao,
  PainelManutencao,
  QuadroChamados,
  RelatorioTecnico,
  TipoSolicitacao,
  Destinatario,
  Feriado,
  Filtros,
  FiltrosAtividade,
  FiltrosOficio,
  Modulo,
  ModuloDisponivel,
  Oficio,
  OficioDetalhe,
  OficioDisponivel,
  Pagina,
  Prazos,
  ResumoManutencao,
  Resumo,
  SolicitacaoExclusao,
  StatusOficio,
  StatusSolicitacao,
  TipoAnexo,
  TipoInfo,
  TipoOficio,
  Token,
  Usuario,
  VerificacaoArquivos,
} from "../types";
import type {
  Avisos, Cronograma, FiltrosPreventiva, ItemChecklist, ModeloPlano, PaginaPreventivas, PlanoPreventiva, Preventiva,
  ResultadoChamado, SituacaoEquipamento, Unidade,
} from "../types";
import type {
  Assinante, CamposDocumento, Documento, EtapaDocumento, ModeloDocumento, ModeloEntrada, PaginaDocumentos,
  PastaDocumento, QuadroDocumentos, StatusDocumento, Timbrado, TipoDocumento, VerificacaoDocumento,
} from "../types";
import type {
  ArquivoAcervoDetalhe, LinhaListaMestra, LinhaMapaAcervo, PaginaAcervo, ResultadoConstrucao, ResumoAcervo,
  SituacaoArquivo,
} from "../types";
import type { IntegracaoVisaoClinica, ModuloVisaoClinica } from "../types";
import { api, requisicao } from "./client";

const json = (corpo: unknown) => JSON.stringify(corpo);

// ---------- autenticação ----------

export const login = (usuario: string, senha: string) =>
  api<Token>("/auth/login", {
    method: "POST",
    body: new URLSearchParams({ username: usuario, password: senha }),
  });

export const eu = () => api<Usuario>("/auth/me");

/** Avisa a saída (com a integração ligada, encerra também as sessões na Visão Clínica). Fetch direto, com o token
 * que estava valendo: não passa pelo aviso de sessão expirada e termina mesmo se a página mudar logo depois. */
export const avisarSaida = (token: string) =>
  fetch("/api/auth/sair", { method: "POST", headers: { Authorization: `Bearer ${token}` }, keepalive: true })
    .then(() => undefined, () => undefined);

/** Conclui o primeiro acesso: nova senha (se a atual é provisória), registro no conselho (se o cargo exige) e CPF
 * (se o cadastro não tem). */
export const concluirPrimeiroAcesso = (dados: {
  senha_atual?: string;
  senha_nova?: string;
  registro?: RegistroConselho;
  cpf?: string;
}) => api<Token>("/auth/primeiro-acesso", { method: "POST", body: json(dados) });

/** Troca a própria senha (encerra as outras sessões; devolve um token novo). */
export const trocarMinhaSenha = (senha_atual: string, senha_nova: string) =>
  api<Token>("/auth/senha", { method: "POST", body: json({ senha_atual, senha_nova }) });

/** O próprio registro no conselho (os três vazios apagam, se o cargo não exige). */
export const atualizarMeuRegistro = (registro: RegistroConselho) =>
  api<Usuario>("/auth/registro", { method: "PUT", body: json(registro) });

// ---------- ofícios ----------

export interface OficioForm {
  numero: string;
  data_oficio: string;
  tipo: TipoOficio;
  protocolo: string | null;
  destinatario_tipo: Destinatario | null;
  destinatario_setor: string | null;
  observacao: string | null;
  dono_id?: number | null;
}

export const listarOficios = (filtros: FiltrosOficio) =>
  api<Pagina<Oficio>>("/oficios", { params: { ...filtros } });

export const buscarOficio = (id: number) => api<OficioDetalhe>(`/oficios/${id}`);

export const criarOficio = (dados: OficioForm) =>
  api<OficioDetalhe>("/oficios", { method: "POST", body: json(dados) });

export const atualizarOficio = (id: number, dados: Partial<OficioForm>) =>
  api<OficioDetalhe>(`/oficios/${id}`, { method: "PATCH", body: json(dados) });

export const alterarStatus = (
  id: number,
  dados: {
    status: StatusOficio;
    data_resposta?: string | null;
    data_recebimento?: string | null;
    observacao?: string | null;
  },
) => api<OficioDetalhe>(`/oficios/${id}/status`, { method: "PATCH", body: json(dados) });

// Correções do admin/master
export const corrigirResposta = (
  id: number,
  dados: { status?: "CONFIRMADO" | "NAO_CONFIRMADO"; data_resposta?: string; observacao?: string | null },
) => api<OficioDetalhe>(`/oficios/${id}/resposta`, { method: "PATCH", body: json(dados) });

export const corrigirRecebimento = (id: number, dados: { data_recebimento?: string; observacao?: string | null }) =>
  api<OficioDetalhe>(`/oficios/${id}/recebimento`, { method: "PATCH", body: json(dados) });

export const desfazerEtapa = (id: number, motivo: string) =>
  api<OficioDetalhe>(`/oficios/${id}/desfazer`, { method: "POST", body: json({ motivo }) });

export const excluirOficio = (id: number) => api<void>(`/oficios/${id}`, { method: "DELETE" });

export const resumo = (dono_id?: number) => api<Resumo>("/dashboard/resumo", { params: { dono_id } });

export const prazos = () => api<Prazos>("/dashboard/prazos");

export const analise = (filtros: Filtros) => api<Analise>("/dashboard/analise", { params: { ...filtros } });

/** Baixa o relatório do painel (mesmos filtros) e devolve o arquivo pronto para salvar. */
export async function exportarPainel(formato: "xlsx" | "pdf", filtros: Filtros) {
  return comNome(await requisicao("/dashboard/exportar", { params: { ...filtros, formato } }), formato, "oficios");
}

/** Arquivo gerado pelo servidor, com o nome que ele deu (ou o padrão). */
async function comNome(resposta: Response, formato: "xlsx" | "pdf", padrao: string) {
  const nome = /filename="([^"]+)"/.exec(resposta.headers.get("Content-Disposition") ?? "")?.[1];
  const tipo =
    formato === "pdf" ? "application/pdf" : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  return { blob: new Blob([await resposta.arrayBuffer()], { type: tipo }), nome: nome ?? `${padrao}.${formato}` };
}

// ---------- anexos ----------

/** historicoId é obrigatório para RESPOSTA: liga a evidência ao evento de resposta. */
export function enviarAnexo(oficioId: number, tipo: TipoAnexo, arquivo: File, historicoId?: number) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  return api<Anexo>(`/oficios/${oficioId}/anexos/${tipo}`, {
    method: "POST",
    body: corpo,
    params: { historico_id: historicoId },
  });
}

export const excluirAnexo = (id: number) => api<void>(`/anexos/${id}`, { method: "DELETE" });

/**
 * Baixa o arquivo com o token e devolve um blob — links <a href> comuns não levam o token.
 * Pede o conteúdo "bruto" (octet-stream) porque o Edge intercepta respostas application/pdf
 * vindas de fetch e entrega corpo vazio; o tipo certo é remontado a partir do cadastro do anexo.
 */
export async function baixarAnexo(anexo: Anexo): Promise<Blob> {
  const resposta = await requisicao(`/anexos/${anexo.id}/download`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: anexo.mime_type });
}

// ---------- lixeira de anexos e verificação dos arquivos (admin/master) ----------

export const listarLixeira = (oficioId?: number) =>
  api<AnexoLixeira[]>("/lixeira", { params: { oficio_id: oficioId } });

export const restaurarDaLixeira = (id: number) => api<void>(`/lixeira/${id}/restaurar`, { method: "POST" });

export const apagarDaLixeira = (id: number) => api<void>(`/lixeira/${id}`, { method: "DELETE" });

export async function baixarDaLixeira(item: AnexoLixeira): Promise<Blob> {
  const resposta = await requisicao(`/lixeira/${item.id}/download`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: item.mime_type });
}

export const ultimaVerificacao = () => api<VerificacaoArquivos>("/arquivos/verificacao");

export const verificarArquivos = () => api<VerificacaoArquivos>("/arquivos/verificacao", { method: "POST" });

// ---------- tipos de ofício ----------

export const listarTipos = () => api<TipoInfo[]>("/tipos");

export const criarTipo = (dados: { nome: string; nome_curto: string | null; exige_entrega: boolean }) =>
  api<TipoInfo>("/tipos", { method: "POST", body: json(dados) });

export const atualizarTipo = (
  codigo: string,
  dados: Partial<Pick<TipoInfo, "nome" | "nome_curto" | "exige_entrega" | "ativo" | "ordem">>,
) => api<TipoInfo>(`/tipos/${codigo}`, { method: "PATCH", body: json(dados) });

export const excluirTipo = (codigo: string) => api<void>(`/tipos/${codigo}`, { method: "DELETE" });

/** Setores/destinos já usados com esse destinatário, para sugerir ao digitar. */
export const sugestoesSetor = (destinatario: Destinatario) =>
  api<string[]>("/oficios/setores", { params: { destinatario_tipo: destinatario } });

// ---------- setores e hierarquia (2.8) ----------

export const listarSetores = () => api<Setor[]>("/setores");
export const criarSetor = (dados: { nome: string; tipo: TipoSetor; pai_id: number | null; ordem?: number }) =>
  api<Setor>("/setores", { method: "POST", body: json(dados) });
/** `pai_id` 0: vira raiz */
export const alterarSetor = (id: number, dados: Partial<{ nome: string; tipo: TipoSetor; pai_id: number; ordem: number; ativo: boolean }>) =>
  api<Setor>(`/setores/${id}`, { method: "PATCH", body: json(dados) });
export const excluirSetor = (id: number) => api<void>(`/setores/${id}`, { method: "DELETE" });
export const listarPessoasHierarquia = () => api<PessoaHierarquia[]>("/setores/pessoas");
/** `nivel` null: o do cargo */
export const definirHierarquia = (usuarioId: number, dados: { setor_id: number | null; nivel: NivelHierarquia | null }) =>
  api<PessoaHierarquia>(`/setores/pessoas/${usuarioId}`, { method: "PUT", body: json(dados) });

// ---------- usuários ----------

/** `modulo` filtra quem tem acesso a ele (o MASTER sempre tem). */
export const listarUsuarios = (modulo?: Modulo) =>
  api<Usuario[]>(`/usuarios${modulo ? `?modulo=${modulo}` : ""}`);

/** Cargos da unidade, na ordem do campo de seleção (quem cadastra usuários). */
export const listarCargos = () => api<CargoUsuario[]>("/usuarios/cargos");

/** Renomeia um cargo (só o MASTER). Nome vazio volta ao padrão. */
export const renomearCargo = (valor: string, rotulo: string) =>
  api<CargoUsuario>(`/usuarios/cargos/${encodeURIComponent(valor)}`, { method: "PUT", body: json({ rotulo }) });

export const criarUsuario = (dados: {
  nome: string;
  login: string;
  senha: string;
  master?: boolean;
  /** Código do cargo; null: sem cargo */
  cargo?: string | null;
  matricula?: string;
  cpf?: string;
  /** Opcional: se o cargo exige e ficar vazio, a pessoa informa no primeiro acesso */
  registro?: RegistroConselho;
  /** Os da Visão Clínica (VC_*) só o MASTER libera */
  modulos: AcessoModulo[];
}) => api<Usuario>("/usuarios", { method: "POST", body: json(dados) });

// ---------- módulos ----------

export const listarModulos = () => api<ModuloDisponivel[]>("/modulos");

// ---------- Visão Clínica (login único) ----------

export const integracaoVisaoClinica = () => api<IntegracaoVisaoClinica>("/integracao/visao-clinica");

/** Passe de entrada (60 s, uso único): o navegador vai para o endereço devolvido e já entra lá. */
export const entrarNaVisaoClinica = (destino?: ModuloVisaoClinica) =>
  api<{ url: string }>("/integracao/visao-clinica/entrar", { method: "POST", body: json({ destino }) });

// ---------- Manutenções Integradas (helpdesk) ----------

export const resumoManutencao = () => api<ResumoManutencao>("/manutencao/resumo");

export const painelManutencao = () => api<PainelManutencao>("/manutencao/painel");

export const listarEmpresas = (ativas = false) =>
  api<EmpresaManutencao[]>("/manutencao/empresas", { params: { ativas: ativas || undefined } });

export const criarEmpresa = (dados: { nome: string; descricao?: string | null; prazo_horas: number }) =>
  api<EmpresaManutencao>("/manutencao/empresas", { method: "POST", body: json(dados) });

export const atualizarEmpresa = (
  id: number,
  dados: Partial<{ nome: string; descricao: string | null; prazo_horas: number; ativo: boolean }>,
) => api<EmpresaManutencao>(`/manutencao/empresas/${id}`, { method: "PATCH", body: json(dados) });

export const excluirEmpresa = (id: number) => api<void>(`/manutencao/empresas/${id}`, { method: "DELETE" });

export const listarChamados = (f: FiltrosChamado) =>
  api<Pagina<Chamado>>("/manutencao/chamados", { params: { ...f, por_pagina: 20 } });

export const verChamado = (id: number) => api<ChamadoDetalhe>(`/manutencao/chamados/${id}`);

export const abrirChamado = (dados: {
  empresa_id: number;
  titulo: string;
  descricao: string;
  local?: string | null;
  equipamento?: string | null;
  ocorrido_em?: string | null;
}) => api<ChamadoDetalhe>("/manutencao/chamados", { method: "POST", body: json(dados) });

export const quadroChamados = (f: { meus?: boolean; empresa_id?: number; dias?: number }) =>
  api<QuadroChamados>("/manutencao/quadro", { params: { meus: f.meus || undefined, empresa_id: f.empresa_id, dias: f.dias } });

export const tiposSolicitacao = () => api<TipoSolicitacao[]>("/manutencao/tipos-solicitacao");

/** Solicitação de peças ou equipamentos: cadastra um ofício no Planner ligado ao chamado. */
export const solicitarPecas = (
  id: number,
  dados: {
    tipo: string;
    numero: string;
    data_oficio: string;
    protocolo?: string | null;
    destinatario_tipo?: Destinatario | null;
    destinatario_setor?: string | null;
    itens: string;
  },
) => api<ChamadoDetalhe>(`/manutencao/chamados/${id}/oficios`, { method: "POST", body: json(dados) });

/** Ofícios que já existem no Planner (na visibilidade de quem consulta) e ainda não têm chamado. */
export const oficiosDisponiveis = (busca: string) =>
  api<OficioDisponivel[]>("/manutencao/oficios-disponiveis", { params: { busca: busca || undefined } });

export const vincularOficio = (id: number, oficioId: number) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/oficios/${oficioId}`, { method: "PUT" });

export const desvincularOficio = (id: number, oficioId: number) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/oficios/${oficioId}`, { method: "DELETE" });

export const assumirChamado = (id: number) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/assumir`, { method: "POST" });

/** Comentário ou resposta técnica (diagnóstico), com arquivo opcional. */
export function responderChamado(
  id: number,
  dados: { texto?: string; diagnostico?: boolean; diagnosticado_em?: string; arquivo?: File | null },
) {
  const corpo = new FormData();
  if (dados.texto) corpo.append("texto", dados.texto);
  if (dados.diagnostico) corpo.append("diagnostico", "true");
  if (dados.diagnostico && dados.diagnosticado_em) corpo.append("diagnosticado_em", dados.diagnosticado_em);
  if (dados.arquivo) corpo.append("arquivo", dados.arquivo);
  return api<ChamadoDetalhe>(`/manutencao/chamados/${id}/interacoes`, { method: "POST", body: corpo });
}

export type RelatorioForm = Omit<
  RelatorioTecnico,
  "id" | "codigo" | "chamado_id" | "tecnico" | "empresa" | "criado_em" | "atendido_em"
> & { atendido_em?: string | null };

export const criarRelatorio = (id: number, dados: RelatorioForm) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/relatorios`, { method: "POST", body: json(dados) });

/** Corrige a data e a hora do diagnóstico (fica registrado na linha do tempo). */
export const corrigirDiagnostico = (id: number, diagnosticado_em: string, motivo?: string) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/diagnostico`, {
    method: "PATCH",
    body: json({ diagnosticado_em, motivo: motivo || null }),
  });

/** Edita uma resposta técnica (diagnóstico ou complemento): data e hora e resumo. */
export const editarResposta = (interacaoId: number, dados: { ocorrido_em?: string; texto?: string; motivo?: string }) =>
  api<ChamadoDetalhe>(`/manutencao/interacoes/${interacaoId}`, { method: "PATCH", body: json(dados) });

/** Edita o relatório técnico (só os campos enviados). */
export const editarRelatorio = (
  relatorioId: number,
  dados: Partial<Omit<RelatorioForm, "atendido_em">> & { atendido_em?: string; motivo?: string },
) => api<ChamadoDetalhe>(`/manutencao/relatorios/${relatorioId}`, { method: "PATCH", body: json(dados) });

/** Anexa ou substitui o relatório externo de uma resposta técnica ou de um relatório. */
export function anexarRelatorioExterno(interacaoId: number, arquivo: File, motivo?: string) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  if (motivo) corpo.append("motivo", motivo);
  return api<ChamadoDetalhe>(`/manutencao/interacoes/${interacaoId}/arquivo`, { method: "PUT", body: corpo });
}

export interface ConclusaoForm {
  texto: string;
  resultado: ResultadoChamado;
  situacao_final: SituacaoEquipamento | null;
  pendencias: string | null;
  concluido_em: string | null;
}

export const concluirChamado = (id: number, dados: ConclusaoForm) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/concluir`, { method: "POST", body: json(dados) });

export const reabrirChamado = (id: number, motivo: string) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/reabrir`, { method: "POST", body: json({ motivo }) });

export const cancelarChamado = (id: number, motivo: string) =>
  api<ChamadoDetalhe>(`/manutencao/chamados/${id}/cancelar`, { method: "POST", body: json({ motivo }) });

export async function baixarArquivoInteracao(i: Interacao): Promise<Blob> {
  const resposta = await requisicao(`/manutencao/interacoes/${i.id}/arquivo`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: i.arquivo_mime ?? "application/octet-stream" });
}

/** Documento do ofício de peças/equipamentos (anexado no Planner), baixado pelo chamado. */
export async function baixarAnexoOficio(chamadoId: number, anexo: AnexoOficio): Promise<Blob> {
  const resposta = await requisicao(`/manutencao/chamados/${chamadoId}/oficios/anexos/${anexo.id}`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: anexo.mime_type });
}

export async function baixarRelatorioPdf(relatorioId: number): Promise<Blob> {
  const resposta = await requisicao(`/manutencao/relatorios/${relatorioId}/pdf`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: "application/pdf" });
}

/** O chamado inteiro num PDF: prazos, diagnóstico, peças, conclusão, fotos e os relatórios externos no fim. */
export const baixarRelatorioAtendimento = async (chamadoId: number) =>
  comNome(await requisicao(`/manutencao/chamados/${chamadoId}/relatorio`, { params: { bruto: true } }), "pdf", "atendimento");

export const atualizarUsuario = (
  id: number,
  dados: Partial<{
    nome: string;
    login: string;
    senha: string;
    master: boolean;
    /** Código do cargo; null apaga; ausente mantém */
    cargo: string | null;
    matricula: string;
    cpf: string;
    /** Ausente mantém; os três vazios apagam */
    registro: RegistroConselho;
    /** Pede (ou dispensa) a troca da senha no próximo acesso */
    exigir_troca_senha: boolean;
    modulos: AcessoModulo[];
    ativo: boolean;
  }>,
) => api<Usuario>(`/usuarios/${id}`, { method: "PATCH", body: json(dados) });

// ---------- feriados ----------

export const listarFeriados = (ano?: number) => api<Feriado[]>("/feriados", { params: { ano } });

export const criarFeriado = (dados: { data: string; descricao: string }) =>
  api<Feriado>("/feriados", { method: "POST", body: json(dados) });

export const gerarFeriadosNacionais = (ano: number) =>
  api<Feriado[]>(`/feriados/nacionais/${ano}`, { method: "POST" });

export const excluirFeriado = (id: number) => api<void>(`/feriados/${id}`, { method: "DELETE" });

// ---------- pedidos de exclusão ----------

export const solicitarExclusao = (oficioId: number, motivo: string) =>
  api<SolicitacaoExclusao>(`/oficios/${oficioId}/exclusao`, { method: "POST", body: json({ motivo }) });

export const cancelarExclusao = (oficioId: number) =>
  api<void>(`/oficios/${oficioId}/exclusao`, { method: "DELETE" });

export const listarExclusoes = (status?: StatusSolicitacao) =>
  api<SolicitacaoExclusao[]>("/exclusoes", { params: { status } });

export const exclusoesPendentes = () => api<{ total: number }>("/exclusoes/pendentes");

export const aprovarExclusao = (id: number, resposta?: string) =>
  api<void>(`/exclusoes/${id}/aprovar`, { method: "POST", body: json({ resposta: resposta || null }) });

export const recusarExclusao = (id: number, resposta: string) =>
  api<SolicitacaoExclusao>(`/exclusoes/${id}/recusar`, { method: "POST", body: json({ resposta }) });

// ---------- registro de atividades ----------

export const listarAtividades = (filtros: FiltrosAtividade) =>
  api<Pagina<Atividade>>("/auditoria", { params: { ...filtros } });

// ---------- Manutenção preventiva, avisos internos e unidade ----------

export const unidadeDoServidor = () => api<Unidade>("/unidade");

export const avisosManutencao = () => api<Avisos>("/manutencao/avisos");

export const listarPlanosPreventiva = () => api<PlanoPreventiva[]>("/manutencao/planos-preventiva");

export type PlanoForm = Pick<
  PlanoPreventiva,
  "titulo" | "descricao" | "local" | "equipamento" | "intervalo" | "unidade" | "inicio" | "tolerancia_dias" | "itens"
  | "dia_util"
>;

export const criarPlanoPreventiva = (dados: PlanoForm & { empresa_id: number }) =>
  api<PlanoPreventiva>("/manutencao/planos-preventiva", { method: "POST", body: json(dados) });

export const atualizarPlanoPreventiva = (id: number, dados: Partial<PlanoForm & { ativo: boolean }>) =>
  api<PlanoPreventiva>(`/manutencao/planos-preventiva/${id}`, { method: "PATCH", body: json(dados) });

export const excluirPlanoPreventiva = (id: number) =>
  api<void>(`/manutencao/planos-preventiva/${id}`, { method: "DELETE" });

export const listarPreventivas = (f: FiltrosPreventiva) =>
  api<PaginaPreventivas>("/manutencao/preventivas", {
    params: { ...f, aguardando_ateste: f.aguardando_ateste || undefined },
  });

/** Registra a realização da preventiva, com a evidência (arquivo) opcional. */
export function realizarPreventiva(
  id: number,
  dados: {
    realizada_em: string; executor?: string; observacao?: string; checklist?: ItemChecklist[]; arquivo?: File | null;
  },
) {
  const corpo = new FormData();
  corpo.append("realizada_em", dados.realizada_em);
  if (dados.executor) corpo.append("executor", dados.executor);
  if (dados.observacao) corpo.append("observacao", dados.observacao);
  if (dados.checklist?.length) corpo.append("checklist", json(dados.checklist));
  if (dados.arquivo) corpo.append("arquivo", dados.arquivo);
  return api<Preventiva>(`/manutencao/preventivas/${id}/realizar`, { method: "POST", body: corpo });
}

export const atestarPreventiva = (id: number, observacao?: string) =>
  api<Preventiva>(`/manutencao/preventivas/${id}/atestar`, {
    method: "POST",
    body: json({ observacao: observacao || null }),
  });

export const preventivaNaoRealizada = (id: number, motivo: string) =>
  api<Preventiva>(`/manutencao/preventivas/${id}/nao-realizada`, { method: "POST", body: json({ motivo }) });

export const reabrirPreventiva = (id: number) =>
  api<Preventiva>(`/manutencao/preventivas/${id}/reabrir`, { method: "POST" });

/** Muda a data de uma preventiva programada; a data do cronograma e o motivo ficam guardados. */
export const reagendarPreventiva = (id: number, dados: { data: string; motivo: string }) =>
  api<Preventiva>(`/manutencao/preventivas/${id}/reagendar`, { method: "POST", body: json(dados) });

/** Ordem de serviço (programada) ou comprovante (já registrada), em PDF. */
export const baixarFichaPreventiva = async (p: Preventiva) =>
  comNome(await requisicao(`/manutencao/preventivas/${p.id}/ficha`), "pdf", `preventiva-${p.codigo}`);

/** Relatório do período, com os mesmos filtros da agenda. */
export const exportarPreventivas = async (formato: "xlsx" | "pdf", f: FiltrosPreventiva) =>
  comNome(await requisicao("/manutencao/preventivas/relatorio", {
    params: { ...f, aguardando_ateste: f.aguardando_ateste || undefined, formato },
  }), formato, "preventivas");

export const verCronograma = (f: { ano: number; empresa_id?: number }) =>
  api<Cronograma>("/manutencao/cronograma", { params: f });

export const exportarCronograma = async (formato: "xlsx" | "pdf", f: { ano: number; empresa_id?: number }) =>
  comNome(await requisicao("/manutencao/cronograma/relatorio", { params: { ...f, formato } }), formato,
    `cronograma-preventivas-${f.ano}`);

export const modelosPreventiva = () => api<ModeloPlano[]>("/manutencao/modelos-preventiva");

export async function baixarEvidenciaPreventiva(p: Preventiva): Promise<Blob> {
  const resposta = await requisicao(`/manutencao/preventivas/${p.id}/arquivo`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: p.arquivo_mime ?? "application/octet-stream" });
}

// ---------- Documentos (planner dos documentos redigidos no app) ----------

/** Filtros comuns à lista e ao quadro. prazo: com_prazo, alerta (vencidos ou vencendo) ou atrasados. */
export type FiltrosDocumentos = {
  escopo?: "meus" | "assinar" | "todos";
  tipo?: TipoDocumento;
  status?: StatusDocumento;
  etapa?: EtapaDocumento;
  /** 0: sem pasta */
  pasta_id?: number;
  prazo?: "com_prazo" | "alerta" | "atrasados";
  busca?: string;
};

export const listarDocumentos = (params: FiltrosDocumentos & {
  ordem?: "recentes" | "prazo"; pagina?: number;
} = {}) => api<PaginaDocumentos>("/documentos", { params });
export const quadroDocumentos = (params: FiltrosDocumentos = {}) =>
  api<QuadroDocumentos>("/documentos/quadro", { params });
export const resumoDocumentos = () => api<{ para_assinar: number; prazos: number }>("/documentos/resumo");
/** Quem pode dar o De acordo (quem está acima primeiro) ou, com "aprovador", os diretores que assinam por último. */
export const listarAssinantes = (papel: "validador" | "aprovador" = "validador") =>
  api<Assinante[]>("/documentos/assinantes", { params: { papel } });
export const obterDocumento = (id: number) => api<Documento>(`/documentos/${id}`);
export const criarDocumento = (tipo: TipoDocumento, extra: { pasta_id?: number; prazo?: string } = {}) =>
  api<Documento>("/documentos", { method: "POST", body: json({ tipo, ...extra }) });
export const organizarDocumento = (id: number, dados: { pasta_id?: number | null; prazo?: string | null }) =>
  api<Documento>(`/documentos/${id}/organizacao`, { method: "PATCH", body: json(dados) });
export const concluirDocumento = (id: number) => api<Documento>(`/documentos/${id}/concluir`, { method: "POST" });
export const reabrirDocumento = (id: number) => api<Documento>(`/documentos/${id}/reabrir`, { method: "POST" });

// modelos de documento e pastas (o administrador do módulo cadastra)
export const listarModelos = () => api<ModeloDocumento[]>("/documentos/modelos");
export const criarModelo = (dados: ModeloEntrada) =>
  api<ModeloDocumento>("/documentos/modelos", { method: "POST", body: json(dados) });
export const atualizarModelo = (codigo: string, dados: Partial<ModeloEntrada>) =>
  api<ModeloDocumento>(`/documentos/modelos/${codigo}`, { method: "PATCH", body: json(dados) });
export const excluirModelo = (codigo: string) => api<void>(`/documentos/modelos/${codigo}`, { method: "DELETE" });
/** PDF de exemplo do modelo, sem salvar nada. */
export async function previaModelo(dados: ModeloEntrada): Promise<Blob> {
  const resposta = await requisicao("/documentos/modelos/previa", { method: "POST", body: json(dados) });
  return new Blob([await resposta.arrayBuffer()], { type: "application/pdf" });
}
export const listarPastas = () => api<PastaDocumento[]>("/documentos/pastas");
export const criarPasta = (dados: { nome: string; descricao?: string | null; pai_id?: number | null }) =>
  api<PastaDocumento>("/documentos/pastas", { method: "POST", body: json(dados) });
export const atualizarPasta = (id: number, dados: {
  nome?: string; descricao?: string | null; ativo?: boolean; pai_id?: number | null;
}) => api<PastaDocumento>(`/documentos/pastas/${id}`, { method: "PATCH", body: json(dados) });
export const excluirPasta = (id: number) => api<void>(`/documentos/pastas/${id}`, { method: "DELETE" });
export const salvarDocumento = (id: number, dados: Partial<CamposDocumento>) =>
  api<Documento>(`/documentos/${id}`, { method: "PATCH", body: json(dados) });
export const descartarDocumento = (id: number) => api<void>(`/documentos/${id}`, { method: "DELETE" });
export const duplicarDocumento = (id: number) => api<Documento>(`/documentos/${id}/duplicar`, { method: "POST" });
export const emitirDocumento = (id: number) => api<Documento>(`/documentos/${id}/emitir`, { method: "POST" });
export const assinarDocumento = (id: number, senha: string) =>
  api<Documento>(`/documentos/${id}/assinar`, { method: "POST", body: json({ senha }) });
/** PDF assinado no portal GOV.BR (o servidor confere o certificado e se é o mesmo documento). */
export function enviarAssinado(id: number, arquivo: File) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  return api<Documento>(`/documentos/${id}/assinado`, { method: "POST", body: corpo });
}
export async function pdfAssinado(id: number): Promise<Blob> {
  const resposta = await requisicao(`/documentos/${id}/pdf`, { params: { bruto: true, assinado: true } });
  return new Blob([await resposta.arrayBuffer()], { type: "application/pdf" });
}
export const cancelarDocumento = (id: number, motivo: string) =>
  api<Documento>(`/documentos/${id}/cancelar`, { method: "POST", body: json({ motivo }) });
/** Pede o conteúdo "bruto" (octet-stream) porque o Edge intercepta respostas application/pdf vindas do fetch. */
export async function pdfDocumento(id: number): Promise<Blob> {
  const resposta = await requisicao(`/documentos/${id}/pdf`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: "application/pdf" });
}
/** PDF do documento que gerou um ofício do Planner (para quem acompanha o ofício, mesmo sem o módulo Documentos). */
export async function pdfDocumentoDoOficio(oficioId: number): Promise<Blob> {
  const resposta = await requisicao(`/oficios/${oficioId}/documento/pdf`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: "application/pdf" });
}
export const obterTimbrado = () => api<Timbrado>("/documentos/timbrado");
export async function imagemTimbrado(parte: "cabecalho" | "fundo"): Promise<Blob> {
  const resposta = await requisicao(`/documentos/timbrado/${parte}`);
  return new Blob([await resposta.arrayBuffer()], { type: resposta.headers.get("Content-Type") ?? "image/png" });
}
export function enviarTimbrado(parte: "cabecalho" | "fundo", arquivo: File) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  return api<Timbrado>(`/documentos/timbrado/${parte}`, { method: "PUT", body: corpo });
}
export const removerTimbrado = (parte: "cabecalho" | "fundo") =>
  api<Timbrado>(`/documentos/timbrado/${parte}`, { method: "DELETE" });
export const verificarDocumento = (codigo: string) =>
  api<VerificacaoDocumento>(`/publico/verificar/${encodeURIComponent(codigo)}`);

// ---------- Acervo (arquivos da instituição e controle de documentos) ----------

/** pasta_id 0: sem pasta. revisao: vencidas, chegando (até N dias), alerta (as duas) ou sem_validade. */
export type FiltrosAcervo = {
  pasta_id?: number;
  subpastas?: boolean;
  busca?: string;
  tipo?: string;
  setor?: string;
  situacao?: SituacaoArquivo | "TODOS";
  revisao?: "vencidas" | "chegando" | "alerta" | "sem_validade";
  conferir?: boolean;
  /** Já construídos no app, a construir ou que ficam como arquivo */
  construcao?: "construidos" | "a_construir" | "ficam";
};
export type CamposArquivo = {
  titulo?: string; codigo?: string | null; tipo?: string | null; setor?: string | null; versao?: string | null;
  emissao?: string | null; validade?: string | null; pasta_id?: number | null; observacao?: string | null;
  conferido?: boolean;
};

export const listarAcervo = (params: FiltrosAcervo & {
  ordem?: "titulo" | "codigo" | "recentes" | "revisao"; pagina?: number; por_pagina?: number;
} = {}) => api<PaginaAcervo>("/documentos/acervo", { params });
export const resumoAcervo = () => api<ResumoAcervo>("/documentos/acervo/resumo");
export const listaMestra = () => api<LinhaListaMestra[]>("/documentos/acervo/lista-mestra");
export async function listaMestraExcel(): Promise<Blob> {
  const resposta = await requisicao("/documentos/acervo/lista-mestra.xlsx");
  return new Blob([await resposta.arrayBuffer()],
    { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}
export const obterArquivoAcervo = (id: number) => api<ArquivoAcervoDetalhe>(`/documentos/acervo/${id}`);

function formulario(arquivo: File, campos: Record<string, string | number | null | undefined>) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  for (const [k, v] of Object.entries(campos)) if (v !== null && v !== undefined && v !== "") corpo.append(k, String(v));
  return corpo;
}
/** Título, código, versão e datas que ficarem vazios saem do nome e do cabeçalho do arquivo. */
export const enviarAoAcervo = (arquivo: File, campos: Omit<CamposArquivo, "conferido"> = {}) =>
  api<ArquivoAcervoDetalhe>("/documentos/acervo", { method: "POST", body: formulario(arquivo, campos) });
export const alterarArquivoAcervo = (id: number, dados: CamposArquivo) =>
  api<ArquivoAcervoDetalhe>(`/documentos/acervo/${id}`, { method: "PATCH", body: json(dados) });
export const novaVersaoAcervo = (id: number, arquivo: File, campos: {
  versao?: string; emissao?: string; validade?: string; observacao?: string;
} = {}) => api<ArquivoAcervoDetalhe>(`/documentos/acervo/${id}/versao`, { method: "POST", body: formulario(arquivo, campos) });
export const tornarObsoleto = (id: number, motivo?: string) =>
  api<ArquivoAcervoDetalhe>(`/documentos/acervo/${id}/obsoleto`, { method: "POST", body: json({ motivo: motivo || null }) });
export const tornarVigente = (id: number) =>
  api<ArquivoAcervoDetalhe>(`/documentos/acervo/${id}/vigente`, { method: "POST" });
export const excluirArquivoAcervo = (id: number) => api<void>(`/documentos/acervo/${id}`, { method: "DELETE" });
/** Constrói o documento no app a partir do arquivo (rascunho da versão seguinte, na mesma pasta). */
export const construirNoApp = (id: number) =>
  api<ResultadoConstrucao>(`/documentos/acervo/${id}/construir`, { method: "POST" });
export const mapaAcervo = () => api<LinhaMapaAcervo[]>("/documentos/acervo/mapa");
export async function mapaAcervoExcel(): Promise<Blob> {
  const resposta = await requisicao("/documentos/acervo/mapa.xlsx");
  return new Blob([await resposta.arrayBuffer()],
    { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}
/** Imagem para o texto do documento: a resposta traz a linha "[imagem N]" para pôr no texto. */
export function enviarImagemDocumento(arquivo: File) {
  const corpo = new FormData();
  corpo.append("arquivo", arquivo);
  return api<{ id: number; linha: string; largura_px: number; altura_px: number }>("/documentos/imagens",
    { method: "POST", body: corpo });
}
/** O arquivo ("bruto": o Edge intercepta application/pdf vindo do fetch). */
export async function baixarArquivoAcervo(id: number, tipo = "application/octet-stream"): Promise<Blob> {
  const resposta = await requisicao(`/documentos/acervo/${id}/arquivo`, { params: { bruto: true } });
  return new Blob([await resposta.arrayBuffer()], { type: tipo });
}
