import { useMutation } from "@tanstack/react-query";
import { BadgeCheck, KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { atualizarMeuRegistro, trocarMinhaSenha } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import { CamposRegistro, comConselhoSugerido, textoConselhos } from "../components/CamposRegistro";
import { useToast } from "../components/Toast";
import { Botao, Campo } from "../components/ui";

/** A própria conta: trocar a senha e manter o registro no conselho de classe. */
export function MinhaConta() {
  const { usuario, aplicarToken, atualizarEu } = useAuth();
  const avisar = useToast();
  const aceitos = usuario?.conselhos_exigidos ?? [];

  const [senhaAtual, setSenhaAtual] = useState("");
  const [senhaNova, setSenhaNova] = useState("");
  const [confirmacao, setConfirmacao] = useState("");
  const [erroSenha, setErroSenha] = useState<string | null>(null);
  const senha = useMutation({
    mutationFn: () => trocarMinhaSenha(senhaAtual, senhaNova),
    onSuccess: (token) => {
      aplicarToken(token);
      setSenhaAtual("");
      setSenhaNova("");
      setConfirmacao("");
      avisar("Senha trocada. As sessões abertas em outros computadores foram encerradas.");
    },
  });

  const [registro, setRegistro] = useState(() =>
    comConselhoSugerido(
      { conselho: usuario?.conselho ?? "", numero: usuario?.conselho_numero ?? "", uf: usuario?.conselho_uf ?? "" },
      aceitos,
    ),
  );
  const salvarRegistro = useMutation({
    mutationFn: () => atualizarMeuRegistro({ ...registro, numero: registro.numero.trim() }),
    onSuccess: (u) => {
      atualizarEu(u);
      avisar(u.conselho_registro ? `Registro salvo: ${u.conselho_registro}.` : "Registro removido.");
    },
  });

  if (!usuario) return null;

  function enviarSenha(e: FormEvent) {
    e.preventDefault();
    setErroSenha(senhaNova !== confirmacao ? "A confirmação não é igual à nova senha." : null);
    if (senhaNova === confirmacao) senha.mutate();
  }

  return (
    <>
      <header className="pagina-topo">
        <div>
          <h1>Minha conta</h1>
          <p className="texto-suave">
            {usuario.nome} · {usuario.login}
            {usuario.cargo_rotulo && ` · ${usuario.cargo_rotulo}`}
          </p>
        </div>
      </header>

      <div className="conta-grade">
        <form className="cartao formulario" onSubmit={enviarSenha}>
          <h2 className="cartao-titulo"><KeyRound size={18} aria-hidden /> Trocar a senha</h2>
          <Campo rotulo="Senha atual *">
            {(id) => <input id={id} className="input" type="password" required autoComplete="current-password"
              value={senhaAtual} onChange={(e) => setSenhaAtual(e.target.value)} />}
          </Campo>
          <Campo rotulo="Nova senha *" dica="Mínimo de 8 caracteres.">
            {(id) => <input id={id} className="input" type="password" required minLength={8} maxLength={128}
              autoComplete="new-password" value={senhaNova} onChange={(e) => setSenhaNova(e.target.value)} />}
          </Campo>
          <Campo rotulo="Repita a nova senha *">
            {(id) => <input id={id} className="input" type="password" required minLength={8} maxLength={128}
              autoComplete="new-password" value={confirmacao} onChange={(e) => setConfirmacao(e.target.value)} />}
          </Campo>
          {(erroSenha || senha.isError) && <div className="alerta-erro">{erroSenha ?? senha.error?.message}</div>}
          <div className="acoes-form">
            <Botao type="submit" carregando={senha.isPending}>Trocar a senha</Botao>
          </div>
        </form>

        <form className="cartao formulario" onSubmit={(e) => { e.preventDefault(); salvarRegistro.mutate(); }}>
          <h2 className="cartao-titulo"><BadgeCheck size={18} aria-hidden /> Registro no conselho de classe</h2>
          <p className="texto-suave">
            {aceitos.length
              ? `O seu cargo exige o registro no ${textoConselhos(aceitos)}.`
              : "O seu cargo não exige registro. Se você tiver um, pode informá-lo aqui."}
            {usuario.conselho_registro && <> Atual: <strong>{usuario.conselho_registro}</strong>.</>}
          </p>
          <CamposRegistro valor={registro} aoMudar={setRegistro} aceitos={aceitos} obrigatorio={aceitos.length > 0} />
          {salvarRegistro.isError && <div className="alerta-erro">{salvarRegistro.error.message}</div>}
          <div className="acoes-form">
            <Botao type="submit" carregando={salvarRegistro.isPending}>Salvar o registro</Botao>
          </div>
        </form>
      </div>
    </>
  );
}
