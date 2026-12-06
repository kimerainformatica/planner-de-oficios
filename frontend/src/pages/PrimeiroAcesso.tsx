import { AlertTriangle, KeyRound, LogOut } from "lucide-react";
import { useState, type FormEvent } from "react";
import { concluirPrimeiroAcesso } from "../api/endpoints";
import logo from "../assets/acqua-logo.svg";
import { useAuth } from "../auth/AuthContext";
import { CamposRegistro, comConselhoSugerido, REGISTRO_VAZIO, textoConselhos } from "../components/CamposRegistro";
import { SeletorTema } from "../components/SeletorTema";
import { Botao, Campo } from "../components/ui";

/**
 * Antes de usar o sistema: quem entrou com a senha provisória (criada ou redefinida por um administrador) escolhe a
 * própria senha, e quem tem um cargo da saúde informa o registro no conselho (CRO, COREN, CRM…). O servidor também
 * bloqueia o resto da API até isso ser concluído.
 */
export function PrimeiroAcesso() {
  const { usuario, aplicarToken, sair } = useAuth();
  const pedeSenha = Boolean(usuario?.trocar_senha);
  const pedeRegistro = Boolean(usuario?.conselho_pendente);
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
              {pedeSenha && pedeRegistro
                ? "Antes de começar, escolha a sua senha e informe o seu registro no conselho."
                : pedeSenha
                  ? "Antes de começar, troque a senha provisória por uma senha só sua."
                  : `O seu cargo (${usuario.cargo_rotulo}) exige o registro no ${textoConselhos(aceitos)}. Informe-o para continuar.`}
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
