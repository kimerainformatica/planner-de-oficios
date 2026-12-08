import { useQuery } from "@tanstack/react-query";
import {
  Activity, BellRing, Building2, CalendarCheck, CalendarClock, Columns3, FilePlus2, FileSignature, FileText, FileX2,
  FolderOpen, HardDrive, Home, KeyRound, LayoutDashboard, LayoutTemplate, Library, ListChecks, PlusCircle, Signature,
  Network, Stamp, Tags, Users, Wrench, type LucideIcon,
} from "lucide-react";
import { useLocation } from "react-router-dom";
import {
  avisosManutencao, exclusoesPendentes, painelManutencao, resumoAcervo, resumoDocumentos, ultimaVerificacao,
} from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import type { Modulo } from "../types";

/** Um link do menu lateral (e dos atalhos da página Início). */
export type ItemMenu = {
  para: string;
  rotulo: string;
  Icone: LucideIcon;
  ativo: boolean;
  /** Explica a função (dica ao passar o mouse; no menu recolhido, junto com o nome). */
  desc?: string;
  contador?: number;
  aviso?: string;
};
export type GrupoMenu = { titulo: string; itens: ItemMenu[] };

/** Módulos da plataforma no menu: nome, nome curto (seletor), ícone, página de entrada e o que fazem. */
export const MODULO_MENU: Record<Modulo, { nome: string; curto: string; Icone: LucideIcon; inicio: string; texto: string }> = {
  OFICIOS: {
    nome: "Ofícios", curto: "Ofícios", Icone: FileText, inicio: "/",
    texto: "Cadastro, prazos de resposta e entregas dos ofícios, com os documentos de cada um.",
  },
  DOCUMENTOS: {
    nome: "Documentos", curto: "Documentos", Icone: FileSignature, inicio: "/documentos",
    texto: "Ofícios e memorandos no modelo da unidade, assinatura, acervo e lista mestra.",
  },
  MANUTENCAO: {
    nome: "Manutenções Integradas", curto: "Manutenção", Icone: Wrench, inicio: "/manutencao",
    texto: "Chamados, quadro de acompanhamento, preventivas e empresas técnicas.",
  },
};

/** Módulo a que um endereço pertence; null nas páginas compartilhadas (Início, Usuários, Setores, Minha conta). */
export function moduloDaRota(pathname: string): Modulo | null {
  if (pathname.startsWith("/documentos")) return "DOCUMENTOS";
  if (pathname.startsWith("/manutencao")) return "MANUTENCAO";
  if (["/modulos", "/usuarios", "/setores", "/conta"].includes(pathname)) return null;
  return "OFICIOS";
}

/**
 * Os links de cada módulo, com os contadores (exclusões a decidir, documentos para assinar, chamados aguardando…).
 * `ativos`: só os módulos que estão na tela consultam os contadores (o do menu, ou todos na página Início).
 */
export function useMenu(ativos: Modulo[]): Record<Modulo, GrupoMenu[]> {
  const { modulos, ehAdmin, decideEquipe, ehAdminNo, papelNo } = useAuth();
  const { pathname, search } = useLocation();
  const ver = (m: Modulo) => modulos.includes(m) && ativos.includes(m);

  // ----- Ofícios -----
  const usaDocumentos = modulos.includes("DOCUMENTOS");
  const pendentes = useQuery({ queryKey: ["exclusoes-pendentes"], queryFn: exclusoesPendentes, refetchInterval: 60_000,
    enabled: ver("OFICIOS") && (ehAdmin || decideEquipe) }).data?.total ?? 0;
  // Arquivos que sumiram ou foram alterados (verificação diária): aviso para admin/master
  const problemas = useQuery({ queryKey: ["verificacao"], queryFn: ultimaVerificacao, refetchInterval: 5 * 60_000,
    enabled: ver("OFICIOS") && ehAdmin }).data?.problemas.length ?? 0;
  const resumoDoc = useQuery({ queryKey: ["documentos-resumo"], queryFn: resumoDocumentos, refetchInterval: 60_000,
    enabled: usaDocumentos && (ver("DOCUMENTOS") || ver("OFICIOS")) }).data;
  const paraAssinar = resumoDoc?.para_assinar ?? 0;
  const emOficios = pathname.startsWith("/oficios") && pathname !== "/oficios/novo";

  const oficios: GrupoMenu[] = [
    {
      titulo: "Ofícios",
      itens: [
        { para: "/", rotulo: "Painel", Icone: LayoutDashboard, ativo: pathname === "/", desc: "Prazos, entregas e números do mês" },
        { para: "/oficios", rotulo: "Ofícios", Icone: FileText, ativo: emOficios, desc: "Lista, busca e o detalhe de cada ofício" },
        { para: "/oficios/novo", rotulo: "Novo ofício", Icone: FilePlus2, ativo: pathname === "/oficios/novo", desc: "Cadastrar um ofício" },
        ...(usaDocumentos
          ? [{ para: "/documentos?novo=OFICIO", rotulo: "Redigir ofício", Icone: FileSignature, ativo: false,
              desc: "Escrever o ofício no modelo da unidade (módulo Documentos)", contador: paraAssinar,
              aviso: "documento(s) aguardando a sua assinatura no módulo Documentos" }]
          : []),
        { para: "/exclusoes", rotulo: ehAdmin || decideEquipe ? "Pedidos de exclusão" : "Meus pedidos de exclusão", Icone: FileX2,
          ativo: pathname === "/exclusoes", contador: ehAdmin || decideEquipe ? pendentes : 0, aviso: "pedido(s) aguardando decisão",
          desc: "Ofícios com a exclusão pedida" },
        { para: "/atividades", rotulo: "Atividades", Icone: Activity, ativo: pathname === "/atividades", desc: "Quem fez o quê, e quando" },
      ],
    },
    ...(ehAdmin
      ? [{
          titulo: "Administração",
          itens: [
            { para: "/tipos", rotulo: "Tipos de ofício", Icone: Tags, ativo: pathname === "/tipos", desc: "Tipos e prazos de cada um" },
            { para: "/arquivos", rotulo: "Arquivos", Icone: HardDrive, ativo: pathname === "/arquivos", contador: problemas,
              aviso: "arquivo(s) com problema", desc: "Conferência dos arquivos guardados e a lixeira" },
          ],
        }]
      : []),
  ];

  // ----- Documentos -----
  const acervo = useQuery({ queryKey: ["acervo-resumo"], queryFn: resumoAcervo, refetchInterval: 300_000,
    enabled: ver("DOCUMENTOS") }).data;
  const naLista = pathname === "/documentos";
  const busca = new URLSearchParams(search);
  const escopo = busca.get("escopo");
  const comPrazo = busca.get("prazo") === "alerta";
  const documentos: GrupoMenu[] = [
    {
      titulo: "Documentos",
      itens: [
        { para: "/documentos", rotulo: "Documentos", Icone: FileSignature, desc: "Ofícios, memorandos e os demais modelos",
          ativo: (naLista && escopo !== "assinar" && !comPrazo) || /^\/documentos\/\d+$/.test(pathname) },
        { para: "/documentos?escopo=assinar", rotulo: "Para assinar", Icone: Signature, ativo: naLista && escopo === "assinar",
          contador: paraAssinar, aviso: "documento(s) aguardando a sua assinatura", desc: "Aguardando a sua assinatura" },
        { para: "/documentos?prazo=alerta&ordem=prazo", rotulo: "Prazos", Icone: CalendarClock, ativo: naLista && comPrazo,
          contador: resumoDoc?.prazos ?? 0, aviso: "documento(s) com prazo vencido ou vencendo", desc: "Prazos vencidos ou vencendo" },
        { para: "/documentos?novo=escolher", rotulo: "Novo documento", Icone: FilePlus2, ativo: false, desc: "Escolher o modelo e começar" },
        { para: "/documentos/acervo", rotulo: "Acervo", Icone: Library, ativo: pathname.startsWith("/documentos/acervo"),
          contador: acervo?.revisao_vencida ?? 0, aviso: "documento(s) do acervo com a revisão vencida",
          desc: "Documentos da qualidade, por pasta" },
        { para: "/documentos/lista-mestra", rotulo: "Lista mestra", Icone: ListChecks, ativo: pathname === "/documentos/lista-mestra",
          desc: "Códigos, versões e revisões" },
      ],
    },
    ...(ehAdminNo("DOCUMENTOS")
      ? [{
          titulo: "Administração",
          itens: [
            { para: "/documentos/modelos", rotulo: "Modelos de documento", Icone: LayoutTemplate, ativo: pathname === "/documentos/modelos" },
            { para: "/documentos/pastas", rotulo: "Pastas", Icone: FolderOpen, ativo: pathname === "/documentos/pastas" },
            { para: "/documentos/timbrado", rotulo: "Timbrado", Icone: Stamp, ativo: pathname === "/documentos/timbrado" },
          ],
        }]
      : []),
  ];

  // ----- Manutenções Integradas -----
  const papel = papelNo("MANUTENCAO");
  const adminManut = ehAdminNo("MANUTENCAO");
  const podeAbrir = papel === "CLIENTE" || adminManut;
  const aguardando = useQuery({ queryKey: ["manutencao-painel"], queryFn: painelManutencao, refetchInterval: 60_000,
    enabled: ver("MANUTENCAO") && (papel === "TECNICO" || adminManut) }).data?.aguardando_diagnostico ?? 0;
  // Avisos internos (o sistema não envia e-mail): pendências críticas e de atenção de quem está logado
  const avisos = useQuery({ queryKey: ["manutencao-avisos"], queryFn: avisosManutencao, refetchInterval: 60_000,
    enabled: ver("MANUTENCAO") }).data?.total ?? 0;
  const emChamados = pathname.startsWith("/manutencao/chamados") && pathname !== "/manutencao/chamados/novo";
  const manutencao: GrupoMenu[] = [
    {
      titulo: "Manutenções",
      itens: [
        // Para o técnico, o painel já é o quadro de acompanhamento
        { para: "/manutencao", rotulo: papel === "TECNICO" ? "Meu painel" : "Painel", Icone: LayoutDashboard,
          ativo: pathname === "/manutencao", desc: "Chamados abertos e prazos" },
        ...(papel !== "TECNICO"
          ? [{ para: "/manutencao/quadro", rotulo: "Quadro de acompanhamento", Icone: Columns3, ativo: pathname === "/manutencao/quadro",
              desc: "Cada chamado na etapa em que está" }]
          : []),
        { para: "/manutencao/chamados", rotulo: "Chamados", Icone: ListChecks, ativo: emChamados, contador: aguardando,
          aviso: "chamado(s) aguardando diagnóstico", desc: "Lista e detalhe dos chamados" },
        ...(podeAbrir
          ? [{ para: "/manutencao/chamados/novo", rotulo: "Abrir chamado", Icone: PlusCircle,
              ativo: pathname === "/manutencao/chamados/novo", desc: "Registrar um problema" }]
          : []),
        { para: "/manutencao/preventivas", rotulo: "Preventivas", Icone: CalendarCheck, ativo: pathname === "/manutencao/preventivas",
          desc: "Manutenções programadas" },
        { para: "/manutencao/avisos", rotulo: "Avisos", Icone: BellRing, ativo: pathname === "/manutencao/avisos", contador: avisos,
          aviso: "pendência(s) para você", desc: "As suas pendências" },
      ],
    },
    ...(adminManut
      ? [{
          titulo: "Administração",
          itens: [{ para: "/manutencao/empresas", rotulo: "Empresas técnicas", Icone: Building2, ativo: pathname === "/manutencao/empresas" }],
        }]
      : []),
  ];

  return { OFICIOS: oficios, DOCUMENTOS: documentos, MANUTENCAO: manutencao };
}

/** Links do grupo Sistema, os mesmos em todos os módulos: Início, Usuários, Setores e Minha conta. */
export function useSistema(): ItemMenu[] {
  const { ehGestor, ehMaster, modulos } = useAuth();
  const { pathname } = useLocation();
  return [
    ...(modulos.length > 1
      ? [{ para: "/modulos", rotulo: "Início", Icone: Home, ativo: pathname === "/modulos", desc: "Todos os módulos e atalhos" }]
      : []),
    ...(ehGestor
      ? [{ para: "/usuarios", rotulo: "Usuários", Icone: Users, ativo: pathname === "/usuarios",
          desc: "Cadastrar pessoas e liberar os módulos de cada uma" }]
      : []),
    ...(ehMaster
      ? [{ para: "/setores", rotulo: "Setores e hierarquia", Icone: Network, ativo: pathname === "/setores",
          desc: "Diretorias, coordenações e setores; o setor e o nível de cada pessoa" }]
      : []),
    { para: "/conta", rotulo: "Minha conta", Icone: KeyRound, ativo: pathname === "/conta", desc: "Senha e registro no conselho" },
  ];
}
