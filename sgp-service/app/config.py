"""Configurações lidas de variáveis de ambiente (arquivo .env na raiz)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Evolution API (gateway do WhatsApp)
    evolution_url: str = "http://evolution-api:8080"
    evolution_api_key: str = ""
    evolution_instance: str = "sgp"

    # Chatwoot (repasse para atendente humano) — usado no passo 4
    chatwoot_url: str = "http://chatwoot-web:3000"
    chatwoot_token: str = ""
    chatwoot_conta: str = "1"

    # Depois de repassar, o bot fica quieto por este tempo (o atendente assume).
    horas_silencio_apos_repasse: int = 12

    # Leitura do documento (Groq, plano gratuito)
    groq_api_key: str = ""
    # Modelo com visão do Groq (o Llama 4 Scout foi desativado em 17/07/2026)
    groq_modelo_visao: str = "qwen/qwen3.8-27b"

    # Segredo do webhook: a Evolution manda no header x-webhook-token (ou ?token=, que aparece nos logs).
    # Vazio = aceita sem token (só para testes locais).
    webhook_token: str = ""

    # Atendimento: "agente" (IA conversa e usa ferramentas) ou "roteiro" (perguntas fixas)
    modo_atendimento: str = "agente"
    groq_modelo_chat: str = "qwen/qwen3.8-27b"
    # Plano gratuito: ~1000 tokens de saída/min. Sem limite, o Groq recusa com 429.
    groq_max_tokens: int = 400
    # Trava contra loop: máximo de mensagens do bot para o mesmo número em 10 min.
    max_respostas_10min: int = 12
    historico_max: int = 30   # mensagens da conversa enviadas à IA a cada vez

    # Comparação de rosto (OpenCV). 0.363 é o limite sugerido pelo modelo SFace.
    modelo_yunet: str = "/srv/modelos/face_detection_yunet_2023mar.onnx"
    modelo_sface: str = "/srv/modelos/face_recognition_sface_2021dec.onnx"
    limite_rosto: float = 0.363

    # API REST do SEI (a mesma do robo-verbas-sei). Use um usuário próprio para o bot.
    sei_url: str = "https://api.sei.pi.gov.br"
    sei_usuario: str = ""
    sei_senha: str = ""
    sei_orgao: str = "SEAD-PI"
    sei_id_unidade: str = ""

    # Planilha auxiliar no Google Sheets (somente leitura, via conta de serviço)
    sheets_id: str = ""
    sheets_aba: str = ""
    google_credenciais: str = "/srv/credenciais/credentials.json"
    sheets_cache_segundos: int = 300

    # Ficha por número de WhatsApp (histórico de atendimentos), em SQLite.
    arquivo_fichas: str = "/srv/dados/fichas.db"
    # Documento aprovado vale por N dias para o mesmo número (aí basta confirmar o CPF).
    # 0 = pede o documento em todo atendimento (decisão do Thiago em 02/12/2026).
    dias_validade_documento: int = 0
    # Fichas sem contato há N dias são apagadas (LGPD: guardar só o necessário).
    dias_guardar_ficha: int = 180

    # Limite de tentativas antes de repassar para um atendente
    max_tentativas: int = 3


settings = Settings()
