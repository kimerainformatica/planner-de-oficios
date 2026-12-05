"""Importa uma pasta inteira (com as subpastas) para o acervo do módulo Documentos.

Uso (dentro de backend/):
    python -m scripts.importar_acervo "C:\\caminho\\da\\pasta" --pasta-raiz Qualidade --login joao.dantas
    python -m scripts.importar_acervo "C:\\caminho\\da\\pasta" --pasta-raiz Qualidade --login joao.dantas --aplicar

- Sem `--aplicar` só mostra o que faria (nada é gravado). A pasta de origem só é lida.
- As pastas e subpastas são recriadas no app dentro de `--pasta-raiz` (ou no primeiro nível, sem ela).
- Tipo = a pasta do 1º nível sem a numeração ("10-POP" -> "POP"); setor = a do 2º nível; título e código vêm do nome
  do arquivo; versão, emissão e próxima revisão, do cabeçalho. Tudo entra "a conferir" (filtro no Acervo).
- Travas do Word (~$…) e Thumbs.db ficam de fora. O mesmo arquivo em pastas diferentes ocupa o disco uma vez só.
- Repetir a importação não duplica: pula o arquivo que já está na mesma pasta (e continua de onde parou).
- `--login`: um administrador do módulo Documentos (fica como quem enviou e no registro de atividades).
"""

import argparse
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Usuario
from app.services import acervo
from app.services.auditoria import Acao, registrar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pasta", help="A pasta a importar (com as subpastas)")
    parser.add_argument("--login", required=True, help="Administrador do módulo Documentos")
    parser.add_argument("--pasta-raiz", help='Pasta do app onde tudo entra (ex.: "Qualidade")')
    parser.add_argument("--aplicar", action="store_true", help="Importa de verdade (sem isto, só simula)")
    args = parser.parse_args()

    raiz = Path(args.pasta)
    if not raiz.is_dir():
        raise SystemExit(f"Pasta não encontrada: {raiz}")
    settings = get_settings()
    with SessionLocal() as db:
        usuario = db.scalar(select(Usuario).where(Usuario.login == args.login))
        if usuario is None or not usuario.ativo or not acervo.eh_admin(usuario):
            raise SystemExit(f"'{args.login}' precisa ser um administrador ativo do módulo Documentos.")
        print(("Importando" if args.aplicar else "Simulando (nada será gravado)") + f": {raiz.name}")
        rel = acervo.importar_pasta(db, raiz, settings, usuario, pasta_raiz=args.pasta_raiz, aplicar=args.aplicar,
                                    agora=datetime.now().replace(microsecond=0))
        if args.aplicar and rel.importados:
            registrar(db, usuario, Acao.ACERVO_IMPORTADO,
                      f"Importou {rel.importados} arquivo(s) da pasta {raiz.name} para o acervo", ref="Acervo")
            db.commit()

    verbo = "importados" if args.aplicar else "a importar"
    print(f"\nPastas {'criadas' if args.aplicar else 'a criar'}: {rel.pastas_criadas}")
    print(f"Arquivos {verbo}: {rel.importados} ({rel.copias} cópia(s) de arquivos iguais em outras pastas)")
    print(f"  com código: {rel.com_codigo} | com texto para a busca: {rel.com_texto} | "
          f"com data de revisão: {rel.com_revisao}")
    print(f"  espaço novo em disco: {rel.bytes_novos / 2**20:.1f} MB")
    print(f"Já estavam no acervo (mesma pasta): {rel.ja_no_acervo}")
    if rel.ignorados:
        print(f"Ignorados ({len(rel.ignorados)}):", *rel.ignorados, sep="\n  ")
    if rel.erros:
        print(f"Com erro ({len(rel.erros)}):", *rel.erros, sep="\n  ")
    if not args.aplicar:
        print("\nPara importar de verdade, rode de novo com --aplicar.")


if __name__ == "__main__":
    main()
