"""Liga os usuários da Visão Clínica aos do PLANNER ACQUA (etapa 1 da integração: login único).

Uso (dentro de backend/):
    python -m scripts.vincular_visao_clinica --vc-env "C:\\...\\kimera-dashboard-sisreg-main\\server\\.env" --por joao.dantas
    python -m scripts.vincular_visao_clinica ... --par francivaldo.coelho=francivaldo.pinto --par ... --aplicar

- Sem `--aplicar` só mostra o que faria. Nada muda.
- Liga pelo mesmo login, ou pelos pares `--par login_na_visao_clinica=login_no_planner` (mesma pessoa, logins
  diferentes). Quem não tiver correspondente fica só na Visão Clínica, com o login de lá (ex.: a conta "master",
  que vira a conta de emergência).
- Na Visão Clínica grava `usuarios.planner_id` (o usuário de lá não é recriado nem renumerado: o histórico de
  auditorias, relatórios e importações continua ligado a ele).
- No PLANNER ACQUA copia os acessos que a pessoa já tem lá para o cadastro de acessos (módulos VC_CLINICA,
  VC_FATURAMENTO e VC_AUDITORIAS; "aprova relatórios" = administrador em Auditorias) e, se o cargo for diferente, usa o cargo da Visão Clínica (o da função, que define o núcleo das
  auditorias). `--manter-cargo` deixa o cargo do PLANNER ACQUA como está.
- Lê a conexão do banco da Visão Clínica do server/.env dela (DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME) e não
  mostra a senha. A Visão Clínica precisa estar na versão com a migração 17 (coluna `planner_id`).
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import pymysql
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Modulo, Perfil, Usuario, UsuarioModulo
from app.services import cargos
from app.services.auditoria import Acao, registrar

# coluna de acesso na Visão Clínica -> módulo daqui
ACESSOS = (("acesso_clinica", Modulo.VC_CLINICA), ("acesso_faturamento", Modulo.VC_FATURAMENTO),
           ("acesso_auditorias", Modulo.VC_AUDITORIAS))
FORCA = {None: 0, Perfil.CLIENTE: 1, Perfil.ADMIN: 2}


@dataclass
class Vinculo:
    vc: dict  # linha de usuarios da Visão Clínica
    planner: Usuario | None
    motivo: str  # "já vinculado", "mesmo login", "par informado" ou "sem correspondente"
    # o que muda no PLANNER ACQUA: Modulo -> Perfil (CLIENTE usa; ADMIN em Auditorias aprova) e "cargo" -> código
    mudancas: dict = field(default_factory=dict)


def _desejado(v: dict, modulo: Modulo) -> Perfil | None:
    """O acesso que a pessoa tem lá, no formato daqui."""
    coluna = next(c for c, m in ACESSOS if m == modulo)
    if not v.get(coluna):
        return None
    return Perfil.ADMIN if modulo == Modulo.VC_AUDITORIAS and v.get("aprova_auditorias") else Perfil.CLIENTE


def ler_env(caminho: Path) -> dict[str, str]:
    env = {}
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            chave, valor = linha.split("=", 1)
            env[chave.strip()] = valor.strip().strip('"').strip("'")
    return env


def conectar_vc(env: dict[str, str]):
    return pymysql.connect(host=env.get("DB_HOST") or "127.0.0.1", port=int(env.get("DB_PORT") or 3306),
                           user=env.get("DB_USER") or "dashboard", password=env.get("DB_PASSWORD", ""),
                           database=env.get("DB_NAME") or "dashboard_sisreg", charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor, autocommit=False)


def planejar(vc_usuarios: list[dict], planner_usuarios: list[Usuario], pares: dict[str, str],
             manter_cargo: bool = False) -> list[Vinculo]:
    """Quem liga com quem e o que muda no PLANNER ACQUA. Erros de dados (par com login inexistente, a mesma pessoa
    do PLANNER ACQUA ligada a dois usuários de lá) levantam ValueError antes de qualquer gravação."""
    por_login = {u.login.lower(): u for u in planner_usuarios}
    por_id = {u.id: u for u in planner_usuarios}
    logins_vc = {v["usuario"].lower() for v in vc_usuarios}
    for de, para in pares.items():
        if de not in logins_vc:
            raise ValueError(f"--par {de}={para}: não existe o login {de} na Visão Clínica")
        if para not in por_login:
            raise ValueError(f"--par {de}={para}: não existe o login {para} no PLANNER ACQUA")

    plano: list[Vinculo] = []
    for v in sorted(vc_usuarios, key=lambda x: x["usuario"].lower()):
        login = v["usuario"].lower()
        if v.get("planner_id"):
            alvo, motivo = por_id.get(v["planner_id"]), "já vinculado"
            if alvo is None:
                raise ValueError(f"{v['usuario']}: vinculado a um usuário que não existe mais no PLANNER ACQUA")
        elif login in pares:
            alvo, motivo = por_login[pares[login]], "par informado"
        elif login in por_login:
            alvo, motivo = por_login[login], "mesmo login"
        else:
            alvo, motivo = None, "sem correspondente"
        item = Vinculo(v, alvo, motivo)
        if alvo is not None:
            for _, modulo in ([] if alvo.eh_master else ACESSOS):  # o MASTER já tem tudo
                atual = next((a.perfil for a in alvo.modulos if a.modulo == modulo), None)
                desejado = _desejado(v, modulo)
                if FORCA[desejado] > FORCA[atual]:  # soma: nunca tira nem rebaixa acesso
                    item.mudancas[modulo] = desejado
            cargo_vc = v.get("cargo")
            if not manter_cargo and cargo_vc and cargo_vc != alvo.cargo and cargos.POR_VALOR.get(cargo_vc):
                item.mudancas["cargo"] = cargo_vc
        plano.append(item)

    ligados: dict[int, str] = {}
    for item in plano:
        if item.planner is not None:
            if item.planner.id in ligados:
                raise ValueError(f"{item.planner.login} do PLANNER ACQUA ficaria ligado a {ligados[item.planner.id]} "
                                 f"e a {item.vc['usuario']} da Visão Clínica")
            ligados[item.planner.id] = item.vc["usuario"]
    return plano


def _texto(item: Vinculo) -> str:
    if item.planner is None:
        return f"  {item.vc['usuario']:<22} fica só na Visão Clínica (login local)"
    partes = []
    for _, modulo in ACESSOS:
        if modulo in item.mudancas:
            aprova = " (aprova)" if item.mudancas[modulo] == Perfil.ADMIN else ""
            partes.append(f"+{modulo.value.removeprefix('VC_').lower()}{aprova}")
    if "cargo" in item.mudancas:
        partes.append(f"cargo: {cargos.rotulo(item.planner.cargo) or '—'} -> {cargos.rotulo(item.mudancas['cargo'])}")
    return (f"  {item.vc['usuario']:<22} -> {item.planner.login:<20} ({item.motivo})"
            + (f"  {'; '.join(partes)}" if partes else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vc-env", required=True, type=Path, help="server/.env da Visão Clínica")
    parser.add_argument("--por", required=True, help="login de quem faz o vínculo (vai no histórico)")
    parser.add_argument("--par", action="append", default=[], help="login_na_visao_clinica=login_no_planner")
    parser.add_argument("--manter-cargo", action="store_true", help="não troca o cargo no PLANNER ACQUA")
    parser.add_argument("--aplicar", action="store_true", help="grava (sem isto, só mostra)")
    args = parser.parse_args()
    pares = {}
    for p in args.par:
        de, _, para = p.partition("=")
        if not de or not para:
            parser.error(f"--par {p}: use login_na_visao_clinica=login_no_planner")
        pares[de.strip().lower()] = para.strip().lower()

    vc = conectar_vc(ler_env(args.vc_env))
    try:
        with vc.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                        "AND TABLE_NAME = 'usuarios' AND COLUMN_NAME = 'planner_id'")
            if not cur.fetchone()["n"]:
                raise SystemExit("A Visão Clínica ainda não tem a coluna planner_id: atualize-a e abra o servidor "
                                 "dela uma vez (migração 17) antes de vincular.")
            cur.execute("SELECT id, usuario, nome, papel, ativo, cargo, acesso_clinica, acesso_faturamento, "
                        "acesso_auditorias, aprova_auditorias, planner_id FROM usuarios")
            vc_usuarios = list(cur.fetchall())

        with SessionLocal() as db:
            cargos.carregar_nomes(db)
            por = db.scalar(select(Usuario).where(Usuario.login == args.por))
            if por is None:
                raise SystemExit(f"Usuário '{args.por}' não encontrado no PLANNER ACQUA.")
            try:
                plano = planejar(vc_usuarios, list(db.scalars(select(Usuario))), pares, args.manter_cargo)
            except ValueError as erro:
                raise SystemExit(f"Nada foi gravado: {erro}") from None

            print(f"Visão Clínica: {len(vc_usuarios)} usuários. Vínculos:")
            for item in plano:
                print(_texto(item))
            if not args.aplicar:
                print("\nNada foi gravado. Confira e rode de novo com --aplicar.")
                return

            with vc.cursor() as cur:
                for item in plano:
                    if item.planner is not None and item.vc.get("planner_id") != item.planner.id:
                        cur.execute("UPDATE usuarios SET planner_id = %s WHERE id = %s AND planner_id IS NULL",
                                    (item.planner.id, item.vc["id"]))
                        if cur.rowcount != 1:
                            raise SystemExit(f"{item.vc['usuario']} foi vinculado por outra pessoa no meio do "
                                             "caminho. Nada foi gravado; rode de novo.")
            for item in plano:
                if item.planner is None or not item.mudancas:
                    continue
                detalhes = {}
                for campo, valor in item.mudancas.items():
                    if campo == "cargo":
                        detalhes["cargo"] = {"de": cargos.rotulo(item.planner.cargo), "para": cargos.rotulo(valor)}
                        item.planner.cargo = valor
                        continue
                    acesso = next((a for a in item.planner.modulos if a.modulo == campo), None)
                    if acesso is None:
                        item.planner.modulos.append(UsuarioModulo(modulo=campo, perfil=valor))
                    else:
                        acesso.perfil = valor
                if any(c != "cargo" for c in item.mudancas):
                    detalhes["modulos"] = {"de": None, "para": "acessos que já tinha na Visão Clínica"}
                registrar(db, por, Acao.USUARIO_ALTERADO,
                          f"Vinculou {item.planner.nome} ao usuário {item.vc['usuario']} da Visão Clínica",
                          ref=f"Usuário {item.planner.login}", detalhes=detalhes)
            db.commit()  # primeiro o PLANNER ACQUA; se falhar, a Visão Clínica volta atrás (rollback no finally)
            vc.commit()
            print(f"\nGravado: {sum(1 for i in plano if i.planner is not None)} vínculos.")
    finally:
        vc.rollback()
        vc.close()


if __name__ == "__main__":
    main()
