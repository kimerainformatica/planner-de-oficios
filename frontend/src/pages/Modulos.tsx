import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, ClipboardCheck, ClipboardList, Receipt, Users } from "lucide-react";
import { Link, Navigate } from "react-router-dom";
import { entrarNaVisaoClinica, integracaoVisaoClinica, listarModulos } from "../api/endpoints";
import type { ModuloVisaoClinica } from "../types";
import { useAuth } from "../auth/AuthContext";
import { MODULO_MENU, useMenu } from "../components/menu";
import { Carregando, ErroBox } from "../components/ui";
import { ROTULO_PERFIL } from "../utils/formato";
import { ROTULO_PAPEL_MANUTENCAO } from "../utils/manutencao";
import { ROTULO_PAPEL_DOCUMENTOS } from "./documentos/comum";

/**
 * Início (o mesmo da Visão Clínica): um cartão por módulo que a pessoa pode abrir, com as funções dele e os
 * contadores do menu, para o caminho ficar à vista antes de escolher. Com um só módulo, entra direto nele.
 */
const ICONE_VISAO_CLINICA: Record<ModuloVisaoClinica, typeof Users> = {
  clinica: ClipboardList, faturamento: Receipt, auditorias: ClipboardCheck,
};

export function Modulos() {
  const { usuario, ehGestor, modulos: liberados } = useAuth();
  const consulta = useQuery({ queryKey: ["modulos"], queryFn: listarModulos });
  // Login único: os módulos da Visão Clínica liberados pelo MASTER aparecem aqui como cartões
  const visaoClinica = useQuery({ queryKey: ["integracao-visao-clinica"], queryFn: integracaoVisaoClinica });
  const entrar = useMutation({
    mutationFn: entrarNaVisaoClinica,
    // O passe vale 60 s e uma vez só: o navegador vai na hora para a Visão Clínica, que já abre o módulo
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const menu = useMenu(liberados);

  if (consulta.isPending || visaoClinica.isPending) return <Carregando />;
  if (consulta.isError) return <ErroBox erro={consulta.error} />;

  const modulos = consulta.data;
  // Fora do ar ou desligada: o Início segue só com os módulos daqui
  const cartoesVc = visaoClinica.data?.ligada ? visaoClinica.data.modulos : [];
  if (modulos.length === 1 && cartoesVc.length === 0) return <Navigate to={modulos[0].rota} replace />;
  const algum = modulos.length + cartoesVc.length > 0;

  return (
    <div className="escolha-modulo">
      <header className="pagina-topo">
        <div>
          <h1>Olá, {usuario?.nome.split(" ")[0]}</h1>
          <p className="texto-suave">
            {algum
              ? "Escolha por onde começar. Para trocar de módulo depois, use os botões no topo do menu."
              : "Você ainda não foi habilitado em nenhum módulo."}
          </p>
        </div>
      </header>

      {entrar.isError && <div className="alerta-erro" role="alert">{entrar.error.message}</div>}

      {!algum ? (
        <div className="aviso-vazio" role="status">
          Peça a um administrador para habilitar o seu acesso a um módulo e entre novamente.
        </div>
      ) : (
        <div className="escolha-grid">
          {modulos.map((m) => {
            const { Icone, nome, texto } = MODULO_MENU[m.modulo];
            const atalhos = (menu[m.modulo][0]?.itens ?? []).filter((a) => !a.para.includes("?novo="));
            const papel = m.modulo === "MANUTENCAO" ? ROTULO_PAPEL_MANUTENCAO[m.perfil]
              : m.modulo === "DOCUMENTOS" ? ROTULO_PAPEL_DOCUMENTOS[m.perfil] : ROTULO_PERFIL[m.perfil];
            return (
              <section key={m.modulo} className="escolha-card" aria-labelledby={`escolha-${m.modulo}`}>
                <div className="escolha-topo">
                  <span className="escolha-icone" aria-hidden><Icone size={22} /></span>
                  <div>
                    <b id={`escolha-${m.modulo}`}>{nome}</b>
                    <span>{texto}</span>
                    <span className="escolha-papel">{papel}</span>
                  </div>
                </div>
                {atalhos.length > 0 && (
                  <ul className="escolha-atalhos" aria-label={`Funções de ${nome}`}>
                    {atalhos.map((a) => (
                      <li key={a.para}>
                        <Link to={a.para} title={a.desc}>
                          <a.Icone size={15} aria-hidden />
                          <span>{a.rotulo}</span>
                          {a.contador ? (
                            <span className="nav-contador" aria-label={`${a.contador} ${a.aviso ?? ""}`}>{a.contador}</span>
                          ) : null}
                          <ChevronRight size={14} className="escolha-seta" aria-hidden />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
                <Link to={m.rota} className="escolha-entrar">Entrar em {nome} <ArrowRight size={14} /></Link>
              </section>
            );
          })}
          {cartoesVc.map((m) => {
            const Icone = ICONE_VISAO_CLINICA[m.modulo];
            const abrindo = entrar.isPending && entrar.variables === m.modulo;
            return (
              <section key={`vc-${m.modulo}`} className="escolha-card" aria-labelledby={`escolha-vc-${m.modulo}`}>
                <div className="escolha-topo">
                  <span className="escolha-icone" aria-hidden><Icone size={22} /></span>
                  <div>
                    <b id={`escolha-vc-${m.modulo}`}>{m.nome}</b>
                    <span>{m.descricao}</span>
                    <span className="escolha-papel">Visão Clínica · mesmo login</span>
                  </div>
                </div>
                <button type="button" className="escolha-entrar" disabled={entrar.isPending}
                  onClick={() => entrar.mutate(m.modulo)}>
                  {abrindo ? "Abrindo…" : <>Entrar em {m.nome} <ArrowRight size={14} /></>}
                </button>
              </section>
            );
          })}
          {ehGestor && (
            <section className="escolha-card" aria-labelledby="escolha-usuarios">
              <div className="escolha-topo">
                <span className="escolha-icone" aria-hidden><Users size={22} /></span>
                <div>
                  <b id="escolha-usuarios">Usuários</b>
                  <span>Cadastro de cada pessoa, cargo, registro no conselho e acesso aos módulos.</span>
                </div>
              </div>
              <Link to="/usuarios" className="escolha-entrar">Abrir Usuários <ArrowRight size={14} /></Link>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
