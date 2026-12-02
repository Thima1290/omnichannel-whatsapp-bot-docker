"""Cliente mínimo da Evolution API."""
import base64

import httpx

from .config import settings


def _headers() -> dict:
    return {"apikey": settings.evolution_api_key}


def _url(caminho: str) -> str:
    return f"{settings.evolution_url}/{caminho}/{settings.evolution_instance}"


async def enviar_texto(numero: str, texto: str) -> None:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(_url("message/sendText"), headers=_headers(),
                         json={"number": numero, "text": texto})
        r.raise_for_status()


async def baixar_midia(id_mensagem: str) -> tuple[bytes, str]:
    """Baixa a mídia (foto ou PDF) de uma mensagem recebida."""
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(_url("chat/getBase64FromMediaMessage"), headers=_headers(),
                         json={"message": {"key": {"id": id_mensagem}}, "convertToMp4": False})
        r.raise_for_status()
        dados = r.json()
    return base64.b64decode(dados["base64"]), dados.get("mimetype", "")


async def foto_perfil(numero: str) -> bytes | None:
    """Foto de perfil do WhatsApp (pode não existir ou estar privada)."""
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(_url("chat/fetchProfilePictureUrl"), headers=_headers(),
                         json={"number": numero})
        url = r.json().get("profilePictureUrl") if r.is_success else None
        if not url:
            return None
        img = await c.get(url)
        return img.content if img.is_success else None
