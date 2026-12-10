"""Modelos de plano de preventiva: pontos de partida para o administrador, editáveis no formulário. São sugestões de
rotina; a periodicidade e o escopo que valem são os do contrato e do manual de cada equipamento."""

from app.models import UnidadePeriodo
from app.schemas_preventivas import ModeloPlano


def _modelo(codigo: str, area: str, titulo: str, equipamento: str | None, meses: int, tolerancia: int, descricao: str,
            *itens: str) -> ModeloPlano:
    return ModeloPlano(codigo=codigo, area=area, titulo=titulo, equipamento=equipamento, intervalo=meses,
                       unidade=UnidadePeriodo.MESES, tolerancia_dias=tolerancia, descricao=descricao, itens=list(itens))


CLIMA, PREDIAL, CLINICA = "Climatização", "Predial", "Equipamentos odontológicos e clínicos"

MODELOS = [
    _modelo("AR_FILTROS", CLIMA, "Limpeza dos filtros do ar-condicionado", "Ar-condicionado", 1, 5,
            "Limpeza dos filtros e conferência geral dos aparelhos.",
            "Filtros lavados ou trocados", "Bandeja de condensado limpa e sem água parada", "Dreno desobstruído",
            "Gabinete e grelhas limpos", "Sem ruído ou vibração fora do normal", "Temperatura de saída adequada"),
    _modelo("AR_REVISAO", CLIMA, "Revisão completa do ar-condicionado", "Ar-condicionado", 3, 10,
            "Higienização da evaporadora e da condensadora, parte elétrica e gás.",
            "Serpentina da evaporadora higienizada", "Condensadora limpa e desobstruída", "Pressão do gás conferida",
            "Corrente do compressor medida", "Bornes e conexões elétricas reapertados", "Isolamento da tubulação íntegro",
            "Dreno testado", "Suportes e fixação firmes"),
    _modelo("QUADROS", PREDIAL, "Inspeção dos quadros elétricos", "Quadros elétricos", 6, 10,
            "Inspeção e reaperto dos quadros de distribuição.",
            "Circuitos identificados", "Sem sinais de aquecimento ou fiação exposta", "Bornes e barramentos reapertados",
            "Disjuntores testados", "Dispositivo DR testado", "Quadro fechado, limpo e sem obstrução"),
    _modelo("EMERGENCIA", PREDIAL, "Iluminação de emergência", "Luminárias de emergência", 1, 5,
            "Teste das luminárias e da sinalização de saída.",
            "Todas as luminárias acendem sem energia", "Baterias carregadas", "Sinalização de saída visível",
            "Rotas de fuga desobstruídas"),
    _modelo("EXTINTORES", PREDIAL, "Inspeção dos extintores", "Extintores", 1, 5,
            "Inspeção visual e conferência da validade.",
            "Acesso desobstruído e sinalizado", "Lacre e pino íntegros", "Manômetro na faixa verde",
            "Carga dentro da validade", "Sem danos no cilindro ou na mangueira"),
    _modelo("RESERVATORIO", PREDIAL, "Limpeza da caixa-d'água", "Reservatórios de água", 6, 15,
            "Limpeza e desinfecção dos reservatórios.",
            "Reservatório esvaziado e lavado", "Desinfecção feita", "Tampa vedada", "Boia e registros funcionando",
            "Sem trincas ou vazamentos", "Certificado do serviço entregue"),
    _modelo("HIDRAULICA", PREDIAL, "Revisão hidráulica", "Torneiras, válvulas, ralos e bombas", 3, 10,
            "Verificação de vazamentos, ralos e bombas.",
            "Torneiras e registros sem vazamento", "Descargas reguladas", "Ralos e caixas de gordura limpos",
            "Bombas funcionando sem ruído", "Sem infiltração aparente"),
    _modelo("COMPRESSOR", CLINICA, "Preventiva dos compressores", "Compressor de ar", 1, 5,
            "Drenagem, filtros, óleo e pressão.",
            "Reservatório drenado", "Filtros de ar limpos ou trocados", "Nível de óleo conferido (se houver)",
            "Pressostato liga e desliga na faixa certa", "Válvula de segurança testada", "Sem vazamentos de ar",
            "Sala ventilada e limpa"),
    _modelo("AUTOCLAVE", CLINICA, "Preventiva das autoclaves", "Autoclave", 3, 10,
            "Vedação, válvulas, câmara e ciclo.",
            "Guarnição da porta íntegra", "Câmara e filtros limpos", "Válvula de segurança testada",
            "Manômetro e temperatura conferidos", "Ciclo completo sem falha", "Cabo e tomada em bom estado"),
    _modelo("CADEIRA", CLINICA, "Preventiva das cadeiras odontológicas", "Cadeira odontológica", 3, 10,
            "Cadeira, equipo, sugador e refletor.",
            "Movimentos da cadeira e encosto", "Mangueiras sem vazamento", "Pressão das pontas conferida",
            "Seringa tríplice funcionando", "Sugador com sucção adequada e filtro limpo", "Refletor funcionando",
            "Estofado íntegro", "Pedal funcionando"),
    _modelo("RAIOX", CLINICA, "Preventiva do raio-X odontológico", "Raio-X odontológico", 6, 15,
            "Parte mecânica e elétrica. O controle de qualidade é feito por empresa habilitada.",
            "Braço articulado firme na posição", "Disparador e cabo íntegros", "Sinalização luminosa e sonora",
            "Cabeçote sem vazamento de óleo", "Avental e protetor de tireoide íntegros"),
]
