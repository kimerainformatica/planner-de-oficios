import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { definirAoExpirar, lerToken, salvarToken } from "../api/client";
import * as endpoints from "../api/endpoints";
import type { Modulo, Perfil, Token, Usuario } from "../types";
import { ehAdminNo, ehGestor, MODULOS, papelNo, temAcesso } from "../utils/modulos";

interface Auth {
  usuario: Usuario | null;
  carregando: boolean;
  /** Administrador do **módulo Ofícios** (ADMIN do módulo ou MASTER). Para os outros módulos: `ehAdminNo`. */
  ehAdmin: boolean;
  ehMaster: boolean;
  /** MASTER ou administrador de algum módulo: acessa a gestão de usuários. */
  ehGestor: boolean;
  /** Hierarquia (2.8): vê o trabalho da equipe (supervisor para cima, com setor) */
  veEquipe: boolean;
  /** Coordenador ou diretor (com setor): decide os pedidos de exclusão da equipe */
  decideEquipe: boolean;
  /** Módulos que o usuário pode abrir. */
  modulos: Modulo[];
  papelNo: (modulo: Modulo) => Perfil | null;
  ehAdminNo: (modulo: Modulo) => boolean;
  entrar: (login: string, senha: string) => Promise<void>;
  /** Depois de trocar a senha: a sessão antiga acaba e o token novo passa a valer. */
  aplicarToken: (token: Token) => void;
  /** Depois de alterar o próprio cadastro (registro no conselho). */
  atualizarEu: (usuario: Usuario) => void;
  sair: () => void;
}

const AuthContext = createContext<Auth | null>(null);

export const CHAVE_SESSAO_ENCERRADA = "planner-sessao-encerrada";

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const [carregando, setCarregando] = useState(() => Boolean(lerToken()));

  const limpar = useCallback(() => {
    salvarToken(null);
    setUsuario(null);
    queryClient.clear(); // não deixa dados de um usuário aparecerem para o próximo
  }, [queryClient]);

  /** A pessoa saiu: com a integração ligada, a sessão dela na Visão Clínica também acaba. */
  const sair = useCallback(() => {
    const token = lerToken();
    if (token) void endpoints.avisarSaida(token);
    limpar();
  }, [limpar]);

  useEffect(() => {
    // Sessão recusada pela API (tempo esgotado ou senha trocada): a tela de login explica o motivo
    definirAoExpirar(() => {
      try {
        sessionStorage.setItem(CHAVE_SESSAO_ENCERRADA, "1");
      } catch {
        /* sem armazenamento: só não mostra o aviso */
      }
      limpar();
    });
    // "Sair" na Visão Clínica volta para cá com ?sair=1: sair de um sai dos dois
    const url = new URL(window.location.href);
    if (url.searchParams.has("sair")) {
      url.searchParams.delete("sair");
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
      sair();
      setCarregando(false);
      return;
    }
    if (!lerToken()) return;
    endpoints
      .eu()
      .then(setUsuario)
      .catch(() => limpar())
      .finally(() => setCarregando(false));
  }, [limpar, sair]);

  const entrar = useCallback(
    async (login: string, senha: string) => {
      const token = await endpoints.login(login, senha);
      queryClient.clear();
      salvarToken(token.access_token);
      setUsuario(token.usuario);
    },
    [queryClient],
  );

  const aplicarToken = useCallback(
    (token: Token) => {
      salvarToken(token.access_token);
      setUsuario(token.usuario);
      queryClient.clear();
    },
    [queryClient],
  );

  const valor = useMemo(
    () => ({
      usuario,
      carregando,
      ehAdmin: ehAdminNo(usuario, "OFICIOS"),
      ehMaster: usuario?.perfil === "MASTER",
      ehGestor: ehGestor(usuario),
      veEquipe: !!usuario?.ve_equipe,
      // 2.9: o coordenador administra o seu setor (decide as exclusões da equipe); o diretor só acompanha
      decideEquipe: !!usuario?.ve_equipe && usuario?.nivel === "COORDENADOR",
      modulos: usuario ? MODULOS.filter((m) => temAcesso(usuario, m.modulo)).map((m) => m.modulo) : [],
      papelNo: (m: Modulo) => papelNo(usuario, m),
      ehAdminNo: (m: Modulo) => ehAdminNo(usuario, m),
      entrar,
      aplicarToken,
      atualizarEu: setUsuario,
      sair,
    }),
    [usuario, carregando, entrar, aplicarToken, sair],
  );
  return <AuthContext.Provider value={valor}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth fora do AuthProvider");
  return ctx;
}
