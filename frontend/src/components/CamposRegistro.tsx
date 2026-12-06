import type { RegistroConselho } from "../types";
import { Campo } from "./ui";

/** Conselhos de classe (o servidor aceita os mesmos). */
export const CONSELHOS: Record<string, string> = {
  CRO: "Conselho Regional de Odontologia",
  COREN: "Conselho Regional de Enfermagem",
  CRM: "Conselho Regional de Medicina",
  CRTR: "Conselho Regional de Técnicos em Radiologia",
  CRF: "Conselho Regional de Farmácia",
  CRBM: "Conselho Regional de Biomedicina",
  CRN: "Conselho Regional de Nutricionistas",
  CRP: "Conselho Regional de Psicologia",
  CREFITO: "Conselho Regional de Fisioterapia e Terapia Ocupacional",
  CRESS: "Conselho Regional de Serviço Social",
};

export const UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI",
  "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"];

export const REGISTRO_VAZIO: RegistroConselho = { conselho: "", numero: "", uf: "" };

/** "CRO" | "CRO ou CRM ou COREN" */
export function textoConselhos(lista: string[]): string {
  return lista.join(" ou ");
}

/** Com um único conselho aceito para o cargo, ele já vem escolhido. */
export function comConselhoSugerido(r: RegistroConselho, aceitos: string[]): RegistroConselho {
  return !r.conselho && aceitos.length === 1 ? { ...r, conselho: aceitos[0] } : r;
}

/**
 * Conselho, número e UF do registro. `aceitos`: os conselhos que valem para o cargo (vazio: qualquer um).
 * `obrigatorio`: os três campos são exigidos; senão só quando algum deles foi preenchido (vão juntos).
 */
export function CamposRegistro({
  valor,
  aoMudar,
  aceitos,
  obrigatorio = false,
  desabilitado = false,
}: {
  valor: RegistroConselho;
  aoMudar: (r: RegistroConselho) => void;
  aceitos: string[];
  obrigatorio?: boolean;
  desabilitado?: boolean;
}) {
  const opcoes = aceitos.length ? aceitos : Object.keys(CONSELHOS);
  const mudar = (parte: Partial<RegistroConselho>) => aoMudar({ ...valor, ...parte });
  const exigir = obrigatorio || Boolean(valor.conselho || valor.numero.trim() || valor.uf);
  const marca = obrigatorio ? " *" : "";
  return (
    <div className="grade-registro">
      <Campo rotulo={`Conselho${marca}`}>
        {(id) => (
          <select id={id} className="input" value={valor.conselho} required={exigir} disabled={desabilitado}
            title={CONSELHOS[valor.conselho]} onChange={(e) => mudar({ conselho: e.target.value })}>
            <option value="">{obrigatorio ? "Escolha…" : "Nenhum"}</option>
            {opcoes.map((c) => <option key={c} value={c}>{c} · {CONSELHOS[c] ?? c}</option>)}
            {valor.conselho && !opcoes.includes(valor.conselho) && (
              <option value={valor.conselho}>{valor.conselho} (não vale para o cargo)</option>
            )}
          </select>
        )}
      </Campo>
      <Campo rotulo={`Número${marca}`}>
        {(id) => (
          <input id={id} className="input" maxLength={20} required={exigir} disabled={desabilitado} value={valor.numero}
            placeholder="Ex.: 123456" pattern="[0-9A-Za-z.\-/ ]*[0-9][0-9A-Za-z.\-/ ]*"
            title="Números (se precisar, também letras, ponto, hífen ou barra)" autoComplete="off"
            onChange={(e) => mudar({ numero: e.target.value })} />
        )}
      </Campo>
      <Campo rotulo={`UF${marca}`}>
        {(id) => (
          <select id={id} className="input" value={valor.uf} required={exigir} disabled={desabilitado}
            onChange={(e) => mudar({ uf: e.target.value })}>
            <option value="">UF</option>
            {UFS.map((uf) => <option key={uf} value={uf}>{uf}</option>)}
          </select>
        )}
      </Campo>
    </div>
  );
}
