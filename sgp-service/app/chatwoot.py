"""Passo 4: repasse para atendente humano no Chatwoot.

A Evolution API já espelha as conversas do WhatsApp no Chatwoot (CHATWOOT_ENABLED).
No repasse, o serviço acha a conversa da pessoa e:
1. escreve uma nota privada com o resumo da triagem (só a equipe vê);
2. coloca a etiqueta `atendimento-humano`;
3. deixa a conversa como "aberta", para aparecer na fila dos atendentes.
"""
import logging

import httpx

from .config import settings

log = logging.getLogger("sgp.chatwoot")

ROTULOS = {
    True: "✅ confere", False: "❌ não confere", None: "— não comparado",
}


def montar_nota(motivo: str, ctx: dict) -> str:
    doc = ctx.get("documento") or {}
    linhas = [
        "🤖 *Repasse do bot (triagem)*",
        f"Motivo: {motivo}",
        f"Nome informado: {ctx.get('nome') or '—'}",
        f"CPF: {ctx.get('cpf') or '—'}",
        f"Processo: {ctx.get('processo') or '—'}",
        f"Etapa em que parou: {ctx.get('etapa')}",
    ]
    if doc:
        linhas += [
            f"Documento: {doc.get('tipo') or '—'}",
            f"• Nome: {ROTULOS[doc.get('nome_confere')]}",
            f"• CPF: {ROTULOS[doc.get('cpf_confere')]}",
            f"• Rosto x foto de perfil: {ROTULOS[doc.get('rosto_perfil_confere')]}",
        ]
    return "\n".join(linhas)


class ClienteChatwoot:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    def _cliente(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=f"{settings.chatwoot_url}/api/v1/accounts/{settings.chatwoot_conta}",
            headers={"api_access_token": settings.chatwoot_token},
            timeout=20, transport=self._transport)

    async def conversa_da_pessoa(self, c: httpx.AsyncClient, numero: str) -> int | None:
        r = await c.get("/contacts/search", params={"q": numero})
        r.raise_for_status()
        contatos = r.json().get("payload") or []
        for contato in contatos:
            fone = (contato.get("phone_number") or "").lstrip("+")
            if fone.endswith(numero[-8:]):
                rc = await c.get(f"/contacts/{contato['id']}/conversations")
                rc.raise_for_status()
                conversas = rc.json().get("payload") or []
                if conversas:
                    return max(conversas, key=lambda x: x.get("last_activity_at") or 0)["id"]
        return None

    async def repassar(self, numero: str, motivo: str, ctx: dict) -> bool:
        if not settings.chatwoot_token:
            log.warning("CHATWOOT_TOKEN não configurado: repasse só registrado no log")
            return False
        async with self._cliente() as c:
            conversa = await self.conversa_da_pessoa(c, numero)
            if conversa is None:
                log.warning("conversa não encontrada no Chatwoot para ...%s", numero[-4:])
                return False
            await c.post(f"/conversations/{conversa}/messages",
                         json={"content": montar_nota(motivo, ctx), "private": True,
                               "message_type": "outgoing"})
            await c.post(f"/conversations/{conversa}/labels",
                         json={"labels": ["atendimento-humano"]})
            await c.post(f"/conversations/{conversa}/toggle_status", json={"status": "open"})
        return True


chatwoot = ClienteChatwoot()
