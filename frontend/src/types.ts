// Espelho dos schemas da API (backend/app/schemas.py).

/** TECNICO só existe nas Manutenções Integradas; lá o CLIENTE é o "operacional". */
export type Perfil = "MASTER" | "ADMIN" | "CLIENTE" | "TECNICO";
export type StatusSolicitacao = "PENDENTE" | "APROVADA" | "RECUSADA" | "CANCELADA";
export type StatusOficio =
  | "PENDENTE_RESPOSTA"
  | "CONFIRMADO"
  | "NAO_CONFIRMADO"
  | "PENDENTE_RECEBIMENTO" // ofício de itens: resposta confirmada, entrega ainda não
  | "RECEBIDO";
export type NivelAlerta = "NORMAL" | "ATENCAO" | "CRITICO";
export type TipoAnexo = "OFICIO" | "REFERENCIA" | "RESPOSTA" | "RECEBIMENTO";
/** Código de um tipo cadastrado (GET /api/tipos). Os tipos são cadastrados pelos administradores. */
export type TipoOficio = string;

export interface TipoInfo {
  codigo: TipoOficio;
  nome: string;
  nome_curto: string | null;
  exige_entrega: boolean;
  ativo: boolean;
  ordem: number;
  em_uso: number;
}
export type Destinatario = "SES" | "ACQUA" | "OUTROS";

export type Modulo = "OFICIOS" | "MANUTENCAO" | "DOCUMENTOS";
/** Módulos da Visão Clínica (login único) no mesmo cadastro de acessos. Só o MASTER libera; CLIENTE = usa;
 * ADMIN só em Auditorias = aprova os relatórios. Abrem pelo passe, não por uma rota daqui. */
export type ModuloVC = "VC_CLINICA" | "VC_FATURAMENTO" | "VC_AUDITORIAS";

/** Papel do usuário em um módulo (o MASTER aparece como MASTER em todos). */
export interface AcessoModulo {
  modulo: Modulo | ModuloVC;
  perfil: Perfil;
  /** Empresa do técnico (só TECNICO). */
  empresa_id?: number | null;
  empresa_nome?: string | null;
}

export interface Usuario {
  id: number;
  nome: string;
  login: string;
  /** Global: MASTER (acesso total) ou CLIENTE. O papel em cada módulo está em `modulos`. */
  perfil: Perfil;
  ativo: boolean;
  /** Código do cargo da unidade (não muda nunca); null: sem cargo definido */
  cargo: string | null;
  /** Nome do cargo: lista de usuários, menu e bloco de assinatura dos documentos */
  cargo_rotulo: string | null;
  matricula: string | null;
  /** O CPF (confere quem assinou pelo GOV.BR) nunca vem inteiro */
  cpf_mascarado: string | null;
  /** Registro no conselho de classe (CRO, COREN, CRM…) */
  conselho: string | null;
  conselho_numero: string | null;
  conselho_uf: string | null;
  /** O registro escrito: "COREN-MA 123456" */
  conselho_registro: string | null;
  /** Conselhos aceitos para o cargo (vazio: o cargo não exige registro) */
  conselhos_exigidos: string[];
  /** O cargo exige registro e o cadastro não tem: pedido no próximo acesso */
  conselho_pendente: boolean;
  /** O cadastro não tem o CPF: pedido no próximo acesso (2.10; o técnico terceirizado não precisa) */
  cpf_pendente: boolean;
  /** Senha provisória: troca obrigatória no próximo acesso */
  trocar_senha: boolean;
  /** Hierarquia (2.8): o setor da pessoa e o nível dela (o gravado ou o do cargo) */
  setor_id: number | null;
  setor_nome: string | null;
  nivel: NivelHierarquia | null;
  /** Só no /me: a pessoa vê o trabalho da equipe (supervisor para cima, com setor) */
  ve_equipe: boolean;
  modulos: AcessoModulo[];
}

/** Nível na hierarquia da unidade (2.8) */
export type NivelHierarquia = "AUXILIAR" | "SUPERVISOR" | "COORDENADOR" | "DIRETOR";
export type TipoSetor = "DIRETORIA" | "COORDENACAO" | "SETOR";

export interface Setor {
  id: number;
  nome: string;
  tipo: TipoSetor;
  pai_id: number | null;
  ordem: number;
  ativo: boolean;
  /** "Diretoria Administrativa › Coordenação de RH › Departamento Pessoal" */
  caminho: string;
  pessoas: number;
}

export interface PessoaHierarquia {
  id: number;
  nome: string;
  login: string;
  ativo: boolean;
  cargo_rotulo: string | null;
  setor_id: number | null;
  setor_caminho: string | null;
  /** O gravado (null: vale o do cargo) */
  nivel: NivelHierarquia | null;
  nivel_do_cargo: NivelHierarquia;
  nivel_efetivo: NivelHierarquia;
}

export type ModuloVisaoClinica = "clinica" | "faturamento" | "auditorias";

/** GET /integracao/visao-clinica: ligada no servidor e os cartões que a pessoa vê no Início. */
export interface IntegracaoVisaoClinica {
  ligada: boolean;
  modulos: { modulo: ModuloVisaoClinica; nome: string; descricao: string }[];
}

/** Cargo da unidade (GET /usuarios/cargos). Só identifica a pessoa: não dá acesso a nada. */
export interface CargoUsuario {
  /** Código gravado no usuário */
  valor: string;
  /** Nome mostrado (o dado pelo MASTER ou o padrão) */
  rotulo: string;
  /** Nome que vem no sistema (o MASTER pode voltar a ele) */
  rotulo_padrao: string;
  /** Só organiza o campo de seleção (um bloco por grupo) */
  grupo: string;
  /** Registro obrigatório nesses conselhos (o primeiro é o sugerido); vazio: não exige */
  conselhos: string[];
}

/** Registro no conselho de classe: os três juntos; os três vazios apagam. */
export interface RegistroConselho {
  conselho: string;
  numero: string;
  uf: string;
}

export interface ModuloDisponivel {
  modulo: Modulo;
  nome: string;
  descricao: string;
  rota: string;
  perfil: Perfil;
}

// ---------- Manutenções Integradas (helpdesk) ----------

export interface Referencia {
  id: number;
  nome: string;
}

export interface ResumoManutencao {
  modulo: Modulo;
  nome: string;
  perfil: Perfil;
  eh_admin: boolean;
  eh_tecnico: boolean;
  empresa: Referencia | null;
}

export interface EmpresaManutencao {
  id: number;
  nome: string;
  descricao: string | null;
  prazo_horas: number;
  ativo: boolean;
  tecnicos: number;
  chamados: number;
}

export type StatusChamado = "ABERTO" | "EM_ATENDIMENTO" | "CONCLUIDO" | "CANCELADO";
export type SituacaoPrazo = "NO_PRAZO" | "VENCENDO" | "ATRASADO" | "CUMPRIDO" | "CUMPRIDO_COM_ATRASO" | "SUSPENSO";
export type TipoInteracao =
  | "ABERTURA"
  | "COMENTARIO"
  | "DIAGNOSTICO"
  | "RELATORIO"
  | "ASSUMIDO"
  | "CONCLUSAO"
  | "REABERTURA"
  | "CANCELAMENTO"
  | "OFICIO"
  | "CORRECAO";
export type SituacaoEquipamento =
  | "OPERANDO"
  | "OPERANDO_COM_RESTRICAO"
  | "PARADO"
  | "AGUARDANDO_PECA"
  | "NAO_SE_APLICA";

export interface PrazoChamado {
  situacao: SituacaoPrazo;
  /** Horas corridas até o prazo (negativo = atrasado); null depois do diagnóstico. */
  horas_restantes: number | null;
  horas_ate_diagnostico: number | null;
}

/** Como o chamado terminou: de vez, com solução provisória ou sem solução. */
export type ResultadoChamado = "RESOLVIDO" | "PROVISORIO" | "NAO_RESOLVIDO";

export interface Chamado {
  id: number;
  codigo: string;
  titulo: string;
  descricao: string;
  local: string | null;
  equipamento: string | null;
  empresa: Referencia;
  solicitante: Referencia;
  tecnico: Referencia | null;
  status: StatusChamado;
  ocorrido_em: string;
  aberto_em: string;
  prazo_horas: number;
  prazo_em: string;
  diagnosticado_em: string | null;
  concluido_em: string | null;
  cancelado_em: string | null;
  atualizado_em: string;
  prazo: PrazoChamado;
  /** Do diagnóstico até a conclusão, gravado ao concluir. */
  solucao_horas_corridas: number | null;
  /** Como o problema ficou, informado na conclusão. */
  resultado: ResultadoChamado | null;
  /** Em aberto e já diagnosticado: horas corridas desde o diagnóstico. */
  execucao_horas: number | null;
  /** Solicitações de peças/equipamentos ainda não entregues. */
  oficios_pendentes: number;
  /** Nº e status de cada ofício de peças/equipamentos (o andamento vem do Planner). */
  oficios_resumo: { id: number; numero: string; status: StatusOficio }[];
}

/** Documento anexado ao ofício no Planner. */
export interface AnexoOficio {
  id: number;
  tipo: TipoAnexo;
  nome_original: string;
  mime_type: string;
  tamanho_bytes: number;
  enviado_em: string;
}

/** Ofício já cadastrado no Planner, ainda sem chamado, que o usuário pode vincular. */
export interface OficioDisponivel {
  id: number;
  numero: string;
  ano: number;
  data_oficio: string;
  tipo_nome: string | null;
  protocolo: string | null;
  status: StatusOficio;
  observacao: string | null;
  dono_nome: string | null;
}

/** Ofício do Planner ligado ao chamado: solicitação feita pelo chamado ou ofício que já existia e foi vinculado. */
export interface OficioVinculado {
  /** Quem consulta pode desfazer o vínculo agora. */
  pode_desvincular: boolean;
  id: number;
  numero: string;
  data_oficio: string;
  tipo: string | null;
  tipo_nome: string | null;
  protocolo: string | null;
  status: StatusOficio;
  data_resposta: string | null;
  data_recebimento: string | null;
  observacao: string | null;
  dono_id: number;
  dono_nome: string | null;
  anexos: AnexoOficio[];
}

export interface TipoSolicitacao {
  codigo: string;
  nome: string;
}

export interface ColunaQuadro {
  chave: "AGUARDANDO_DIAGNOSTICO" | "EM_EXECUCAO" | "AGUARDANDO_PECAS" | "CONCLUIDOS";
  titulo: string;
  descricao: string;
  chamados: Chamado[];
}

export interface QuadroChamados {
  empresa: Referencia | null;
  meus: boolean;
  dias: number;
  resumo: {
    em_aberto: number;
    aguardando_diagnostico: number;
    atrasados: number;
    aguardando_pecas: number;
    concluidos_periodo: number;
    diagnostico_no_prazo_pct: number | null;
    media_horas_diagnostico: number | null;
    media_horas_solucao: number | null;
  };
  colunas: ColunaQuadro[];
}

export interface RelatorioTecnico {
  id: number;
  codigo: string;
  chamado_id: number;
  tecnico: Referencia | null;
  empresa: Referencia;
  criado_em: string;
  atendido_em: string;
  /** Fim do atendimento, quando informado. */
  termino_em: string | null;
  equipamento: string | null;
  identificacao: string | null;
  diagnostico: string;
  causa: string | null;
  servico_executado: string | null;
  pecas: string | null;
  situacao_equipamento: SituacaoEquipamento;
  recomendacoes: string | null;
}

export interface Interacao {
  id: number;
  tipo: TipoInteracao;
  texto: string | null;
  /** Quando foi registrado no sistema. */
  criado_em: string;
  /** Resposta técnica e relatório: data e hora do diagnóstico informadas por quem registrou. */
  ocorrido_em: string | null;
  autor: Referencia | null;
  autor_papel: Perfil | null;
  relatorio: RelatorioTecnico | null;
  arquivo_nome: string | null;
  arquivo_mime: string | null;
  arquivo_tamanho: number | null;
}

export interface ChamadoDetalhe extends Chamado {
  interacoes: Interacao[];
  oficios: OficioVinculado[];
  /** Conclusão: o que foi feito, como o equipamento ficou e o que falta. */
  solucao: string | null;
  situacao_final: SituacaoEquipamento | null;
  pendencias: string | null;
  concluido_por: Referencia | null;
  pode_solicitar_pecas: boolean;
  pode_assumir: boolean;
  pode_responder: boolean;
  pode_comentar: boolean;
  pode_concluir: boolean;
  /** Corrigir a data e a hora do diagnóstico (técnico da empresa ou administrador). */
  pode_corrigir_diagnostico: boolean;
  /** A resposta técnica ou o relatório que contou como diagnóstico. */
  diagnostico_interacao_id: number | null;
  pode_reabrir: boolean;
  pode_cancelar: boolean;
}

export interface FiltrosChamado {
  status?: StatusChamado;
  empresa_id?: number;
  situacao?: SituacaoPrazo;
  busca?: string;
  meus?: boolean;
  pagina?: number;
}

export interface PainelEmpresa {
  empresa: Referencia;
  abertos: number;
  aguardando_diagnostico: number;
  atrasados: number;
  concluidos: number;
  diagnosticados: number;
  no_prazo_pct: number | null;
  media_horas_diagnostico: number | null;
  media_horas_solucao: number | null;
}

export interface PainelManutencao {
  papel: Perfil;
  eh_admin: boolean;
  empresa_do_tecnico: Referencia | null;
  abertos: number;
  em_atendimento: number;
  aguardando_diagnostico: number;
  vencendo: number;
  atrasados: number;
  concluidos: number;
  cancelados: number;
  por_empresa: PainelEmpresa[];
  urgentes: Chamado[];
}

export interface Token {
  access_token: string;
  token_type: string;
  usuario: Usuario;
}

export interface Anexo {
  id: number;
  tipo: TipoAnexo;
  historico_id: number | null;
  nome_original: string;
  mime_type: string;
  tamanho_bytes: number;
  enviado_em: string;
}

export interface Historico {
  id: number;
  status_anterior: StatusOficio | null;
  status_novo: StatusOficio;
  data_resposta: string | null;
  data_recebimento: string | null;
  observacao: string | null;
  alterado_em: string;
  usuario_nome: string | null;
  evidencia: Anexo | null;
  // Resposta/recebimento desfeito por admin: fica no histórico, mas não vale mais
  anulado_em: string | null;
  anulado_por_nome: string | null;
  anulado_motivo: string | null;
}

export interface Oficio {
  id: number;
  dono: { id: number; nome: string };
  /** Chamado das Manutenções Integradas que originou o ofício (solicitação de peças/equipamentos). */
  chamado: { id: number; codigo: string; titulo: string } | null;
  numero: string;
  data_oficio: string;
  tipo: TipoOficio | null;
  protocolo: string | null;
  destinatario_tipo: Destinatario | null;
  destinatario_setor: string | null;
  status: StatusOficio;
  inicio_prazo: string;
  data_resposta: string | null;
  data_recebimento: string | null;
  observacao: string | null;
  criado_em: string;
  atualizado_em: string;
  dias_decorridos: number; // dias corridos da etapa atual: aguardando resposta/entrega, ou até a resposta
  dias_resposta: number | null; // do início do prazo até a resposta
  dias_entrega: number | null; // da resposta até a entrega (só recebidos)
  nivel_alerta: NivelAlerta | null;
  anexos: Anexo[];
  /** false: a pessoa acompanha o ofício pela equipe (é de alguém do setor dela) e não altera */
  pode_alterar: boolean;
  /** Correções e exclusão direta: o administrador ou o coordenador do setor de quem cadastrou (2.9) */
  pode_administrar: boolean;
}

export interface SolicitacaoExclusao {
  id: number;
  oficio_id: number | null;
  referencia: string;
  motivo: string;
  status: StatusSolicitacao;
  resposta: string | null;
  criado_em: string;
  decidido_em: string | null;
  solicitante_nome: string | null;
  decidido_por_nome: string | null;
  /** Quem pergunta pode aprovar ou recusar (admin, ou coordenador/diretor acima de quem pediu) */
  pode_decidir: boolean;
}

export interface OficioDetalhe extends Oficio {
  historico: Historico[];
  exclusao_pendente: SolicitacaoExclusao | null;
  /** Ofício redigido e emitido no app (Documentos) */
  documento_id: number | null;
}

export interface Atividade {
  id: number;
  criado_em: string;
  usuario_id: number | null;
  usuario_nome: string | null;
  acao: string;
  descricao: string;
  referencia: string | null;
  oficio_id: number | null;
  detalhes: Record<string, unknown> | null;
}

export interface FiltrosAtividade {
  usuario_id?: number;
  oficio_id?: number;
  acao?: string;
  data_inicio?: string;
  data_fim?: string;
  pagina?: number;
  por_pagina?: number;
}

export interface Pagina<T> {
  itens: T[];
  total: number;
  pagina: number;
  por_pagina: number;
}

export interface Resumo {
  data_referencia: string;
  total: number;
  confirmados: number;
  nao_confirmados: number;
  pendentes: number;
  pendentes_normal: number;
  pendentes_atencao: number;
  pendentes_critico: number;
  pendentes_recebimento: number;
  recebidos: number;
}

export interface Feriado {
  id: number;
  data: string;
  descricao: string;
}

/** Filtros comuns à lista, ao painel e às exportações (FiltrosConsulta na API). */
export interface Filtros {
  status?: StatusOficio;
  alerta?: NivelAlerta;
  busca?: string;
  dono_id?: number;
  tipo?: TipoOficio;
  destinatario_tipo?: Destinatario;
  data_inicio?: string;
  data_fim?: string;
}

export interface FiltrosOficio extends Filtros {
  ordem?: "recentes" | "antigos";
  pagina?: number;
  por_pagina?: number;
}

export interface Indicadores {
  total: number;
  pendentes: number;
  pendentes_normal: number;
  pendentes_atencao: number;
  pendentes_critico: number;
  pendentes_recebimento: number;
  recebimento_normal: number;
  recebimento_atencao: number;
  recebimento_critico: number;
  confirmados: number; // status CONFIRMADO (tipos sem recebimento)
  recebidos: number;
  nao_confirmados: number;
  taxa_confirmacao: number | null;
  tempo_medio_resposta: number | null;
  respondidos_no_prazo: number | null;
  tempo_medio_entrega: number | null;
  entregues_no_prazo: number | null;
  concluidos: number; // recebidos + confirmados sem etapa de entrega
}

export interface Grupo {
  chave: string | null;
  rotulo: string;
  total: number;
  pendentes: number;
  pendentes_recebimento: number;
  confirmados: number;
  recebidos: number;
  nao_confirmados: number;
  atencao: number; // pendentes de resposta ou de recebimento
  criticos: number;
  tempo_medio_resposta: number | null;
  tempo_medio_entrega: number | null;
}

export interface Prazos {
  dias_atencao: number;
  dias_critico: number;
}

export interface Analise {
  data_referencia: string;
  prazos: Prazos;
  indicadores: Indicadores;
  por_tipo: Grupo[];
  por_destinatario: Grupo[];
  por_setor: Grupo[];
  por_cliente: Grupo[];
  por_mes: { mes: string; cadastrados: number; respondidos: number; recebidos: number }[];
}

export interface AnexoLixeira {
  id: number;
  oficio_id: number;
  oficio_numero: string;
  tipo: TipoAnexo;
  historico_id: number | null;
  nome_original: string;
  mime_type: string;
  tamanho_bytes: number;
  enviado_em: string;
  motivo: "SUBSTITUIDO" | "REMOVIDO";
  descartado_em: string;
  descartado_por_nome: string | null;
}

export interface VerificacaoArquivos {
  verificado_em: string;
  arquivos: number;
  problemas: {
    origem: "anexo" | "lixeira";
    id: number;
    oficio_id: number;
    oficio_numero: string;
    nome_original: string;
    problema: "AUSENTE" | "ALTERADO";
  }[];
  sem_registro: number;
}

// ---------- Manutenção preventiva e avisos internos ----------

export type UnidadePeriodo = "DIAS" | "SEMANAS" | "MESES";
export type StatusPreventiva = "PROGRAMADA" | "REALIZADA" | "NAO_REALIZADA";
export type SituacaoPreventiva =
  | "PROGRAMADA"
  | "NA_JANELA"
  | "ATRASADA"
  | "REALIZADA"
  | "REALIZADA_COM_ATRASO"
  | "NAO_REALIZADA";

/** Rotina de preventiva de uma empresa técnica, com a periodicidade definida pelo administrador. */
export interface PlanoPreventiva {
  id: number;
  empresa: Referencia;
  titulo: string;
  descricao: string | null;
  local: string | null;
  equipamento: string | null;
  intervalo: number;
  unidade: UnidadePeriodo;
  /** "mensal", "a cada 45 dias"… */
  periodicidade: string;
  inicio: string;
  tolerancia_dias: number;
  /** Checklist: o que conferir em cada preventiva. */
  itens: string[] | null;
  /** Sábado e domingo passam para a segunda-feira. */
  dia_util: boolean;
  ativo: boolean;
  proxima: string | null;
  previstas: number;
  realizadas: number;
  atrasadas: number;
}

/** A mesma escala das auditorias: conforme, não conforme, parcialmente conforme, não se aplica. */
export type ResultadoItem = "C" | "NC" | "PC" | "NA";

export interface ItemChecklist {
  item: string;
  resultado: ResultadoItem;
  obs: string | null;
}

/** Uma data prevista do plano, com o registro da realização e o ateste. */
export interface Preventiva {
  id: number;
  codigo: string;
  plano: PlanoRef;
  empresa: Referencia;
  data_prevista: string;
  /** A data do cronograma, se foi reagendada. */
  data_original: string | null;
  /** Histórico das mudanças de data, com os motivos. */
  reagendamento: string | null;
  /** Último dia para contar como feita no prazo. */
  limite: string;
  status: StatusPreventiva;
  situacao: SituacaoPreventiva;
  /** Dias até a data prevista (negativo: já passou). */
  dias: number;
  realizada_em: string | null;
  executor: string | null;
  observacao: string | null;
  checklist: ItemChecklist[] | null;
  /** Itens não conformes ou parcialmente conformes. */
  nao_conformes: number;
  registrada_em: string | null;
  registrada_por: Referencia | null;
  arquivo_nome: string | null;
  arquivo_mime: string | null;
  arquivo_tamanho: number | null;
  motivo: string | null;
  atestada_em: string | null;
  atestada_por: Referencia | null;
  ateste_obs: string | null;
  pode_realizar: boolean;
  pode_atestar: boolean;
  pode_nao_realizar: boolean;
  pode_reabrir: boolean;
  pode_reagendar: boolean;
}

export type PlanoRef = Pick<
  PlanoPreventiva,
  "id" | "titulo" | "descricao" | "local" | "equipamento" | "tolerancia_dias" | "itens" | "periodicidade"
>;

export interface DataCronograma {
  data: string;
  /** Nulo: data calculada, ainda não gravada. */
  preventiva_id: number | null;
  situacao: SituacaoPreventiva | null;
}

export interface LinhaCronograma {
  plano: PlanoRef;
  empresa: Referencia;
  ativo: boolean;
  /** 12 posições, de janeiro a dezembro. */
  meses: DataCronograma[][];
  total: number;
  realizadas: number;
}

export interface Cronograma {
  ano: number;
  linhas: LinhaCronograma[];
}

/** Sugestão para criar um plano: preenche o formulário, que continua editável. */
export interface ModeloPlano {
  codigo: string;
  area: string;
  titulo: string;
  descricao: string;
  equipamento: string | null;
  intervalo: number;
  unidade: UnidadePeriodo;
  tolerancia_dias: number;
  itens: string[];
}

/** Previsto x realizado de uma empresa no período. */
export interface ResumoPreventivas {
  empresa: Referencia;
  previstas: number;
  realizadas: number;
  no_prazo: number;
  com_atraso: number;
  atrasadas: number;
  nao_realizadas: number;
  aguardando_ateste: number;
  atestadas: number;
  cumprimento_pct: number | null;
}

export interface PaginaPreventivas {
  de: string | null;
  ate: string | null;
  itens: Preventiva[];
  resumo: ResumoPreventivas[];
}

export interface FiltrosPreventiva {
  de?: string;
  ate?: string;
  empresa_id?: number;
  plano_id?: number;
  situacao?: SituacaoPreventiva;
  aguardando_ateste?: boolean;
}

export interface Aviso {
  chave: string;
  nivel: "CRITICO" | "ATENCAO" | "INFO";
  quantidade: number;
  titulo: string;
  link: string;
}

export interface Avisos {
  total: number;
  itens: Aviso[];
}

/** Unidade atendida por este servidor (UNIDADE_NOME e UNIDADE_DESCRICAO no .env). */
export interface Unidade {
  nome: string | null;
  descricao: string | null;
}

// ---------- Documentos (ofícios e memorandos redigidos no app) ----------

/** Código do modelo de documento: OFICIO, MEMORANDO ou um modelo cadastrado pela instituição */
export type TipoDocumento = string;
export type StatusDocumento = "RASCUNHO" | "EMITIDO" | "CANCELADO";
/** Coluna do quadro (calculada a partir da situação, das assinaturas e da conclusão) */
export type EtapaDocumento = "RASCUNHO" | "AGUARDANDO" | "ASSINADO" | "CONCLUIDO" | "CANCELADO";
export type AlertaPrazo = "EM_DIA" | "ATENCAO" | "ATRASADO";
/** EXTERNO: destinatário por extenso (ofício) · INTERNO: De e Para (memorando) · SIMPLES: só o título (declaração…)
 * · CONTROLADO: documento da Qualidade (POP, protocolo…) com capa, sumário, histórico e cabeçalho de controle */
export type EstruturaDocumento = "EXTERNO" | "INTERNO" | "SIMPLES" | "CONTROLADO";
export type PapelAssinatura = "ELABORADOR" | "VALIDADOR" | "APROVADOR";

/** Um diretor da Aprovação da Direção (2.9: todo documento tem um ou mais; assinam por último) */
export interface AprovadorDocumento {
  usuario_id: number | null;
  nome: string;
  cargo: string | null;
  ident: string | null;
}
/** APP: senha no app; GOVBR: no portal, com o PDF assinado enviado de volta. O modelo sugere, o documento escolhe. */
export type FormaAssinatura = "APP" | "GOVBR";

/** Modelo de documento da instituição (o administrador do módulo cadastra) */
export interface ModeloDocumento {
  codigo: string;
  nome: string;
  descricao: string | null;
  estrutura: EstruturaDocumento;
  digitos: number;
  recuo_cm: number;
  forma_assinatura: FormaAssinatura;
  mostrar_assunto: boolean;
  data_no_fim: boolean;
  rotulo_ident: string;
  vocativo: string;
  fecho: string;
  texto_modelo: string;
  /** Controlado: o tipo por extenso na capa ("POP - PROCEDIMENTO OPERACIONAL PADRÃO") */
  rotulo_tipo: string;
  /** Controlado: quem aprova, um por linha ("Nome | Cargo") */
  aprovadores: string;
  /** Controlado: a próxima revisão sugerida é a emissão + N meses */
  validade_meses: number;
  /** Controlado: com capa, sumário e histórico (false: formulário, só com o cabeçalho de controle e o título) */
  capa: boolean;
  sistema: boolean;
  ativo: boolean;
  /** Documentos feitos com o modelo (só para o administrador) */
  em_uso: number;
}
export type ModeloEntrada = Omit<ModeloDocumento, "codigo" | "sistema" | "em_uso">;

export interface PastaDocumento {
  id: number;
  nome: string;
  descricao: string | null;
  ativo: boolean;
  /** A pasta de que esta é subpasta (null: primeiro nível) */
  pai_id: number | null;
  /** "Qualidade / 10-POP / CME" */
  caminho: string;
  /** Documentos da pasta que quem consulta vê */
  documentos: number;
  /** Arquivos do acervo nesta pasta (sem as subpastas) */
  arquivos: number;
  subpastas: number;
}

/** Documento controlado: o que sai no cabeçalho de controle, na capa e no histórico de revisões */
export interface LinhaHistorico {
  data: string | null;
  revisor: string;
  versao: string;
  item: string;
  descricao: string;
}
export interface ControleDocumento {
  codigo: string;
  versao: string;
  /** Próxima revisão (AAAA-MM-DD) */
  validade: string | null;
  distribuido_para: string;
  item_alterado: string;
  /** O que muda nesta versão (vai para o histórico) */
  alteracao: string;
  /** As versões anteriores (não se editam) */
  historico: LinhaHistorico[];
  /** Quem aprova este documento ("Nome | Cargo", um por linha); vazio: os do modelo */
  aprovadores: string;
  /** Página deitada (tabela larga: matriz, planilha) */
  paisagem: boolean;
}

// ---------- Acervo (arquivos da instituição e controle de documentos) ----------

export type SituacaoArquivo = "VIGENTE" | "OBSOLETO";

export interface ArquivoAcervo {
  id: number;
  titulo: string;
  codigo: string | null;
  tipo: string | null;
  setor: string | null;
  versao: string | null;
  emissao: string | null;
  /** Próxima revisão */
  validade: string | null;
  situacao: SituacaoArquivo;
  /** ATENCAO: revisão chegando · ATRASADO: vencida (só os vigentes) */
  alerta_revisao: AlertaPrazo | null;
  dias_revisao: number | null;
  pasta_id: number | null;
  pasta_caminho: string | null;
  extensao: string;
  mime_type: string | null;
  tamanho_bytes: number | null;
  /** Tem texto: a busca acha pelo conteúdo */
  pesquisavel: boolean;
  /** Importado: false enquanto ninguém conferiu os dados */
  conferido: boolean;
  /** Documento controlado emitido no app */
  documento_id: number | null;
  atualizado_em: string;
  /** Com busca: o pedaço do texto em que a palavra aparece */
  trecho: string | null;
  /** O texto foi lido da imagem (digitalizado): a busca acha, mas pode haver letras trocadas */
  ocr: boolean;
  /** O que o arquivo vira no app */
  construcao: AcaoConstrucao | null;
  /** O documento (rascunho) construído a partir do arquivo */
  construido_id: number | null;
}

/** DOCUMENTO: com capa, sumário e histórico · FORMULARIO: sem capa · ARQUIVO: fica como está */
export type AcaoConstrucao = "DOCUMENTO" | "FORMULARIO" | "ARQUIVO";

export interface LinhaMapaAcervo {
  id: number;
  titulo: string;
  nome_original: string | null;
  pasta_caminho: string | null;
  extensao: string;
  /** "sim", "OCR" ou "não" */
  texto: string;
  acao: AcaoConstrucao;
  motivo: string;
  modelo: string | null;
  mesmo_que_id: number | null;
  construido_id: number | null;
}

export interface ResultadoConstrucao {
  documento_id: number;
  secoes: number;
  tabelas: number;
  imagens: number;
  ocr: boolean;
  paginas_ocr: number;
}

export interface ArquivoAcervoDetalhe extends ArquivoAcervo {
  /** Por que constrói (e com qual modelo) ou por que fica como arquivo */
  construcao_motivo: string | null;
  construcao_modelo: string | null;
  /** O arquivo do mesmo documento que é construído no lugar deste */
  mesmo_que_id: number | null;
  construido_titulo: string | null;
  nome_original: string | null;
  origem: string | null;
  observacao: string | null;
  enviado_por_nome: string | null;
  criado_em: string;
  obsoleto_em: string | null;
  substitui_id: number | null;
  documento_titulo: string | null;
  versoes: { id: number; versao: string | null; emissao: string | null; validade: string | null;
    situacao: SituacaoArquivo; criado_em: string }[];
  copias: { id: number; pasta_caminho: string | null }[];
  pode_editar: boolean;
  pode_excluir: boolean;
}

export interface PaginaAcervo {
  itens: ArquivoAcervo[];
  total: number;
  pagina: number;
  por_pagina: number;
}

export interface ResumoAcervo {
  total: number;
  vigentes: number;
  obsoletos: number;
  revisao_vencida: number;
  revisao_chegando: number;
  a_conferir: number;
  sem_texto: number;
  tipos: string[];
  setores: string[];
  dias_revisao: number;
  lidos_por_ocr: number;
  /** Vigentes já construídos no app, a construir e os que ficam como arquivo */
  construidos: number;
  a_construir: number;
  ficam_arquivo: number;
}

export interface LinhaListaMestra {
  id: number;
  codigo: string;
  titulo: string;
  tipo: string | null;
  setor: string | null;
  versao: string | null;
  emissao: string | null;
  validade: string | null;
  alerta_revisao: AlertaPrazo | null;
  dias_revisao: number | null;
  pasta_caminho: string | null;
  documento_id: number | null;
  arquivos: number;
  /** Vigentes com o mesmo código e versões diferentes (Word e PDF da mesma versão não é conflito) */
  conflito: boolean;
}

/** Pasta e prazo: valem em qualquer etapa e não fazem parte do conteúdo */
export interface OrganizacaoDocumento {
  pasta_id: number | null;
  pasta_nome: string | null;
  prazo: string | null;
  /** Só no documento em aberto (nem concluído nem cancelado) */
  alerta_prazo: AlertaPrazo | null;
  /** Dias até o prazo; negativo: atrasado */
  dias_prazo: number | null;
  concluido_em: string | null;
}

export interface Assinante {
  id: number;
  nome: string;
  cargo: string | null;
  matricula: string | null;
  nivel: NivelHierarquia | null;
  /** Está acima de quem pergunta no setor dele (o De acordo que a hierarquia aceita) */
  acima: boolean;
  /** O chefe imediato */
  sugerido: boolean;
}

export interface AssinaturaDocumento {
  papel: PapelAssinatura;
  /** Na Aprovação da Direção: qual dos diretores assinou */
  usuario_id: number | null;
  nome: string;
  cargo: string | null;
  assinado_em: string;
  forma: FormaAssinatura;
  cert_nome: string | null;
  cert_emissor: string | null;
}

export interface DocumentoResumo extends OrganizacaoDocumento {
  id: number;
  tipo: TipoDocumento;
  tipo_nome: string;
  status: StatusDocumento;
  etapa: EtapaDocumento;
  titulo: string;
  numero_formatado: string | null;
  assunto: string;
  destino: string | null;
  elaborador_nome: string;
  validador_nome: string | null;
  aprovadores_nomes: string[];
  data_documento: string | null;
  atualizado_em: string;
  forma_assinatura: FormaAssinatura;
  assinaturas: number;
  assinaturas_previstas: number;
  minha_assinatura_pendente: boolean;
}

export interface PaginaDocumentos {
  itens: DocumentoResumo[];
  total: number;
  pagina: number;
  por_pagina: number;
}

/** Campos que o rascunho edita */
export interface CamposDocumento {
  assunto: string;
  vocativo: string;
  corpo: string;
  fecho: string;
  dest_tratamento: string | null;
  dest_nome: string | null;
  dest_cargo: string | null;
  dest_endereco: string | null;
  de: string | null;
  para: string | null;
  /** Ofício: cadastrar no módulo Ofícios ao emitir */
  registrar_no_planner: boolean;
  oficio_tipo: string | null;
  destinatario_tipo: Destinatario | null;
  destinatario_setor: string | null;
  elaborador_cargo: string | null;
  elaborador_ident: string | null;
  validador_id: number | null;
  validador_nome: string | null;
  validador_cargo: string | null;
  validador_ident: string | null;
  /** Aprovação da Direção: um ou mais diretores, que assinam por último (na ordem) */
  aprovadores: AprovadorDocumento[];
  /** App (senha) ou GOV.BR: o modelo sugere, cada documento escolhe até a emissão */
  forma_assinatura: FormaAssinatura;
  /** Só o documento controlado (POP, protocolo…) */
  controle: ControleDocumento | null;
}

export interface Documento extends CamposDocumento, OrganizacaoDocumento {
  id: number;
  tipo: TipoDocumento;
  tipo_nome: string;
  /** O formato do documento: o da emissão ou, no rascunho, o do modelo hoje */
  modelo: {
    nome: string;
    estrutura: EstruturaDocumento;
    recuo_cm: number;
    mostrar_assunto: boolean;
    data_no_fim: boolean;
    rotulo_ident: string;
    marcacao: boolean;
    rotulo_tipo: string;
    validade_meses: number;
    capa: boolean;
  };
  /** Controlado emitido: o item dele no acervo */
  acervo_id: number | null;
  /** Construído a partir de um arquivo do acervo (para comparar com o original) */
  acervo_origem_id: number | null;
  acervo_origem_nome: string | null;
  /** O texto veio de um digitalizado (OCR): conferir com mais cuidado */
  acervo_origem_ocr: boolean;
  /** O modelo é o ofício: pode ser registrado no módulo Ofícios */
  integra_planner: boolean;
  status: StatusDocumento;
  etapa: EtapaDocumento;
  titulo: string;
  numero_formatado: string | null;
  data_documento: string | null;
  autor_id: number;
  oficio_id: number | null;
  /** Quem elaborou usa o Planner (pode registrar o ofício lá) */
  usa_planner: boolean;
  elaborador_nome: string;
  codigo: string | null;
  hash_conteudo: string | null;
  emitido_em: string | null;
  cancelado_em: string | null;
  cancelado_por_nome: string | null;
  motivo_cancelamento: string | null;
  criado_em: string;
  atualizado_em: string;
  assinaturas: AssinaturaDocumento[];
  pode_editar: boolean;
  pode_cancelar: boolean;
  assinar_como: PapelAssinatura | null;
  pode_enviar_assinado: boolean;
  tem_assinado: boolean;
  pendencias: string[];
  /** O que a hierarquia pede (só para quem edita o rascunho) */
  de_acordo_obrigatorio: boolean;
  diretor_obrigatorio: boolean;
  chefe_sugerido_id: number | null;
  concluido_por_nome: string | null;
  /** Pasta e prazo (quem elaborou ou o administrador) */
  pode_organizar: boolean;
  pode_concluir: boolean;
  pode_reabrir: boolean;
}

export interface QuadroDocumentos {
  colunas: { etapa: EtapaDocumento; total: number; itens: DocumentoResumo[] }[];
}

export interface Timbrado {
  cabecalho: boolean;
  fundo: boolean;
  cidade: string;
  uf: string;
}

export interface VerificacaoDocumento {
  codigo: string;
  tipo: TipoDocumento;
  titulo: string;
  status: StatusDocumento;
  data_documento: string | null;
  assunto: string;
  elaborador_nome: string;
  validador_nome: string | null;
  aprovadores_nomes: string[];
  emitido_em: string | null;
  forma_assinatura: FormaAssinatura;
  assinaturas: AssinaturaDocumento[];
  integro: boolean;
  hash_conteudo: string | null;
  cancelado_em: string | null;
  motivo_cancelamento: string | null;
  unidade: string | null;
}
