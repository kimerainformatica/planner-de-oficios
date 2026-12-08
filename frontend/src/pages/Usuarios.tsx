import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Pencil, RotateCcw, Search, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import {
  atualizarUsuario, criarUsuario, integracaoVisaoClinica, listarCargos, listarEmpresas, listarUsuarios, renomearCargo,
} from "../api/endpoints";
import { ROTULO_PAPEL_MANUTENCAO } from "../utils/manutencao";
import { ROTULO_PAPEL_DOCUMENTOS } from "./documentos/comum";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { Botao, Campo, Carregando, ErroBox, Modal } from "../components/ui";
import { CamposRegistro, comConselhoSugerido, textoConselhos } from "../components/CamposRegistro";
import type { AcessoModulo, CargoUsuario, Modulo, ModuloVC, Perfil, RegistroConselho, Usuario } from "../types";
import { ROTULO_PERFIL } from "../utils/formato";
import {
  ehModuloVC, modulosQueAdministra, MODULOS, MODULOS_VC, podeEditar, podeEditarAcesso, podeGerirConta,
} from "../utils/modulos";

const CLASSE_PERFIL: Record<Perfil, string> = {
  MASTER: "badge-master", ADMIN: "badge-admin", CLIENTE: "badge-neutro", TECNICO: "badge-tecnico",
};

type Escolha = "NENHUM" | "CLIENTE" | "ADMIN" | "TECNICO";

/** Nome do papel no módulo: nas Manutenções Integradas o cliente é o "operacional". */
function rotuloPapel(modulo: Modulo, perfil: Perfil): string {
  if (modulo === "MANUTENCAO") return ROTULO_PAPEL_MANUTENCAO[perfil];
  if (modulo === "DOCUMENTOS") return ROTULO_PAPEL_DOCUMENTOS[perfil];
  return ROTULO_PERFIL[perfil];
}

export function Usuarios() {
  const { usuario: eu, ehMaster } = useAuth();
  const consulta = useQuery({ queryKey: ["usuarios"], queryFn: () => listarUsuarios() });
  const [editando, setEditando] = useState<Usuario | "novo" | null>(null);
  const [vendoCargos, setVendoCargos] = useState(false);

  return (
    <>
      <header className="pagina-topo">
        <div>
          <h1>Usuários</h1>
          <p className="texto-suave">
            {ehMaster
              ? "Como MASTER, você gerencia todas as contas e o acesso aos dois módulos, inclusive o dos administradores."
              : "Você habilita pessoas nos módulos que administra. Administradores e masters são geridos pelo MASTER."}
          </p>
        </div>
        <div className="grupo">
          {ehMaster && (
            <button className="btn btn-secundario" onClick={() => setVendoCargos(true)}
              title="Renomear os cargos da lista (só o MASTER)">
              <Briefcase size={17} /> Cargos
            </button>
          )}
          <button className="btn btn-primario" onClick={() => setEditando("novo")}>
            <UserPlus size={18} /> Novo usuário
          </button>
        </div>
      </header>

      {consulta.isPending ? (
        <Carregando />
      ) : consulta.isError ? (
        <ErroBox erro={consulta.error} />
      ) : (
        <div className="tabela-box">
          <table className="tabela">
            <thead>
              <tr>
                <th>Nome</th>
                <th>Cargo</th>
                <th>Login</th>
                <th>Acesso aos módulos</th>
                <th>Situação</th>
                <th aria-label="Ações" />
              </tr>
            </thead>
            <tbody>
              {consulta.data.map((u) => (
                <tr key={u.id} className={u.ativo ? "" : "linha-inativa"}>
                  <td>
                    {u.nome}
                    {u.id === eu?.id && <small className="texto-suave"> (você)</small>}
                  </td>
                  <td>
                    {u.cargo_rotulo ?? <span className="texto-suave">—</span>}
                    {u.conselho_registro && <small className="texto-suave registro-linha">{u.conselho_registro}</small>}
                  </td>
                  <td>{u.login}</td>
                  <td>
                    <div className="acessos">
                      {u.perfil === "MASTER" ? (
                        <span className="badge badge-master">Master · todos os módulos</span>
                      ) : u.modulos.length === 0 ? (
                        <span className="texto-suave">Sem acesso</span>
                      ) : (
                        MODULOS.filter((m) => u.modulos.some((a) => a.modulo === m.modulo)).map((m) => {
                          const a = u.modulos.find((x) => x.modulo === m.modulo)!;
                          return (
                            <span key={m.modulo} className={`badge ${CLASSE_PERFIL[a.perfil]}`}>
                              {m.nome} · {rotuloPapel(m.modulo, a.perfil)}
                              {a.empresa_nome && ` · ${a.empresa_nome}`}
                            </span>
                          );
                        })
                      )}
                      {u.perfil !== "MASTER" &&
                        MODULOS_VC.filter((m) => u.modulos.some((a) => a.modulo === m.modulo)).map((m) => {
                          const aprova = u.modulos.find((x) => x.modulo === m.modulo)?.perfil === "ADMIN";
                          return (
                            <span key={m.modulo} className={`badge ${aprova ? "badge-admin" : "badge-neutro"}`}
                              title="Visão Clínica (mesmo login)">
                              {m.nome} · {aprova ? "aprova relatórios" : "usa"}
                            </span>
                          );
                        })}
                    </div>
                  </td>
                  <td>
                    <div className="acessos">
                      <span>{u.ativo ? "Ativo" : "Inativo"}</span>
                      {u.ativo && u.trocar_senha && (
                        <span className="badge badge-alerta" title="Troca a senha no próximo acesso">Senha provisória</span>
                      )}
                      {u.ativo && u.conselho_pendente && (
                        <span className="badge badge-alerta" title="Informa o registro no próximo acesso">
                          Falta o {textoConselhos(u.conselhos_exigidos)}
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="num">
                    <button className="btn btn-fantasma btn-pequeno" onClick={() => setEditando(u)}
                      disabled={!podeEditar(eu, u)}
                      title={podeEditar(eu, u) ? undefined : "Só o MASTER altera esta conta"}>
                      <Pencil size={15} /> Editar
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editando && (
        <ModalUsuario usuario={editando === "novo" ? null : editando} aoFechar={() => setEditando(null)} />
      )}
      {vendoCargos && <ModalCargos usuarios={consulta.data ?? []} aoFechar={() => setVendoCargos(false)} />}
    </>
  );
}

/** Só o MASTER: muda o nome com que cada cargo aparece (lista, menu, documentos novos). O código fica, então quem
 * tem o cargo continua com ele; os documentos já emitidos guardam o nome da época. */
function ModalCargos({ usuarios, aoFechar }: { usuarios: Usuario[]; aoFechar: () => void }) {
  const cargos = useQuery({ queryKey: ["cargos"], queryFn: listarCargos });
  const [busca, setBusca] = useState("");
  const termo = semAcento(busca.trim());
  const lista = (cargos.data ?? []).filter(
    (c) => !termo || semAcento(`${c.rotulo} ${c.rotulo_padrao} ${c.grupo}`).includes(termo),
  );
  const pessoas = (valor: string) => usuarios.filter((u) => u.cargo === valor).length;

  return (
    <Modal titulo="Nomes dos cargos" aoFechar={aoFechar}>
      <div className="formulario">
        <p className="texto-suave">
          O nome novo vale na lista de usuários, no menu e nos documentos criados daqui em diante. Quem já tem o cargo
          continua com ele; os documentos já emitidos mantêm o nome da época.
        </p>
        <Campo rotulo="Procurar cargo">
          {(id) => (
            <div className="cargo-busca">
              <Search size={15} aria-hidden />
              <input id={id} className="input" value={busca} onChange={(e) => setBusca(e.target.value)}
                placeholder="Ex.: enfermeiro, dentista, informática" />
            </div>
          )}
        </Campo>
        {cargos.isPending ? (
          <Carregando />
        ) : cargos.isError ? (
          <ErroBox erro={cargos.error} />
        ) : lista.length === 0 ? (
          <p className="texto-suave">Nenhum cargo com esse nome.</p>
        ) : (
          porGrupo(lista).map(([grupo, itens]) => (
            <section key={grupo} className="cargo-grupo" aria-label={grupo}>
              <h3>{grupo}</h3>
              {itens.map((c) => <LinhaCargo key={`${c.valor}:${c.rotulo}`} cargo={c} pessoas={pessoas(c.valor)} />)}
            </section>
          ))
        )}
      </div>
    </Modal>
  );
}

function LinhaCargo({ cargo, pessoas }: { cargo: CargoUsuario; pessoas: number }) {
  const { usuario: eu, atualizarEu } = useAuth();
  const avisar = useToast();
  const queryClient = useQueryClient();
  const [nome, setNome] = useState(cargo.rotulo);
  const mudou = nome.trim().replace(/\s+/g, " ") !== cargo.rotulo;
  const renomeado = cargo.rotulo !== cargo.rotulo_padrao;

  const salvar = useMutation({
    mutationFn: (rotulo: string) => renomearCargo(cargo.valor, rotulo),
    onSuccess: (novo) => {
      queryClient.setQueryData<CargoUsuario[]>(["cargos"], (lista) =>
        lista?.map((c) => (c.valor === novo.valor ? novo : c)));
      queryClient.invalidateQueries({ queryKey: ["usuarios"] });
      if (eu && eu.cargo === novo.valor) atualizarEu({ ...eu, cargo_rotulo: novo.rotulo });
      avisar(novo.rotulo === cargo.rotulo ? "Nenhuma mudança." : `Cargo renomeado para ${novo.rotulo}.`);
    },
  });

  function enviar(e: FormEvent) {
    e.preventDefault();
    if (mudou) salvar.mutate(nome);
  }

  return (
    <form className="cargo-linha" onSubmit={enviar}>
      <div className="cargo-nome">
        <input className="input" value={nome} maxLength={120} onChange={(e) => setNome(e.target.value)}
          aria-label={`Nome do cargo ${cargo.rotulo}`} />
        <small className="texto-suave">
          {pessoas === 0 ? "Ninguém com este cargo" : pessoas === 1 ? "1 pessoa" : `${pessoas} pessoas`}
          {renomeado && ` · nome original: ${cargo.rotulo_padrao}`}
          {cargo.conselhos.length > 0 && ` · exige ${cargo.conselhos.join(" ou ")}`}
        </small>
        {salvar.isError && <div className="alerta-erro" role="alert">{salvar.error.message}</div>}
      </div>
      {(mudou || salvar.isPending) && (
        <Botao type="submit" className="btn btn-primario btn-pequeno" carregando={salvar.isPending}>Salvar</Botao>
      )}
      {renomeado && (
        <button type="button" className="btn btn-fantasma btn-pequeno" disabled={salvar.isPending}
          title={`Voltar ao nome original: ${cargo.rotulo_padrao}`}
          aria-label={`Voltar ao nome original de ${cargo.rotulo}`} onClick={() => salvar.mutate("")}>
          <RotateCcw size={14} />
        </button>
      )}
    </form>
  );
}

/** Para procurar sem ligar para acentos e maiúsculas. */
function semAcento(texto: string): string {
  return texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Os cargos por grupo, na ordem da lista (cada grupo vira um bloco com título no campo de seleção). */
function porGrupo(lista: CargoUsuario[]): [string, CargoUsuario[]][] {
  const grupos = new Map<string, CargoUsuario[]>();
  for (const c of lista) grupos.set(c.grupo, [...(grupos.get(c.grupo) ?? []), c]);
  return [...grupos];
}

function escolhaAtual(u: Usuario | null, modulo: Modulo | ModuloVC): Escolha {
  return (u?.modulos.find((a) => a.modulo === modulo)?.perfil as Escolha | undefined) ?? "NENHUM";
}

/** Na Visão Clínica: sem acesso, usa (CLIENTE) ou, em Auditorias, usa e aprova os relatórios (ADMIN). */
function escolhaVc(u: Usuario | null, modulo: ModuloVC): Escolha {
  return u?.perfil === "MASTER" ? "NENHUM" : escolhaAtual(u, modulo);
}

function ModalUsuario({ usuario, aoFechar }: { usuario: Usuario | null; aoFechar: () => void }) {
  const { usuario: eu, ehMaster } = useAuth();
  const avisar = useToast();
  const queryClient = useQueryClient();
  const ehEu = usuario !== null && usuario.id === eu?.id;
  const meus = modulosQueAdministra(eu);
  // Sem permissão para mexer na conta (nome, login, senha, situação): só o acesso aos módulos
  const contaLiberada = usuario === null || podeGerirConta(eu, usuario);
  const acessoLiberado = usuario === null ? true : podeEditarAcesso(eu, usuario);

  const [nome, setNome] = useState(usuario?.nome ?? "");
  const [login, setLogin] = useState(usuario?.login ?? "");
  const [cargo, setCargo] = useState(usuario?.cargo ?? ""); // código do cargo; "" = sem cargo definido
  const cargos = useQuery({ queryKey: ["cargos"], queryFn: listarCargos, staleTime: 10 * 60_000 });
  const [matricula, setMatricula] = useState(usuario?.matricula ?? "");
  const [cpf, setCpf] = useState(""); // em branco mantém o atual (que só aparece mascarado)
  const [removerCpf, setRemoverCpf] = useState(false);
  const [senha, setSenha] = useState("");
  // Senha definida por outra pessoa é provisória: a dona da conta troca no próximo acesso
  const [exigirTroca, setExigirTroca] = useState(usuario?.trocar_senha ?? true);
  const registroOriginal: RegistroConselho = {
    conselho: usuario?.conselho ?? "", numero: usuario?.conselho_numero ?? "", uf: usuario?.conselho_uf ?? "",
  };
  const [registro, setRegistro] = useState<RegistroConselho>(registroOriginal);
  const conselhosDo = (valor: string) => cargos.data?.find((c) => c.valor === valor)?.conselhos ?? [];
  const aceitos = conselhosDo(cargo);
  const registroMudou = (["conselho", "numero", "uf"] as const).some((k) => registro[k].trim() !== registroOriginal[k]);
  const [ativo, setAtivo] = useState(usuario?.ativo ?? true);
  const [master, setMaster] = useState(usuario?.perfil === "MASTER");
  const [acesso, setAcesso] = useState<Record<Modulo, Escolha>>(() => {
    const base = Object.fromEntries(MODULOS.map((m) => [m.modulo, escolhaAtual(usuario, m.modulo)])) as Record<Modulo, Escolha>;
    // Novo usuário criado por um administrador já começa habilitado no primeiro módulo dele
    if (!usuario && !ehMaster && meus.length) base[meus[0]] = "CLIENTE";
    return base;
  });
  // Regra: todo operacional (cliente ou admin) da Manutenção também usa o módulo Ofícios
  const operacional = acesso.MANUTENCAO === "CLIENTE" || acesso.MANUTENCAO === "ADMIN";
  function mudarAcesso(modulo: Modulo, valor: Escolha) {
    setAcesso((a) => {
      const novo = { ...a, [modulo]: valor };
      const virouOperacional = modulo === "MANUTENCAO" && (valor === "CLIENTE" || valor === "ADMIN");
      if (virouOperacional && novo.OFICIOS === "NENHUM" && meus.includes("OFICIOS")) novo.OFICIOS = "CLIENTE";
      return novo;
    });
  }
  // Empresa do técnico (só nas Manutenções Integradas)
  const [empresaTecnico, setEmpresaTecnico] = useState<number | "">(
    usuario?.modulos.find((a) => a.modulo === "MANUTENCAO")?.empresa_id ?? "",
  );
  const empresas = useQuery({
    queryKey: ["empresas-manutencao"],
    queryFn: () => listarEmpresas(),
    enabled: meus.includes("MANUTENCAO"),
  });

  // Módulos da Visão Clínica (login único): no mesmo cadastro de acessos; só o MASTER libera, e só aparecem com a
  // integração ligada (desligada, o que a pessoa já tem é mantido)
  const integracao = useQuery({ queryKey: ["integracao-visao-clinica"], queryFn: integracaoVisaoClinica, enabled: ehMaster });
  const vcLigada = ehMaster && Boolean(integracao.data?.ligada);
  const [vc, setVc] = useState<Record<ModuloVC, Escolha>>(
    () => Object.fromEntries(MODULOS_VC.map((m) => [m.modulo, escolhaVc(usuario, m.modulo)])) as Record<ModuloVC, Escolha>,
  );
  function acessosVc(): AcessoModulo[] {
    if (!ehMaster) return []; // o admin de um módulo daqui não mexe nos da Visão Clínica (a API mantém)
    if (!vcLigada) return (usuario?.modulos ?? []).filter((a) => ehModuloVC(a.modulo) && a.perfil !== "MASTER");
    return MODULOS_VC.filter((m) => vc[m.modulo] !== "NENHUM").map((m) => ({ modulo: m.modulo, perfil: vc[m.modulo] as Perfil }));
  }

  // Só os módulos que o editor administra podem ser alterados; o administrador de um módulo só o MASTER troca
  const editavel = (m: Modulo) => acessoLiberado && !ehEu && !master && meus.includes(m) && (ehMaster || escolhaAtual(usuario, m) !== "ADMIN");

  const salvar = useMutation({
    mutationFn: () => {
      const modulos: AcessoModulo[] = MODULOS.filter((m) => meus.includes(m.modulo) && acesso[m.modulo] !== "NENHUM").map(
        (m) => ({
          modulo: m.modulo,
          perfil: acesso[m.modulo] as Perfil,
          ...(acesso[m.modulo] === "TECNICO" ? { empresa_id: empresaTecnico === "" ? null : empresaTecnico } : {}),
        }),
      );
      modulos.push(...acessosVc());
      if (!usuario) {
        return criarUsuario({ nome: nome.trim(), login: login.trim(), senha, master, modulos,
          cargo: cargo || null, matricula: matricula.trim(), ...(cpf.trim() ? { cpf: cpf.trim() } : {}),
          ...(registroMudou ? { registro: { ...registro, numero: registro.numero.trim() } } : {}) });
      }
      return atualizarUsuario(usuario.id, {
        ...(contaLiberada
          ? {
              nome: nome.trim(),
              ...(cargo !== (usuario.cargo ?? "") ? { cargo: cargo || null } : {}),
              ...(matricula.trim() !== (usuario.matricula ?? "") ? { matricula: matricula.trim() } : {}),
              ...(removerCpf ? { cpf: "" } : cpf.trim() ? { cpf: cpf.trim() } : {}),
              ...(login.trim() !== usuario.login ? { login: login.trim() } : {}),
              ...(senha ? { senha } : {}),
              ...(registroMudou ? { registro: { ...registro, numero: registro.numero.trim() } } : {}),
              ...(!ehEu && (senha || exigirTroca !== usuario.trocar_senha) ? { exigir_troca_senha: exigirTroca } : {}),
              ...(ehEu ? {} : { ativo }),
            }
          : {}),
        ...(ehMaster && !ehEu && master !== (usuario.perfil === "MASTER") ? { master } : {}),
        ...(acessoLiberado && !ehEu && !master ? { modulos } : {}),
      });
    },
    onSuccess: (u) => {
      queryClient.invalidateQueries({ queryKey: ["usuarios"] });
      avisar(usuario ? `Usuário ${u.nome} atualizado.` : `Usuário ${u.nome} criado.`);
      aoFechar();
    },
  });

  function enviar(e: FormEvent) {
    e.preventDefault();
    if (!usuario && !ehMaster && !MODULOS.some((m) => meus.includes(m.modulo) && acesso[m.modulo] !== "NENHUM")) {
      salvar.reset();
      avisar("Habilite o usuário em pelo menos um módulo.");
      return;
    }
    salvar.mutate();
  }

  return (
    <Modal titulo={usuario ? `Editar ${usuario.nome}` : "Novo usuário"} aoFechar={aoFechar}>
      <form className="formulario" onSubmit={enviar}>
        {!contaLiberada && (
          <div className="alerta-info" role="note">
            <span>
              Esta conta também usa módulos que você não administra (ou é de um administrador): você altera só o acesso aos
              seus módulos.
            </span>
          </div>
        )}
        <Campo rotulo="Nome *">
          {(id) => <input id={id} className="input" required maxLength={120} value={nome} autoFocus disabled={!contaLiberada}
            onChange={(e) => setNome(e.target.value)} />}
        </Campo>
        <Campo rotulo="Cargo"
          dica="Identifica a pessoa (lista de usuários e menu) e sai no bloco de assinatura dos documentos. Não dá acesso a nada.">
          {(id) => (
            <select id={id} className="input" value={cargo} disabled={!contaLiberada || cargos.isLoading}
              onChange={(e) => {
                setCargo(e.target.value);
                setRegistro((r) => comConselhoSugerido(r, conselhosDo(e.target.value)));
              }}>
              <option value="">{cargos.isLoading ? "Carregando…" : "Sem cargo definido"}</option>
              {cargo && cargos.data && !cargos.data.some((c) => c.valor === cargo) && (
                <option value={cargo}>{usuario?.cargo_rotulo ?? cargo}</option>
              )}
              {porGrupo(cargos.data ?? []).map(([grupo, itens]) => (
                <optgroup key={grupo} label={grupo}>
                  {itens.map((c) => <option key={c.valor} value={c.valor}>{c.rotulo}</option>)}
                </optgroup>
              ))}
            </select>
          )}
        </Campo>
        <fieldset className="registro-conselho">
          <legend>Registro no conselho de classe{aceitos.length ? ` · obrigatório (${textoConselhos(aceitos)})` : ""}</legend>
          <CamposRegistro valor={registro} aoMudar={setRegistro} aceitos={aceitos} desabilitado={!contaLiberada} />
          <small className="texto-suave">
            {aceitos.length
              ? "O cargo exige o registro. Se ficar em branco, a pessoa informa no próximo acesso (antes de usar o sistema)."
              : "Opcional para este cargo."}
          </small>
        </fieldset>
        <div className="grade-2">
          <Campo rotulo="Matrícula / ID">
            {(id) => <input id={id} className="input" maxLength={30} value={matricula} disabled={!contaLiberada}
              onChange={(e) => setMatricula(e.target.value)} />}
          </Campo>
          <Campo rotulo="CPF"
            dica={`Identifica a pessoa e confere quem assinou pelo GOV.BR. Sem ele, a pessoa informa no próximo acesso.${usuario?.cpf_mascarado ? " Deixe em branco para manter o atual." : ""}`}>
            {(id) => <input id={id} className="input" maxLength={14} inputMode="numeric" autoComplete="off" value={cpf}
              placeholder={usuario?.cpf_mascarado ?? "000.000.000-00"} disabled={!contaLiberada || removerCpf}
              onChange={(e) => setCpf(e.target.value)} />}
          </Campo>
        </div>
        {usuario?.cpf_mascarado && contaLiberada && (
          <label className="checkbox">
            <input type="checkbox" checked={removerCpf} onChange={(e) => { setRemoverCpf(e.target.checked); setCpf(""); }} />
            Remover o CPF do cadastro
          </label>
        )}
        <Campo rotulo="Login *"
          dica={usuario ? "Usado para entrar no sistema. Se mudar, avise o usuário (a senha continua a mesma)." : "Letras, números, ponto, hífen ou _"}>
          {(id) => <input id={id} className="input" required minLength={3} maxLength={60} pattern="[A-Za-z0-9._\-]+"
            value={login} disabled={!contaLiberada} onChange={(e) => setLogin(e.target.value)} />}
        </Campo>
        <Campo rotulo={usuario ? "Nova senha" : "Senha provisória *"}
          dica={usuario ? "Deixe em branco para manter a atual."
            : "Mínimo de 8 caracteres. A pessoa troca por uma senha dela no primeiro acesso."}>
          {(id) => <input id={id} className="input" type="password" autoComplete="new-password" minLength={8}
            required={!usuario} value={senha} disabled={!contaLiberada} onChange={(e) => {
              if (!senha && e.target.value) setExigirTroca(true); // senha redefinida: provisória, a não ser que desmarque
              setSenha(e.target.value);
            }} />}
        </Campo>
        {usuario && !ehEu && contaLiberada && (
          <label className="checkbox">
            <input type="checkbox" checked={exigirTroca} onChange={(e) => setExigirTroca(e.target.checked)} />
            Pedir uma nova senha no próximo acesso (senha provisória)
          </label>
        )}

        <fieldset className="acesso-modulos">
          <legend>Acesso aos módulos</legend>
          {ehMaster && (
            <label className="checkbox">
              <input type="checkbox" checked={master} disabled={ehEu} onChange={(e) => setMaster(e.target.checked)} />
              Master: acesso total a todos os módulos e gestão de administradores
            </label>
          )}
          {master ? (
            <p className="texto-suave">O master entra em todos os módulos como administrador geral.</p>
          ) : (
            MODULOS.map((m) => (
              <Campo key={m.modulo} rotulo={m.nome}
                dica={
                  ehEu ? "Você não pode mudar o próprio acesso."
                    : m.modulo === "OFICIOS" && operacional && acesso.OFICIOS === "NENHUM"
                      ? "O operacional da Manutenção recebe acesso de cliente aos Ofícios automaticamente."
                    : m.modulo === "OFICIOS" && operacional
                      ? "Todo operacional da Manutenção usa os Ofícios (cliente ou administrador)."
                    : !meus.includes(m.modulo) ? "Você não administra este módulo."
                    : !editavel(m.modulo) ? "Só o MASTER altera o acesso de administradores."
                    : undefined
                }>
                {(id) => (
                  <>
                    <select id={id} className="input" value={acesso[m.modulo]} disabled={!editavel(m.modulo)}
                      onChange={(e) => mudarAcesso(m.modulo, e.target.value as Escolha)}>
                      {/* operacional da Manutenção não fica sem o Planner */}
                      {!(m.modulo === "OFICIOS" && operacional && acesso.OFICIOS !== "NENHUM") && (
                        <option value="NENHUM">Sem acesso</option>
                      )}
                      {m.modulo === "MANUTENCAO" ? (
                        <>
                          <option value="CLIENTE">Operacional (abre e acompanha os chamados)</option>
                          <option value="TECNICO">Técnico (atende os chamados de uma empresa)</option>
                        </>
                      ) : m.modulo === "DOCUMENTOS" ? (
                        <option value="CLIENTE">Redator (redige e assina ofícios e memorandos)</option>
                      ) : (
                        <option value="CLIENTE">Cliente</option>
                      )}
                      {(ehMaster || acesso[m.modulo] === "ADMIN") && <option value="ADMIN">Administrador</option>}
                    </select>
                    {m.modulo === "MANUTENCAO" && acesso.MANUTENCAO === "TECNICO" && (
                      <select className="input" aria-label="Empresa do técnico" required disabled={!editavel(m.modulo)}
                        value={empresaTecnico} onChange={(e) => setEmpresaTecnico(e.target.value ? Number(e.target.value) : "")}>
                        <option value="">Empresa do técnico…</option>
                        {(empresas.data ?? [])
                          .filter((x) => x.ativo || x.id === empresaTecnico)
                          .map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}
                        {!empresas.data && empresaTecnico !== "" && (
                          <option value={empresaTecnico}>
                            {usuario?.modulos.find((a) => a.modulo === "MANUTENCAO")?.empresa_nome ?? "Empresa atual"}
                          </option>
                        )}
                      </select>
                    )}
                  </>
                )}
              </Campo>
            ))
          )}
          {vcLigada && !master && (
            <div className="acesso-vc">
              <h3 className="acesso-vc-titulo">Visão Clínica · mesmo login</h3>
              {MODULOS_VC.map((m) => (
                <Campo key={m.modulo} rotulo={`${m.nome} (${m.descricao})`}
                  dica={ehEu ? "Você não pode mudar o próprio acesso." : undefined}>
                  {(id) => (
                    <select id={id} className="input" value={vc[m.modulo]} disabled={ehEu}
                      onChange={(e) => setVc((a) => ({ ...a, [m.modulo]: e.target.value as Escolha }))}>
                      <option value="NENHUM">Sem acesso</option>
                      <option value="CLIENTE">Usa</option>
                      {m.modulo === "VC_AUDITORIAS" && <option value="ADMIN">Usa e aprova os relatórios (diretoria)</option>}
                    </select>
                  )}
                </Campo>
              ))}
              <p className="texto-suave">
                A pessoa vê um cartão no Início e entra lá sem digitar a senha de novo. Tirar um acesso, trocar a senha,
                bloquear ou sair daqui encerra as sessões abertas na Visão Clínica. Quem usa a Visão Clínica só tem a conta
                alterada pelo MASTER.
              </p>
            </div>
          )}
          {vcLigada && master && (
            <p className="texto-suave">Na Visão Clínica, o master entra como administrador, em todos os módulos.</p>
          )}
        </fieldset>

        {usuario && !ehEu && contaLiberada && (
          <label className="checkbox">
            <input type="checkbox" checked={ativo} onChange={(e) => setAtivo(e.target.checked)} />
            Usuário ativo (desmarque para bloquear o acesso)
          </label>
        )}
        {salvar.isError && <div className="alerta-erro">{salvar.error.message}</div>}
        <div className="acoes-form">
          <button type="button" className="btn btn-secundario" onClick={aoFechar}>Cancelar</button>
          <Botao type="submit" carregando={salvar.isPending}>{usuario ? "Salvar" : "Criar usuário"}</Botao>
        </div>
      </form>
    </Modal>
  );
}
