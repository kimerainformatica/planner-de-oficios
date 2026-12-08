import { lazy, Suspense, type ComponentType } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Casca } from "./components/Casca";
import { Carregando } from "./components/ui";
import type { Modulo } from "./types";
import { Login } from "./pages/Login";
import { PrimeiroAcesso } from "./pages/PrimeiroAcesso";

/**
 * Cada tela é baixada só quando é aberta (o mesmo da Visão Clínica): a primeira carga fica leve, e quem usa
 * só um módulo não baixa os outros. `nome` é o export da página.
 */
function tela<M extends Record<string, unknown>>(carregar: () => Promise<M>, nome: keyof M) {
  return lazy(() => carregar().then((m) => ({ default: m[nome] as ComponentType })));
}

const Modulos = tela(() => import("./pages/Modulos"), "Modulos");
const Usuarios = tela(() => import("./pages/Usuarios"), "Usuarios");
const Setores = tela(() => import("./pages/Setores"), "Setores");
const MinhaConta = tela(() => import("./pages/MinhaConta"), "MinhaConta");
const Verificar = tela(() => import("./pages/documentos/Verificar"), "Verificar");
// Ofícios
const Painel = tela(() => import("./pages/Painel"), "Painel");
const Oficios = tela(() => import("./pages/Oficios"), "Oficios");
const OficioNovo = tela(() => import("./pages/OficioNovo"), "OficioNovo");
const OficioDetalhe = tela(() => import("./pages/oficio/OficioDetalhe"), "OficioDetalhe");
const Exclusoes = tela(() => import("./pages/Exclusoes"), "Exclusoes");
const Atividades = tela(() => import("./pages/Atividades"), "Atividades");
const TiposOficio = tela(() => import("./pages/TiposOficio"), "TiposOficio");
const Arquivos = tela(() => import("./pages/Arquivos"), "Arquivos");
// Documentos
const Documentos = tela(() => import("./pages/documentos/Documentos"), "Documentos");
const Documento = tela(() => import("./pages/documentos/Documento"), "Documento");
const Acervo = tela(() => import("./pages/documentos/Acervo"), "Acervo");
const ArquivoAcervo = tela(() => import("./pages/documentos/ArquivoAcervo"), "ArquivoAcervo");
const MapaAcervo = tela(() => import("./pages/documentos/MapaAcervo"), "MapaAcervo");
const ListaMestra = tela(() => import("./pages/documentos/ListaMestra"), "ListaMestra");
const Modelos = tela(() => import("./pages/documentos/Modelos"), "Modelos");
const Pastas = tela(() => import("./pages/documentos/Pastas"), "Pastas");
const Timbrado = tela(() => import("./pages/documentos/Timbrado"), "Timbrado");
// Manutenções Integradas
const InicioManutencao = tela(() => import("./pages/manutencao/Inicio"), "InicioManutencao");
const Quadro = tela(() => import("./pages/manutencao/Quadro"), "Quadro");
const Chamados = tela(() => import("./pages/manutencao/Chamados"), "Chamados");
const ChamadoNovo = tela(() => import("./pages/manutencao/ChamadoNovo"), "ChamadoNovo");
const ChamadoDetalhe = tela(() => import("./pages/manutencao/ChamadoDetalhe"), "ChamadoDetalhe");
const Preventivas = tela(() => import("./pages/manutencao/Preventivas"), "Preventivas");
const Avisos = tela(() => import("./pages/manutencao/Avisos"), "Avisos");
const Empresas = tela(() => import("./pages/manutencao/Empresas"), "Empresas");

function Protegido() {
  const { usuario, carregando } = useAuth();
  if (carregando) return <Carregando texto="Verificando sessão…" />;
  if (!usuario) return <Navigate to="/login" replace />;
  // Senha provisória, registro no conselho ou CPF faltando: nada abre antes de concluir o primeiro acesso
  if (usuario.trocar_senha || usuario.conselho_pendente || usuario.cpf_pendente) return <PrimeiroAcesso />;
  return <Outlet />;
}

/** Só entra quem foi habilitado no módulo (o MASTER sempre); os demais voltam para o Início. */
function ComAcesso({ modulo }: { modulo: Modulo }) {
  const { modulos } = useAuth();
  return modulos.includes(modulo) ? <Outlet /> : <Navigate to="/modulos" replace />;
}

/** Administrador do módulo Ofícios (as telas de administração desse módulo). */
function SoAdmin() {
  const { ehAdmin } = useAuth();
  return ehAdmin ? <Outlet /> : <Navigate to="/" replace />;
}

/** Administrador de um módulo específico (ADMIN do módulo ou MASTER). */
function SoAdminDe({ modulo, volta }: { modulo: Modulo; volta: string }) {
  const { ehAdminNo } = useAuth();
  return ehAdminNo(modulo) ? <Outlet /> : <Navigate to={volta} replace />;
}

/** Só o MASTER: a árvore de setores e a hierarquia (2.8). */
function SoMaster() {
  const { ehMaster } = useAuth();
  return ehMaster ? <Outlet /> : <Navigate to="/modulos" replace />;
}

/** MASTER ou administrador de algum módulo: gestão de usuários. */
function SoGestor() {
  const { ehGestor } = useAuth();
  return ehGestor ? <Outlet /> : <Navigate to="/modulos" replace />;
}

export function App() {
  return (
    <Suspense fallback={<Carregando />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        {/* Pública: conferência de um documento pelo código impresso no rodapé (QR code) */}
        <Route path="/verificar/:codigo?" element={<Verificar />} />
        <Route element={<Protegido />}>
          {/* Uma casca só para todos os módulos: o menu troca de módulo sem sair da tela */}
          <Route element={<Casca />}>
            {/* Compartilhadas: o Início (escolha do módulo), a gestão de usuários e a própria conta */}
            <Route path="modulos" element={<Modulos />} />
            <Route path="conta" element={<MinhaConta />} />
            <Route element={<SoGestor />}>
              <Route path="usuarios" element={<Usuarios />} />
            </Route>
            <Route element={<SoMaster />}>
              <Route path="setores" element={<Setores />} />
            </Route>

            {/* Módulo Manutenções Integradas */}
            <Route element={<ComAcesso modulo="MANUTENCAO" />}>
              <Route path="manutencao">
                <Route index element={<InicioManutencao />} />
                <Route path="quadro" element={<Quadro />} />
                <Route path="chamados" element={<Chamados />} />
                <Route path="chamados/novo" element={<ChamadoNovo />} />
                <Route path="chamados/:id" element={<ChamadoDetalhe />} />
                <Route path="preventivas" element={<Preventivas />} />
                <Route path="avisos" element={<Avisos />} />
                <Route element={<SoAdminDe modulo="MANUTENCAO" volta="/manutencao" />}>
                  <Route path="empresas" element={<Empresas />} />
                </Route>
                <Route path="*" element={<Navigate to="/manutencao" replace />} />
              </Route>
            </Route>

            {/* Módulo Documentos (o ofício se integra ao módulo Ofícios) */}
            <Route element={<ComAcesso modulo="DOCUMENTOS" />}>
              <Route path="documentos">
                <Route index element={<Documentos />} />
                <Route path="acervo" element={<Acervo />} />
                <Route path="acervo/mapa" element={<MapaAcervo />} />
                <Route path="acervo/:id" element={<ArquivoAcervo />} />
                <Route path="lista-mestra" element={<ListaMestra />} />
                <Route path=":id" element={<Documento />} />
                <Route element={<SoAdminDe modulo="DOCUMENTOS" volta="/documentos" />}>
                  <Route path="modelos" element={<Modelos />} />
                  <Route path="pastas" element={<Pastas />} />
                  <Route path="timbrado" element={<Timbrado />} />
                </Route>
                <Route path="*" element={<Navigate to="/documentos" replace />} />
              </Route>
            </Route>

            {/* Módulo Ofícios (mantém os endereços de sempre) */}
            <Route element={<ComAcesso modulo="OFICIOS" />}>
              <Route index element={<Painel />} />
              <Route path="oficios" element={<Oficios />} />
              <Route path="oficios/novo" element={<OficioNovo />} />
              <Route path="oficios/:id" element={<OficioDetalhe />} />
              <Route path="exclusoes" element={<Exclusoes />} />
              <Route path="atividades" element={<Atividades />} />
              <Route element={<SoAdmin />}>
                <Route path="tipos" element={<TiposOficio />} />
                <Route path="arquivos" element={<Arquivos />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
