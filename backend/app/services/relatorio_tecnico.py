"""PDFs dos chamados das Manutenções Integradas:

- **Relatório técnico** (RT-…): o que o técnico preencheu no modelo do sistema.
- **Relatório de atendimento** (o chamado inteiro): problema, prazos, diagnóstico, peças, conclusão, fotos e linha do
  tempo, com os laudos externos em PDF no fim. Existe para qualquer chamado, mesmo sem relatório técnico.
"""

from datetime import datetime
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from app.config import Settings
from app.models import (
    Chamado,
    ChamadoInteracao,
    RelatorioTecnico,
    ResultadoChamado,
    SituacaoEquipamento,
    StatusChamado,
    TipoInteracao,
)
from app.services import manutencao as regras
from app.services.armazenamento import caminho_absoluto
from app.services.manutencao import SituacaoPrazo
from app.services.pdf_manutencao import AMARELO, CINZA, VERDE, VERMELHO, Folha, dia, dia_hora

ROTULO_SITUACAO = {
    SituacaoEquipamento.OPERANDO: "Operando normalmente",
    SituacaoEquipamento.OPERANDO_COM_RESTRICAO: "Operando com restrição",
    SituacaoEquipamento.PARADO: "Parado / fora de operação",
    SituacaoEquipamento.AGUARDANDO_PECA: "Aguardando peça",
    SituacaoEquipamento.NAO_SE_APLICA: "Não se aplica",
}
ROTULO_EVENTO = {
    TipoInteracao.ABERTURA: "Chamado aberto",
    TipoInteracao.COMENTARIO: "Comentário",
    TipoInteracao.DIAGNOSTICO: "Resposta técnica",
    TipoInteracao.RELATORIO: "Relatório técnico",
    TipoInteracao.ASSUMIDO: "Chamado assumido",
    TipoInteracao.CONCLUSAO: "Chamado concluído",
    TipoInteracao.REABERTURA: "Chamado reaberto",
    TipoInteracao.CANCELAMENTO: "Chamado cancelado",
    TipoInteracao.OFICIO: "Peças / equipamentos",
    TipoInteracao.CORRECAO: "Correção",
}
COR_RESULTADO = {ResultadoChamado.RESOLVIDO: VERDE, ResultadoChamado.PROVISORIO: AMARELO,
                 ResultadoChamado.NAO_RESOLVIDO: VERMELHO}
MAX_FOTOS = 12
MAX_PAGINAS_ANEXOS = 80


def _situacao(s: SituacaoEquipamento | None) -> str | None:
    """"Não se aplica" não diz nada no papel: fica de fora."""
    return ROTULO_SITUACAO[s] if s and s != SituacaoEquipamento.NAO_SE_APLICA else None


def _atendimento(rel: RelatorioTecnico) -> str:
    """"09/12/2026 10:00 às 11:30 (1 h 30 min)"."""
    if rel.termino_em is None:
        return dia_hora(rel.atendido_em)
    mesmo_dia = rel.termino_em.date() == rel.atendido_em.date()
    fim = rel.termino_em.strftime("%H:%M") if mesmo_dia else dia_hora(rel.termino_em)
    return f"{dia_hora(rel.atendido_em)} às {fim} ({regras.texto_horas(regras.horas_entre(rel.atendido_em, rel.termino_em))})"


def _blocos_do_relatorio(rel: RelatorioTecnico) -> list[tuple[str, str | None]]:
    return [("Diagnóstico", rel.diagnostico), ("Causa provável", rel.causa),
            ("Serviço executado", rel.servico_executado), ("Peças e materiais", rel.pecas),
            ("Recomendações", rel.recomendacoes)]


def _eh_foto(i: ChamadoInteracao) -> bool:
    # A correção guarda o arquivo antigo, já substituído: não entra
    return bool(i.arquivo_caminho) and (i.arquivo_mime or "").startswith("image/") and i.tipo != TipoInteracao.CORRECAO


def _fotos(interacoes: list[ChamadoInteracao], settings: Settings) -> list[tuple[Path, str]]:
    return [(caminho_absoluto(i.arquivo_caminho, settings),
             f"{i.arquivo_nome} · {i.autor.nome if i.autor else 'Sistema'} · {dia_hora(i.criado_em)}")
            for i in interacoes if _eh_foto(i)][:MAX_FOTOS]


# ---------- relatório técnico (RT) ----------


def gerar_pdf(rel: RelatorioTecnico, chamado: Chamado, settings: Settings) -> bytes:
    tecnico = rel.tecnico.nome if rel.tecnico else "Técnico"
    f = Folha(f"Relatório Técnico {rel.codigo}", settings, f"{rel.codigo} · Chamado {chamado.codigo}", autor=tecnico)
    situacao = _situacao(rel.situacao_equipamento)
    f.cabecalho(f"Chamado {chamado.codigo} · emitido em {dia_hora(rel.criado_em)}",
                (situacao, VERDE if rel.situacao_equipamento == SituacaoEquipamento.OPERANDO else AMARELO)
                if situacao else None)
    f.secao("Chamado")
    f.grade([
        ("Chamado", f"{chamado.codigo} — {chamado.titulo}"),
        ("Empresa / modalidade", rel.empresa.nome),
        ("Solicitante", chamado.solicitante.nome),
        ("Local / setor", chamado.local),
        ("Problema ocorrido em", dia_hora(chamado.ocorrido_em)),
        ("Aberto em", dia_hora(chamado.aberto_em)),
    ])
    f.bloco("Problema relatado", chamado.descricao)
    f.secao("Atendimento")
    f.grade([
        ("Técnico responsável", tecnico),
        ("Atendimento", _atendimento(rel)),
        ("Equipamento", rel.equipamento or chamado.equipamento),
        ("Patrimônio / nº de série", rel.identificacao),
        ("Situação do equipamento", situacao),
    ])
    for titulo, texto in _blocos_do_relatorio(rel):
        f.bloco(titulo, texto)
    f.fotos(_fotos([i for i in chamado.interacoes if i.relatorio_id == rel.id], settings))
    f.assinaturas([(tecnico, f"Técnico · {rel.empresa.nome}"), ("", "Responsável pelo setor (nome e assinatura)")])
    return f.gerar()


# ---------- relatório de atendimento (o chamado inteiro) ----------


def gerar_pdf_atendimento(chamado: Chamado, agora: datetime, settings: Settings, com_anexos: bool = True) -> bytes:
    concluido = chamado.status == StatusChamado.CONCLUIDO
    cancelado = chamado.status == StatusChamado.CANCELADO
    f = Folha("Relatório de Atendimento", settings, f"Chamado {chamado.codigo} · gerado em {dia_hora(agora)}")
    if chamado.resultado:
        selo = (regras.ROTULO_RESULTADO[chamado.resultado], COR_RESULTADO[chamado.resultado])
    else:
        selo = ("Concluído", VERDE) if concluido else ("Cancelado", CINZA) if cancelado else ("Parcial: em andamento", AMARELO)
    f.cabecalho(f"Chamado {chamado.codigo} — {chamado.titulo}", selo)

    # Os tempos que a fiscalização olha primeiro
    prazo = regras.situacao_prazo(chamado, agora, settings)
    cor_prazo = {SituacaoPrazo.CUMPRIDO: VERDE, SituacaoPrazo.CUMPRIDO_COM_ATRASO: AMARELO,
                 SituacaoPrazo.ATRASADO: VERMELHO}.get(prazo.situacao)
    texto_prazo = {SituacaoPrazo.CUMPRIDO: "no prazo", SituacaoPrazo.CUMPRIDO_COM_ATRASO: "com atraso",
                   SituacaoPrazo.ATRASADO: "prazo vencido"}.get(prazo.situacao, "")
    f.indicadores([
        (f"até o diagnóstico (prazo de {regras.texto_horas(chamado.prazo_horas)}){f' · {texto_prazo}' if texto_prazo else ''}",
         regras.texto_horas(prazo.horas_ate_diagnostico) if prazo.horas_ate_diagnostico is not None else "—", cor_prazo),
        ("do diagnóstico à conclusão",
         regras.texto_horas(chamado.solucao_horas_corridas) if chamado.solucao_horas_corridas is not None else "—", None),
        ("da abertura à conclusão",
         regras.texto_horas(regras.horas_entre(chamado.aberto_em, chamado.concluido_em)) if chamado.concluido_em else "—",
         None),
    ])

    f.secao("Identificação")
    f.grade([
        ("Empresa / modalidade", chamado.empresa.nome),
        ("Técnico responsável", chamado.tecnico.nome if chamado.tecnico else None),
        ("Solicitante", chamado.solicitante.nome),
        ("Local / setor", chamado.local),
        ("Equipamento", chamado.equipamento),
        ("Problema ocorrido em", dia_hora(chamado.ocorrido_em)),
        ("Aberto em", dia_hora(chamado.aberto_em)),
        ("Prazo do diagnóstico", dia_hora(chamado.prazo_em)),
        ("Diagnóstico em", dia_hora(chamado.diagnosticado_em) if chamado.diagnosticado_em else None),
        ("Concluído em", dia_hora(chamado.concluido_em) if chamado.concluido_em else None),
        ("Cancelado em", dia_hora(chamado.cancelado_em) if chamado.cancelado_em else None),
    ])
    f.bloco("Problema relatado", chamado.descricao)

    anexos = _anexos_pdf(chamado, settings) if com_anexos else []
    numero_do_anexo = {i.id: n for n, (i, _) in enumerate(anexos, 1)}
    _diagnostico(f, chamado, numero_do_anexo)
    _pecas(f, chamado)
    _conclusao(f, chamado)
    if cancelado:
        f.bloco("Motivo do cancelamento", _ultimo_texto(chamado, TipoInteracao.CANCELAMENTO))
    f.fotos(_fotos(chamado.interacoes, settings))
    _linha_do_tempo(f, chamado)
    if concluido:
        tecnico = chamado.tecnico or chamado.concluido_por
        f.assinaturas([(tecnico.nome if tecnico else "", f"Técnico · {chamado.empresa.nome}"),
                       (chamado.solicitante.nome, "Solicitante")])
    relatorio = f.gerar()
    if not anexos:
        return relatorio
    # Laudo com página defeituosa: o relatório sai de novo, sem prometer anexos
    return _juntar(relatorio, [leitor for _, leitor in anexos]) or gerar_pdf_atendimento(
        chamado, agora, settings, com_anexos=False)


def _diagnostico(f: Folha, chamado: Chamado, numero_do_anexo: dict[int, int]) -> None:
    registros = [i for i in chamado.interacoes if i.tipo in (TipoInteracao.DIAGNOSTICO, TipoInteracao.RELATORIO)]
    if not registros:
        return
    principal = regras.interacao_do_diagnostico(chamado)
    f.secao("Diagnóstico e serviço")
    for i in registros:
        papel = "Diagnóstico" if i is principal else "Complemento"
        origem = f"relatório técnico {i.relatorio.codigo}" if i.relatorio else "resposta técnica"
        f.item(f"{papel} · {origem} · {dia_hora(i.ocorrido_em or i.criado_em)} · {i.autor.nome if i.autor else 'Sistema'}")
        if i.relatorio:
            r = i.relatorio
            f.grade([("Atendimento", _atendimento(r)), ("Equipamento", r.equipamento),
                     ("Patrimônio / nº de série", r.identificacao),
                     ("Situação do equipamento", _situacao(r.situacao_equipamento))])
            for titulo, texto in _blocos_do_relatorio(r):
                f.campo(titulo, texto)
        elif i.texto:
            f.texto(i.texto)
        if i.arquivo_nome and not _eh_foto(i):
            n = numero_do_anexo.get(i.id)
            f.texto(f"Relatório externo: {i.arquivo_nome}" + (f" (anexo {n}, no fim deste documento)" if n
                                                              else " (guardado no chamado, no sistema)"), f.e_sub)


def _pecas(f: Folha, chamado: Chamado) -> None:
    if not chamado.oficios:
        return
    f.secao("Peças e equipamentos")
    f.tabela(["Ofício", "Tipo", "Data", "Situação", "Entrega"],
             [[regras.numero_oficio(o), o.tipo_info.nome if o.tipo_info else "—", dia(o.data_oficio),
               regras.ROTULO_OFICIO[o.status].capitalize(), dia(o.data_recebimento)]
              for o in sorted(chamado.oficios, key=lambda o: o.id)], [22, 62, 22, 42, 22])


def _conclusao(f: Folha, chamado: Chamado) -> None:
    if chamado.status != StatusChamado.CONCLUIDO:
        return
    f.secao("Conclusão")
    f.grade([
        ("Resultado", regras.ROTULO_RESULTADO[chamado.resultado] if chamado.resultado else None),
        ("Situação final do equipamento", _situacao(chamado.situacao_final)),
        ("Concluído em", dia_hora(chamado.concluido_em)),
        ("Concluído por", chamado.concluido_por.nome if chamado.concluido_por else None),
    ])
    # Concluídos antes da 2.11 só têm o texto da linha do tempo
    f.campo("O que foi feito", chamado.solucao or _ultimo_texto(chamado, TipoInteracao.CONCLUSAO))
    f.campo("Pendências e recomendações", chamado.pendencias)


def _ultimo_texto(chamado: Chamado, tipo: TipoInteracao) -> str | None:
    return next((i.texto for i in reversed(chamado.interacoes) if i.tipo == tipo), None)


def _linha_do_tempo(f: Folha, chamado: Chamado) -> None:
    f.secao("Linha do tempo")

    def resumo(i: ChamadoInteracao) -> str:
        if i.tipo in (TipoInteracao.DIAGNOSTICO, TipoInteracao.CONCLUSAO, TipoInteracao.CANCELAMENTO):
            return i.arquivo_nome or ""  # o texto já está na seção própria
        texto = " ".join((i.texto or "").split())
        texto = f"{texto[:277]}…" if len(texto) > 280 else texto
        return " · ".join(x for x in (texto, i.arquivo_nome) if x)

    f.tabela(["Data", "Evento", "Quem", "Detalhe"],
             [[dia_hora(i.criado_em), ROTULO_EVENTO[i.tipo], i.autor.nome if i.autor else "Sistema", resumo(i) or " "]
              for i in chamado.interacoes], [27, 32, 38, 81])


# ---------- laudos externos no fim do documento ----------


def _anexos_pdf(chamado: Chamado, settings: Settings) -> list[tuple[ChamadoInteracao, PdfReader]]:
    """Os relatórios externos em PDF que dá para juntar. Os outros continuam no chamado, para baixar."""
    anexos, paginas = [], 0
    for i in chamado.interacoes:
        if i.tipo not in (TipoInteracao.DIAGNOSTICO, TipoInteracao.RELATORIO) or not i.arquivo_caminho \
                or not i.arquivo_caminho.lower().endswith(".pdf"):
            continue
        try:
            leitor = PdfReader(caminho_absoluto(i.arquivo_caminho, settings))
            total = 0 if leitor.is_encrypted else len(leitor.pages)
        except Exception:  # noqa: BLE001 — arquivo de terceiro, sumido ou defeituoso: o relatório sai sem ele
            continue
        if total and paginas + total <= MAX_PAGINAS_ANEXOS:
            anexos.append((i, leitor))
            paginas += total
    return anexos


def _juntar(relatorio: bytes, anexos: list[PdfReader]) -> bytes | None:
    try:
        saida = PdfWriter(clone_from=BytesIO(relatorio))
        for leitor in anexos:
            for pagina in leitor.pages:
                saida.add_page(pagina)
        final = BytesIO()
        saida.write(final)
        return final.getvalue()
    except Exception:  # noqa: BLE001 — arquivo de terceiro defeituoso
        return None
