from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    # Unidade atendida por este servidor (cada unidade tem o seu). Aparece no login, no menu e nos PDFs.
    unidade_nome: str = ""
    unidade_descricao: str = ""

    # 0.0.0.0 = aceita acesso de outros computadores da rede; 127.0.0.1 = só esta máquina
    app_host: str = "0.0.0.0"
    app_porta: int = 3112

    database_url: str ="mysql+pymysql://oficios:oficios_senha@127.0.0.1:3307/oficios?charset=utf8mb4"

    jwt_secret: str = "troque-esta-chave"
    jwt_algoritmo: str = "HS256"
    jwt_expira_minutos: int = 480

    storage_dir: Path = BASE_DIR / "storage"
    upload_max_mb: int = 20
    extensoes_permitidas: set[str] = {".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".odt"}

    # Prazos em DIAS CORRIDOS contados a partir da data do ofício
    dias_atencao: int = 30
    dias_critico: int = 45

    # Login: depois de LOGIN_MAX_TENTATIVAS senhas erradas seguidas, bloqueia por LOGIN_BLOQUEIO_MINUTOS
    login_max_tentativas: int = 5
    login_bloqueio_minutos: int = 5

    # Conferência automática dos arquivos (existência e hash), a cada N horas; 0 desliga
    verificacao_horas: int = 24

    # Manutenções Integradas: o prazo do diagnóstico é em horas corridas, da abertura (o de cada empresa).
    # Chamado sem diagnóstico com até N horas restantes aparece como "vencendo"
    manutencao_alerta_horas: float = 4

    # Documentos (ofícios e memorandos gerados no app): cidade e UF da linha de data ("São Luís, 20 de novembro
    # de 2026.") e o endereço que vai no QR code de verificação (vazio: o endereço por onde o app foi aberto)
    documentos_cidade: str = ""
    documentos_uf: str = ""
    documentos_url_publica: str = ""
    documentos_dias_atencao: int = 3  # prazo dos documentos: "em atenção" a partir de N dias antes de vencer
    # Acervo (arquivos da instituição e documentos controlados): tamanho máximo de cada arquivo, a partir de quantos
    # dias antes da próxima revisão o documento aparece como "revisão chegando" e os tipos de arquivo aceitos
    acervo_max_mb: int = 60
    acervo_dias_revisao: int = 60
    acervo_extensoes: set[str] = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ods", ".csv",
                                  ".ppt", ".pptx", ".odp", ".png", ".jpg", ".jpeg"}
    # PDF digitalizado e imagem: o texto é lido por OCR (o do Windows, em português, na própria máquina). False
    # desliga (sem Windows ou sem os pacotes winrt, ele já fica desligado sozinho)
    acervo_ocr: bool = True
    # Cadeia de certificados aceita nos ofícios assinados pelo GOV.BR
    certificados_dir: Path = BASE_DIR / "certificados"

    cors_origins: list[str] = ["http://localhost:5173"]
    # Libera o front aberto por qualquer endereço da rede interna (10.x, 172.16–31.x, 192.168.x)
    cors_origin_regex: str | None = (
        r"^https?://(localhost|127\.0\.0\.1|10(\.\d{1,3}){3}|192\.168(\.\d{1,3}){2}"
        r"|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2})(:\d+)?$"
    )

    # Integração com a Visão Clínica (login único): o PLANNER ACQUA é o dono dos usuários e entrega a quem tem
    # acesso um passe assinado para entrar lá. VISAO_CLINICA_URL é o endereço que o navegador abre
    # (ex.: http://192.168.70.141:3002); VISAO_CLINICA_URL_INTERNA, o que este servidor usa para avisar a Visão
    # Clínica das mudanças de usuário (vazio: o mesmo). INTEGRACAO_SEGREDO é a chave combinada entre os dois
    # servidores (a mesma no server/.env da Visão Clínica), com 32 caracteres ou mais. Vazios: integração desligada.
    visao_clinica_url: str = ""
    visao_clinica_url_interna: str = ""
    integracao_segredo: str = ""
    # De quantos em quantos minutos a lista completa de usuários vai para a Visão Clínica (corrige avisos perdidos);
    # 0 desliga. Se a Visão Clínica não responder, tenta de novo a cada 30 s.
    integracao_reconciliar_minutos: int = 5

    @property
    def chave_jwt_insegura(self) -> bool:
        return self.jwt_secret == "troque-esta-chave" or len(self.jwt_secret) < 32

    @property
    def integracao_visao_clinica(self) -> bool:
        """A integração está ligada: endereço da Visão Clínica e uma chave combinada de pelo menos 32 caracteres."""
        return bool(self.visao_clinica_url.strip()) and len(self.integracao_segredo) >= 32


@lru_cache
def get_settings() -> Settings:
    return Settings()
