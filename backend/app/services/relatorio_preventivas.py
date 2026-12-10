"""Relatórios da manutenção preventiva (PDF e Excel): o período (previsto x realizado), o cronograma do ano e a ficha
de uma preventiva (ordem de serviço para levar a campo ou, depois de feita, o comprovante)."""

from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.platypus import Paragraph

from app.config import Settings
from app.models import PlanoPreventiva, Preventiva, StatusPreventiva
from app.services import preventivas as prev
from app.services.armazenamento import caminho_absoluto
from app.services.pdf_manutencao import AMARELO, CINZA, VERDE, VERMELHO, Folha, dia, dia_hora
from app.services.preventivas import ROTULO_ITEM, ResultadoItem, SituacaoPreventiva

S = SituacaoPreventiva
ROTULO = {S.PROGRAMADA: "Programada", S.NA_JANELA: "Para realizar agora", S.ATRASADA: "Atrasada",
          S.REALIZADA: "Realizada no prazo", S.REALIZADA_COM_ATRASO: "Realizada com atraso",
          S.NAO_REALIZADA: "Não realizada"}
COR = {S.NA_JANELA: AMARELO, S.ATRASADA: VERMELHO, S.REALIZADA: VERDE, S.REALIZADA_COM_ATRASO: AMARELO,
       S.NAO_REALIZADA: CINZA}
# Letra ao lado do dia no cronograma: a cor sozinha não serve na impressão em preto e branco
LETRA = {S.ATRASADA: "A", S.REALIZADA: "R", S.REALIZADA_COM_ATRASO: "R*", S.NAO_REALIZADA: "N"}
GRAVIDADE = [S.ATRASADA, S.NA_JANELA, S.NAO_REALIZADA, S.REALIZADA_COM_ATRASO, S.REALIZADA]
LEGENDA = "R = realizada · R* = realizada com atraso · A = atrasada · N = não realizada · só o número = dia programado"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}%".replace(".", ",").replace(",0%", "%")


def _onde(plano: PlanoPreventiva) -> str:
    return " · ".join(x for x in (plano.local, plano.equipamento) if x)


def _situacao(p: Preventiva, hoje: date) -> str:
    texto = ROTULO[prev.situacao(p, hoje)]
    if p.status == StatusPreventiva.REALIZADA:
        texto += "\natestada" if p.atestada_em else "\naguardando ateste"
    return texto


def _itens_nc(p: Preventiva) -> str:
    return "\n".join(f"{ROTULO_ITEM[ResultadoItem(i['resultado'])]}: {i['item']}" + (f" ({i['obs']})" if i.get("obs") else "")
                     for i in prev.nao_conformes(p))


def _observacoes(p: Preventiva) -> str:
    reagendada = f"Reagendada (era {dia(p.data_original)})" if p.data_original else None
    return "\n".join(x for x in (p.motivo, p.observacao, _itens_nc(p), p.ateste_obs, reagendada) if x)


def _totais(preventivas: list[Preventiva], hoje: date) -> tuple[list[dict], dict]:
    empresas = prev.resumo_por_empresa(preventivas, hoje)
    soma = {k: sum(r[k] for r in empresas) for k in ("previstas", "realizadas", "com_atraso", "atrasadas",
                                                    "nao_realizadas", "aguardando_ateste", "atestadas")}
    devidas = soma["realizadas"] + soma["atrasadas"] + soma["nao_realizadas"]
    soma["cumprimento_pct"] = round(100 * soma["realizadas"] / devidas, 1) if devidas else None
    return empresas, soma


# ---------- o período ----------


def pdf_periodo(periodo: list[Preventiva], itens: list[Preventiva], hoje: date, agora: datetime, settings: Settings,
                titulo: str, filtros: list[str]) -> bytes:
    """`periodo`: todas as do período (os indicadores); `itens`: as que passaram também no filtro de situação."""
    empresas, soma = _totais(periodo, hoje)
    f = Folha("Relatório de Manutenção Preventiva", settings, f"Manutenção preventiva · {titulo} · gerado em {dia_hora(agora)}",
              deitada=True)
    f.cabecalho(" · ".join([f"Período: {titulo}", *filtros]))
    f.indicadores([
        ("previstas", str(soma["previstas"]), None),
        ("realizadas", str(soma["realizadas"]), VERDE if soma["realizadas"] else None),
        ("atrasadas", str(soma["atrasadas"]), VERMELHO if soma["atrasadas"] else None),
        ("não realizadas", str(soma["nao_realizadas"]), AMARELO if soma["nao_realizadas"] else None),
        ("aguardando ateste", str(soma["aguardando_ateste"]), AMARELO if soma["aguardando_ateste"] else None),
        ("cumprimento", _pct(soma["cumprimento_pct"]), None),
    ])
    if len(empresas) > 1:
        f.secao("Previsto x realizado por empresa")
        f.tabela(["Empresa", "Previstas", "Realizadas", "Com atraso", "Atrasadas", "Não realizadas", "Atestadas",
                  "Cumprimento"],
                 [[r["empresa"].nome, *(str(r[k]) for k in ("previstas", "realizadas", "com_atraso", "atrasadas",
                                                           "nao_realizadas", "atestadas")), _pct(r["cumprimento_pct"])]
                  for r in empresas], [60, 22, 22, 22, 22, 26, 22, 26], centro=range(1, 8))
    f.secao(f"Preventivas ({len(itens)})")
    if itens:
        f.tabela(
            ["Prevista", "Preventiva", "Empresa", "Situação", "Realizada", "Observações"],
            [[dia(p.data_prevista), "\n".join(x for x in (f"{p.codigo} · {p.plano.titulo}", _onde(p.plano)) if x),
              p.empresa.nome, _situacao(p, hoje),
              "\n".join(x for x in (dia(p.realizada_em), p.executor) if x) if p.realizada_em else " ",
              _observacoes(p) or " "] for p in itens],
            [20, 74, 38, 34, 34, 67],
            cores=[(n, 3, COR[s]) for n, p in enumerate(itens) if (s := prev.situacao(p, hoje)) in COR])
    else:
        f.texto("Nenhuma preventiva neste período com esses filtros.")
    f.texto("Cumprimento = realizadas ÷ (realizadas + atrasadas + não realizadas): só o que já deveria ter sido feito.", f.e_sub)
    f.assinaturas([("", "Fiscalização da unidade"), ("", "Responsável pela empresa")])
    return f.gerar()


def excel_periodo(periodo: list[Preventiva], itens: list[Preventiva], hoje: date, titulo: str, filtros: list[str]) -> bytes:
    empresas, soma = _totais(periodo, hoje)
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    ws["A1"] = "Relatório de Manutenção Preventiva"
    ws["A1"].font = Font(bold=True, size=15)
    _escrever(ws, 2, 1, " · ".join([f"Período: {titulo}", *filtros]))
    colunas = ("previstas", "realizadas", "com_atraso", "atrasadas", "nao_realizadas", "aguardando_ateste", "atestadas")
    linhas = [[r["empresa"].nome, *(r[k] for k in colunas), _fracao(r["cumprimento_pct"])] for r in empresas]
    linhas.append(["Total", *(soma[k] for k in colunas), _fracao(soma["cumprimento_pct"])])
    _tabela(ws, 4, ["Empresa", "Previstas", "Realizadas", "Com atraso", "Atrasadas", "Não realizadas",
                    "Aguardando ateste", "Atestadas", "Cumprimento"], linhas, [34, 12, 12, 12, 12, 15, 18, 12, 14])
    for n in range(len(linhas)):
        ws.cell(5 + n, 9).number_format = "0.0%"
    for cel in ws[4 + len(linhas)]:
        cel.font = Font(bold=True)

    ws = wb.create_sheet("Preventivas")
    _tabela(ws, 1, ["Código", "Data prevista", "Data do cronograma", "Preventiva", "Local", "Equipamento", "Empresa",
                    "Periodicidade", "Situação", "Realizada em", "Quem executou", "Atestada em", "Atestada por",
                    "Não conformidades", "Observações"],
            [[p.codigo, p.data_prevista, p.data_original or p.data_prevista, p.plano.titulo, p.plano.local,
              p.plano.equipamento, p.empresa.nome, prev.periodicidade(p.plano.intervalo, p.plano.unidade),
              ROTULO[prev.situacao(p, hoje)], p.realizada_em, p.executor, p.atestada_em.date() if p.atestada_em else None,
              p.atestada_por.nome if p.atestada_por else None, _itens_nc(p) or None,
              "\n".join(x for x in (p.motivo, p.observacao, p.ateste_obs) if x) or None] for p in itens],
            [11, 13, 13, 36, 22, 24, 26, 16, 22, 13, 24, 13, 24, 40, 50])
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:O{len(itens) + 1}"
    for n, p in enumerate(itens, 2):
        if (s := prev.situacao(p, hoje)) in COR:
            ws.cell(n, 9).fill = _fundo(COR[s])
    return _salvar(wb)


# ---------- o cronograma do ano ----------


def _celula_mes(datas: list, hoje: date) -> tuple[str, tuple | None]:
    """"10 R" ou "5 R, 12 R, 19, 26" e a cor da situação mais grave. Rotina diária: só a contagem."""
    if not datas:
        return "", None
    situacoes = [prev.situacao(p, hoje) if p else None for _, p in datas]
    cor = next((COR[s] for s in GRAVIDADE if s in situacoes), None)
    if len(datas) > 5:
        feitas = sum(s in (S.REALIZADA, S.REALIZADA_COM_ATRASO) for s in situacoes)
        return f"{feitas} de {len(datas)}", cor
    return ", ".join(f"{d.day} {LETRA.get(s, '')}".strip() for (d, _), s in zip(datas, situacoes)), cor


def _total_do_ano(meses: list) -> str:
    todas = [p for m in meses for _, p in m]
    feitas = sum(p is not None and p.status == StatusPreventiva.REALIZADA for p in todas)
    return f"{feitas} de {len(todas)}"


def pdf_cronograma(linhas: list[dict], ano: int, hoje: date, agora: datetime, settings: Settings, filtros: list[str]) -> bytes:
    f = Folha(f"Cronograma de Manutenção Preventiva {ano}", settings,
              f"Cronograma de preventivas {ano} · gerado em {dia_hora(agora)}", deitada=True)
    f.cabecalho(" · ".join([f"Situação em {dia(hoje)}", *filtros]))
    if not linhas:
        f.texto("Nenhum plano de preventiva com datas neste ano.")
        return f.gerar()
    dados, cores = [], []
    for n, linha in enumerate(linhas):
        plano: PlanoPreventiva = linha["plano"]
        celulas = []
        for m, datas in enumerate(linha["meses"]):
            texto, cor = _celula_mes(datas, hoje)
            celulas.append(Paragraph(texto, f.e_centro))
            if cor:
                cores.append((n, 2 + m, cor))
        rotina = "\n".join(x for x in (plano.titulo, _onde(plano), plano.empresa.nome) if x)
        dados.append([rotina, prev.periodicidade(plano.intervalo, plano.unidade), *celulas, _total_do_ano(linha["meses"])])
    f.tabela(["Rotina", "Periodicidade", *MESES, "Feitas"], dados, [60, 25, *[14] * 12, 14], cores=cores,
             centro=range(1, 15))
    f.texto(LEGENDA, f.e_sub)
    f.assinaturas([("", "Elaborado por"), ("", "Aprovado por")])
    return f.gerar()


def excel_cronograma(linhas: list[dict], ano: int, hoje: date) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = f"Cronograma {ano}"
    dados = []
    for linha in linhas:
        plano = linha["plano"]
        dados.append([plano.empresa.nome, plano.titulo, plano.local, plano.equipamento,
                      prev.periodicidade(plano.intervalo, plano.unidade),
                      *(_celula_mes(m, hoje)[0] or None for m in linha["meses"]), _total_do_ano(linha["meses"])])
    _tabela(ws, 1, ["Empresa", "Rotina", "Local", "Equipamento", "Periodicidade", *MESES, "Feitas"], dados,
            [26, 38, 22, 24, 15, *[11] * 12, 10])
    for n, linha in enumerate(linhas, 2):
        for m, datas in enumerate(linha["meses"]):
            if (cor := _celula_mes(datas, hoje)[1]):
                ws.cell(n, 6 + m).fill = _fundo(cor)
    _escrever(ws, len(dados) + 3, 1, LEGENDA)
    ws.freeze_panes = "C2"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"
    return _salvar(wb)


# ---------- ficha de uma preventiva ----------


def pdf_ficha(p: Preventiva, hoje: date, agora: datetime, settings: Settings) -> bytes:
    s = prev.situacao(p, hoje)
    realizada, programada = p.status == StatusPreventiva.REALIZADA, p.status == StatusPreventiva.PROGRAMADA
    f = Folha("Ordem de Serviço Preventiva" if programada else "Registro de Manutenção Preventiva", settings,
              f"{p.codigo} · gerado em {dia_hora(agora)}")
    f.cabecalho(f"{p.codigo} — {p.plano.titulo}", (ROTULO[s], COR.get(s, CINZA)))
    f.grade([
        ("Empresa", p.empresa.nome),
        ("Periodicidade", prev.periodicidade(p.plano.intervalo, p.plano.unidade)),
        ("Data prevista", dia(p.data_prevista) + (f" (no cronograma: {dia(p.data_original)})" if p.data_original else "")),
        ("No prazo até", dia(prev.limite(p))),
        ("Local / setor", p.plano.local),
        ("Equipamento", p.plano.equipamento),
        ("Realizada em", dia(p.realizada_em) if realizada else None),
        ("Quem executou", p.executor if realizada else None),
    ])
    f.bloco("O que deve ser feito", p.plano.descricao)
    if realizada and p.checklist:
        f.secao("Checklist")
        cor = {"C": VERDE, "NC": VERMELHO, "PC": AMARELO, "NA": CINZA}
        f.tabela(["Nº", "Item", "Resultado", "Observação"],
                 [[str(n), i["item"], ROTULO_ITEM[ResultadoItem(i["resultado"])], i.get("obs") or " "]
                  for n, i in enumerate(p.checklist, 1)], [8, 84, 36, 50],
                 cores=[(n, 2, cor[i["resultado"]]) for n, i in enumerate(p.checklist)], centro=[0])
    elif programada and p.plano.itens:
        f.secao("Checklist")
        f.tabela(["Nº", "Item", "C", "NC", "PC", "NA", "Observação"],
                 [[str(n), item, "(   )", "(   )", "(   )", "(   )", " "] for n, item in enumerate(p.plano.itens, 1)],
                 [8, 78, 10, 10, 10, 10, 52], centro=[0, 2, 3, 4, 5])
        f.texto(" · ".join(f"{k.value} = {v}" for k, v in ROTULO_ITEM.items()), f.e_sub)
    f.bloco("O que foi feito" if realizada else "Observações", p.observacao)
    f.bloco("Motivo de não ter sido realizada", p.motivo)
    f.bloco("Mudança de data", p.reagendamento)
    if programada:
        f.secao("Preencher no serviço")
        f.tabela(["Data", "Início", "Término", "Serviço, peças trocadas e pendências"],
                 [[" ", " ", " ", Paragraph("<br/>".join(["&nbsp;"] * 7), f.e_celula)]], [26, 20, 20, 112])
    if p.atestada_em:
        f.bloco("Ateste", f"Atestada por {p.atestada_por.nome if p.atestada_por else '—'} em {dia_hora(p.atestada_em)}."
                + (f"\n{p.ateste_obs}" if p.ateste_obs else ""))
    if p.arquivo_caminho:
        foto = (p.arquivo_mime or "").startswith("image/") and f.fotos(
            [(caminho_absoluto(p.arquivo_caminho, settings), p.arquivo_nome or "")])
        if not foto:
            f.texto(f"Evidência guardada no sistema: {p.arquivo_nome}", f.e_sub)
    f.assinaturas([(p.executor or "" if realizada else "", f"Técnico · {p.empresa.nome}"),
                   (p.atestada_por.nome if p.atestada_por else "", "Fiscalização da unidade")])
    return f.gerar()


# ---------- Excel ----------

_LINHA = Border(bottom=Side(style="thin", color="D5E4E5"))


def _fundo(cor: tuple) -> PatternFill:
    return PatternFill("solid", fgColor=cor[1].hexval()[2:].upper())


def _fracao(pct: float | None) -> float | None:
    return pct / 100 if pct is not None else None


def _escrever(ws, linha: int, coluna: int, valor):
    cel = ws.cell(linha, coluna, valor)
    if isinstance(valor, str):
        cel.data_type = "s"  # texto digitado que começa com "=" não vira fórmula
    elif isinstance(valor, date):
        cel.number_format = "dd/mm/yyyy"
    return cel


def _tabela(ws, linha: int, cabecalho: list[str], dados: list[list], larguras: list[int]) -> None:
    for c, titulo in enumerate(cabecalho, 1):
        cel = ws.cell(linha, c, titulo)
        cel.font, cel.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F7C72")
        cel.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = larguras[c - 1]
    for n, valores in enumerate(dados, linha + 1):
        for c, v in enumerate(valores, 1):
            cel = _escrever(ws, n, c, v)
            cel.border, cel.alignment = _LINHA, Alignment(vertical="top", wrap_text=True)


def _salvar(wb: Workbook) -> bytes:
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()
