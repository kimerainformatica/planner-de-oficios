import { AlertTriangle, IdCard, KeyRound, LogOut } from "lucide-react";
import { useState, type FormEvent } from "react";
import { concluirPrimeiroAcesso } from "../api/endpoints";
import logo from "../assets/acqua-logo.svg";
import { useAuth } from "../auth/AuthContext";
import { CamposRegistro, comConselhoSugerido, REGISTRO_VAZIO, textoConselhos } from "../components/CamposRegistro";
import { SeletorTema } from "../components/SeletorTema";
import { Botao, Campo } from "../components/ui";

/** 000.000.000-00 enquanto digita. */
function formatarCpf(texto: string) {
  const d = texto.replace(/\D/g, "").slice(0, 11);
  return d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d{1,2})$/, ".$1-$2");
}

/** "a, b e c" */
function juntar(partes: string[]) {
  return partes.length <= 1 ? partes.join("") : `${partes.slice(0, -1).join(", ")} e ${partes[partes.length - 1]}`;
}

/**
 * Antes de usar o sistema: quem entrou com a senha provisória (criada ou redefinida por um administrador) escolhe a
 * própria senha, quem tem um cargo da saúde informa o registro no conselho (CRO, COREN, CRM…) e quem não tem CPF no
 * cadastro informa o CPF (2.10: identifica a pessoa e confere a assinatura do GOV.BR). O servidor também bloqueia o
 * resto da API até isso ser concluído.
 */
export function PrimeiroAcesso() {
  const { usuario, aplicarToken, sair } = useAuth();
  const pedeSenha = Boolean(usuario?.trocar_senha);
  const pedeRegistro = Boolean(usuario?.conselho_pendente);
  const pedeCpf = Boolean(usuario?.cpf_pendente);
  const [cpf, setCpf] = useState("");
  const aceitos = usuario?.conselhos_exigidos ?? [];

  const [senhaAtual, setSenhaAtual] = useState("");
  const [senhaNova, setSenhaNova] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const [registro, setRegistro] = useState(() =>
    comConselhoSugerido(
      usuario?.conselho && aceitos.includes(usuario.conselho)
        ? { conselho: usuario.conselho, numero: usuario.conselho_numero ?? "", uf: usuario.conselho_uf ?? "" }
        : REGISTRO_VAZIO,
      aceitos,
    ),
  );
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  if (!usuario) return null;

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setErro(null);
    if (pedeSenha && senhaNova !== confirmacao) {
      setErro("A confirmação não é igual à nova senha.");
      return;
    }
    setEnviando(true);
    try {
      aplicarToken(
        await concluirPrimeiroAcesso({
          ...(pedeSenha ? { senha_atual: senhaAtual, senha_nova: senhaNova } : {}),
          ...(pedeRegistro ? { registro: { ...registro, numero: registro.numero.trim() } } : {}),
          ...(pedeCpf ? { cpf } : {}),
        }),
      );
    } catch (err) {
      setErro(err instanceof Error ? err.message : "Não foi possível concluir");
    } finally {
      setEnviando(false);
    }
  }

  const primeiroNome = usuario.nome.split(" ")[0];
  return (
    <div className="primeiro-acesso">
      <div className="login-tema">
        <SeletorTema claro />
      </div>
      <form className="login-cartao primeiro-acesso-cartao" onSubmit={enviar}>
        <div className="login-marca">
          <img src={logo} alt="Instituto ACQUA" />
          <div>
            <h1>Bem-vindo(a), {primeiroNome}</h1>
            <p className="texto-suave">
              {pedeRegistro && !pedeSenha && !pedeCpf
                ? `O seu cargo (${usuario.cargo_rotulo}) exige o registro no ${textoConselhos(aceitos)}. Informe-o para continuar.`
                : pedeSenha && !pedeRegistro && !pedeCpf
                  ? "Antes de começar, troque a senha provisória por uma senha só sua."
                  : `Antes de começar, ${juntar([
                    ...(pedeSenha ? ["escolha a sua senha"] : []),
                    ...(pedeRegistro ? ["informe o seu registro no conselho"] : []),
                    ...(pedeCpf ? [pedeSenha || pedeRegistro ? "o seu CPF" : "informe o seu CPF"] : []),
                  ])}.`}
            </p>
          </div>
        </div>

        {pedeSenha && (
          <fieldset className="primeiro-acesso-bloco">
            <legend><KeyRound size={16} aria-hidden /> Senha</legend>
            <Campo rotulo="Senha provisória (a que você recebeu) *">
              {(id) => <input id={id} className="input" type="password" required autoComplete="current-password"
                autoFocus value={senhaAtual} onChange={(e) => setSenhaAtual(e.target.value)} />}
            </Campo>
            <Campo rotulo="Nova senha *" dica="Mínimo de 8 caracteres. Não compartilhe a sua senha.">
              {(id) => <input id={id} className="input" type="password" required minLength={8} maxLength={128}
                autoComplete="new-password" value={senhaNova} onChange={(e) => setSenhaNova(e.target.value)} />}
            </Campo>
            <Campo rotulo="Repita a nova senha *">
              {(id) => <input id={id} className="input" type="password" required minLength={8} maxLength={128}
                autoComplete="new-password" value={confirmacao} onChange={(e) => setConfirmacao(e.target.value)} />}
            </Campo>
          </fieldset>
        )}

        {pedeRegistro && (
          <fieldset className="primeiro-acesso-bloco">
            <legend>Registro no conselho de classe</legend>
            {pedeSenha && (
              <p className="texto-suave">
                O seu cargo ({usuario.cargo_rotulo}) exige o registro no {textoConselhos(aceitos)}.
              </p>
            )}
            <CamposRegistro valor={registro} aoMudar={setRegistro} aceitos={aceitos} obrigatorio />
          </fieldset>
        )}

        {pedeCpf ? (
          <fieldset className="primeiro-acesso-bloco">
            <legend><IdCard size={16} aria-hidden /> CPF</legend>
            <Campo rotulo="Seu CPF *"
              dica="Identifica você no sistema e confere as suas assinaturas pelo GOV.BR. Depois de salvo, só o administrador corrige.">
              {(id) => <input id={id} className="input" required inputMode="numeric" autoComplete="off"
                placeholder="000.000.000-00" maxLength={14} pattern="\d{3}\.\d{3}\.\d{3}-\d{2}"
                title="Os 11 números do CPF" value={cpf} onChange={(e) => setCpf(formatarCpf(e.target.value))} />}
            </Campo>
          </fieldset>
        ) : usuario.cpf_mascarado && (
          <p className="texto-suave">
            CPF no seu cadastro: <strong>{usuario.cpf_mascarado}</strong>. Se não for o seu, avise o administrador.
          </p>
        )}

        {erro && (
          <div className="alerta-erro" role="alert">
            <AlertTriangle size={18} aria-hidden />
            <span>{erro}</span>
          </div>
        )}
        <Botao type="submit" className="btn btn-primario btn-largo" carregando={enviando}>
          Salvar e entrar
        </Botao>
        <button type="button" className="btn btn-fantasma btn-largo" onClick={sair}>
          <LogOut size={16} aria-hidden /> Sair
        </button>
      </form>
    </div>
  );
}
