import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, Users } from "lucide-react";
import { Link, Navigate } from "react-router-dom";
import { listarModulos } from "../api/endpoints";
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
export function Modulos() {
  const { usuario, ehGestor, modulos: liberados } = useAuth();
  const consulta = useQuery({ queryKey: ["modulos"], queryFn: listarModulos });
  const menu = useMenu(liberados);

  if (consulta.isPending) return <Carregando />;
  if (consulta.isError) return <ErroBox erro={consulta.error} />;

  const modulos = consulta.data;
  if (modulos.length === 1) return <Navigate to={modulos[0].rota} replace />;

  return (
    <div className="escolha-modulo">
      <header className="pagina-topo">
        <div>
          <h1>Olá, {usuario?.nome.split(" ")[0]}</h1>
          <p className="texto-suave">
            {modulos.length
              ? "Escolha por onde começar. Para trocar de módulo depois, use os botões no topo do menu."
              : "Você ainda não foi habilitado em nenhum módulo."}
          </p>
        </div>
      </header>

      {modulos.length === 0 ? (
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
