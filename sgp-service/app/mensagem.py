"""Converte o webhook `messages.upsert` da Evolution API em uma mensagem simples."""
from dataclasses import dataclass


@dataclass
class Mensagem:
    numero: str            # ex.: 5586999999999
    id: str                # id da mensagem no WhatsApp (usado para baixar mídia)
    nome_perfil: str
    texto: str = ""
    tipo_midia: str | None = None   # "imagem" | "pdf" | "outro"
    mimetype: str | None = None
    raw: dict | None = None


def extrair(payload: dict) -> Mensagem | None:
    """Retorna None para eventos que o bot deve ignorar (grupos, mensagens próprias etc.)."""
    if payload.get("event") not in ("messages.upsert", "MESSAGES_UPSERT"):
        return None
    data = payload.get("data") or {}
    key = data.get("key") or {}
    jid = key.get("remoteJid", "")
    if key.get("fromMe") or not jid.endswith("@s.whatsapp.net"):
        return None

    msg = data.get("message") or {}
    m = Mensagem(
        numero=jid.split("@")[0],
        id=key.get("id", ""),
        nome_perfil=data.get("pushName", ""),
        raw=data,
    )
    if "conversation" in msg:
        m.texto = msg["conversation"]
    elif "extendedTextMessage" in msg:
        m.texto = msg["extendedTextMessage"].get("text", "")
    elif "imageMessage" in msg:
        m.tipo_midia = "imagem"
        m.mimetype = msg["imageMessage"].get("mimetype")
        m.texto = msg["imageMessage"].get("caption", "")
    elif "documentMessage" in msg or "documentWithCaptionMessage" in msg:
        doc = msg.get("documentMessage") or msg["documentWithCaptionMessage"]["message"]["documentMessage"]
        m.mimetype = doc.get("mimetype")
        m.tipo_midia = "pdf" if m.mimetype == "application/pdf" else (
            "imagem" if (m.mimetype or "").startswith("image/") else "outro")
        m.texto = doc.get("caption", "")
    else:
        m.tipo_midia = "outro"
    m.texto = (m.texto or "").strip()
    return m
