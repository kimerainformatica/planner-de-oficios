import { LogOut, Menu, PanelLeftClose, PanelLeftOpen, ShieldCheck } from "lucide-react";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import logo from "../assets/acqua-logo.svg";
import { useAuth } from "../auth/AuthContext";
import type { Modulo } from "../types";
import { ROTULO_PERFIL } from "../utils/formato";
import { MODULO_MENU, moduloDaRota, useMenu, useSistema, type ItemMenu } from "./menu";
import { SeletorTema } from "./SeletorTema";
import { Carregando } from "./ui";
import { NomeUnidade } from "./Unidade";

export const NOME_SISTEMA = "PLANNER ACQUA";

// O menu pode ser recolhido aos ícones no computador (Ctrl + B); a escolha fica neste navegador.
const CHAVE_RECOLHIDO = "planner-menu-recolhido";
// Páginas compartilhadas (Início, Usuários, Minha conta) mantêm o módulo de onde a pessoa veio.
const CHAVE_MODULO = "planner-modulo";

function lerRecolhido(): boolean {
  try {
    return localStorage.getItem(CHAVE_RECOLHIDO) === "1";
  } catch {
    return false;
  }
}

function lerModuloSalvo(): Modulo | null {
  try {
    return sessionStorage.getItem(CHAVE_MODULO) as Modulo | null;
  } catch {
    return null;
  }
}

/** "Ana Lima" → "AL" */
function iniciais(nome = ""): string {
  const partes = nome.trim().split(/[\s._-]+/).filter(Boolean);
  return ((partes[0]?.[0] ?? "") + (partes.length > 1 ? partes[partes.length - 1][0] : partes[0]?.[1] ?? "")).toUpperCase();
}

/**
 * Casca única do PLANNER ACQUA (o mesmo desenho da Visão Clínica): menu lateral com o seletor de módulo,
 * os grupos do módulo aberto e o grupo Sistema; no computador o menu recolhe aos ícones, no celular vira
 * uma gaveta aberta pela barra do topo. As telas carregam sob demanda (Suspense), para a abertura ser leve.
 */
export function Casca() {
  const { usuario, modulos, ehMaster, papelNo, sair } = useAuth();
  const { pathname } = useLocation();
  const [menuAberto, setMenuAberto] = useState(false);
  const [recolhido, setRecolhido] = useState(lerRecolhido);

  const alternarMenu = useCallback(() => {
    setRecolhido((atual) => {
      try {
        localStorage.setItem(CHAVE_RECOLHIDO, atual ? "0" : "1");
      } catch {
        // janela privada: vale só nesta sessão
      }
      return !atual;
    });
  }, []);

  // Ctrl + B (como na maioria dos editores) recolhe ou expande o menu; não enquanto se digita num campo.
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== "b") return;
      const alvo = e.target;
      if (alvo instanceof HTMLElement && (alvo.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(alvo.tagName))) return;
      e.preventDefault();
      alternarMenu();
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [alternarMenu]);

  useEffect(() => setMenuAberto(false), [pathname]);

  // Módulo do menu: o do endereço; nas páginas compartilhadas, o último aberto (se a pessoa ainda o tiver)
  const daRota = moduloDaRota(pathname);
  const [ultimo, setUltimo] = useState<Modulo | null>(lerModuloSalvo);
  useEffect(() => {
    if (!daRota) return;
    setUltimo(daRota);
    try {
      sessionStorage.setItem(CHAVE_MODULO, daRota);
    } catch {
      // janela privada
    }
  }, [daRota]);
  const noInicio = pathname === "/modulos";
  const modulo: Modulo | null = daRota && modulos.includes(daRota)
    ? daRota
    : ultimo && modulos.includes(ultimo) ? ultimo : modulos[0] ?? null;

  const menu = useMenu(noInicio || !modulo ? [] : [modulo]);
  const sistema = useSistema();
  const grupos = !noInicio && modulo ? menu[modulo] : [];
  const variosModulos = modulos.length > 1;

  const todos = [...grupos.flatMap((g) => g.itens), ...sistema];
  const paginaAtual = todos.find((l) => l.ativo);
  const titulo = noInicio ? "Início" : paginaAtual?.rotulo ?? (modulo ? MODULO_MENU[modulo].nome : NOME_SISTEMA);
  const avisosNoMenu = grupos.flatMap((g) => g.itens).reduce((soma, l) => soma + (l.contador ?? 0), 0);
  const inicio = variosModulos ? "/modulos" : modulo ? MODULO_MENU[modulo].inicio : "/conta";

  // Recolhido, só o ícone aparece: a dica leva também o nome.
  const dica = (l: ItemMenu) => (recolhido ? (l.desc ? `${l.rotulo}: ${l.desc}` : l.rotulo) : l.desc);
  const item = (l: ItemMenu) => (
    <Link key={l.para} to={l.para} className={`nav-link${l.ativo ? " active" : ""}`} aria-current={l.ativo ? "page" : undefined}
      title={dica(l)}>
      <l.Icone size={16} aria-hidden />
      <span className="nav-texto">{l.rotulo}</span>
      {l.contador ? (
        <span className="nav-contador" aria-label={`${l.contador} ${l.aviso ?? ""}`}>{l.contador}</span>
      ) : null}
    </Link>
  );

  const papel = modulo ? papelNo(modulo) : null;
  const linhaPerfil = usuario?.cargo_rotulo
    ?? (ehMaster ? "Master · todos os módulos" : papel ? ROTULO_PERFIL[papel] : "");

  return (
    <div className="app-shell">
      <div className={`sidebar-backdrop${menuAberto ? " open" : ""}`} onClick={() => setMenuAberto(false)} />

      <aside className={`sidebar${menuAberto ? " open" : ""}${recolhido ? " recolhido" : ""}`}>
        <button type="button" className="sidebar-recolher" onClick={alternarMenu} aria-expanded={!recolhido}
          aria-label={recolhido ? "Expandir o menu" : "Recolher o menu"} title={`${recolhido ? "Expandir" : "Recolher"} o menu (Ctrl + B)`}>
          {recolhido ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
        </button>
        <NavLink to={inicio} className="brand" aria-label={`${NOME_SISTEMA} · Instituto ACQUA, ir para o início`}
          title={recolhido ? `${NOME_SISTEMA} · ir para o início` : undefined}>
          <img src={logo} alt="Instituto ACQUA" className="brand-logo" />
          <img src="/favicon.svg" alt="" className="brand-simbolo" />
          <span className="brand-sistema">{NOME_SISTEMA}</span>
          <NomeUnidade className="brand-unidade" />
        </NavLink>

        {variosModulos && (
          <div className="modulo-switch" role="group" aria-label="Módulo">
            {modulos.map((m) => {
              const ativo = !noInicio && modulo === m;
              const { Icone, curto, nome, inicio: rota } = MODULO_MENU[m];
              return (
                <Link key={m} to={rota} className={ativo ? "active" : ""} aria-current={ativo ? "page" : undefined} title={nome}>
                  <Icone size={16} aria-hidden />
                  <span className="nav-texto">{curto}</span>
                </Link>
              );
            })}
          </div>
        )}

        <nav aria-label="Menu principal">
          {grupos.map((g) => (
            <div key={g.titulo} className="nav-bloco">
              <div className="nav-grupo">{g.titulo}</div>
              {g.itens.map(item)}
            </div>
          ))}
          <div className="nav-bloco">
            <div className="nav-grupo">Sistema</div>
            {sistema.map(item)}
          </div>
        </nav>

        <div className="sidebar-footer">
          <SeletorTema />
          <div className="usuario-box">
            <div className="avatar" aria-hidden title={recolhido ? `${usuario?.nome ?? ""}${linhaPerfil ? ` · ${linhaPerfil}` : ""}` : undefined}>
              {iniciais(usuario?.nome)}
            </div>
            <div className="usuario-info" title={usuario?.login}>
              <b>{usuario?.nome}</b>
              <small title={linhaPerfil}>
                {ehMaster && <ShieldCheck size={11} aria-hidden />} {linhaPerfil}
              </small>
            </div>
            <button type="button" className="btn-menu" onClick={sair} aria-label="Sair" title="Sair">
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>

      <div className="app-coluna">
        <div className="topbar">
          <button type="button" className="btn-menu" onClick={() => setMenuAberto(true)} aria-label="Abrir o menu">
            <Menu size={18} />
            {avisosNoMenu > 0 && <span className="ponto-aviso" aria-hidden />}
          </button>
          <div className="brand-mark" aria-hidden><img src="/favicon.svg" alt="" /></div>
          <strong>{titulo}</strong>
        </div>

        <main className="conteudo">
          <Suspense fallback={<Carregando />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}
