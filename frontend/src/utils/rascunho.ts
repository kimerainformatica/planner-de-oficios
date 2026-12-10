import { useEffect, useState } from "react";

/**
 * Formulário longo guardado neste navegador enquanto é preenchido: se a página fechar ou a sessão cair, o que foi
 * digitado volta. `vazio` diz quando não há nada para guardar. Chame `limpar` depois de enviar.
 */
export function useRascunho<T>(chave: string, inicial: T, vazio: (v: T) => boolean) {
  const [salvo] = useState(() => ler<T>(chave));
  const [valor, setValor] = useState<T>(salvo ? { ...inicial, ...salvo } : inicial);
  const [recuperado, setRecuperado] = useState(salvo !== null);

  useEffect(() => {
    try {
      if (vazio(valor)) localStorage.removeItem(chave);
      else localStorage.setItem(chave, JSON.stringify(valor));
    } catch {
      // navegador sem armazenamento: só não guarda o rascunho
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chave, valor]);

  function limpar() {
    try {
      localStorage.removeItem(chave);
    } catch {
      // idem
    }
    setValor(inicial);
    setRecuperado(false);
  }
  return { valor, setValor, recuperado, limpar };
}

function ler<T>(chave: string): Partial<T> | null {
  try {
    const texto = localStorage.getItem(chave);
    return texto ? (JSON.parse(texto) as Partial<T>) : null;
  } catch {
    return null;
  }
}
