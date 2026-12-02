import asyncio
import json
import time

import httpx

from app import chatwoot as cw
from app.config import settings
from tests.test_fluxo import CPF_OK, DOC, Falso, NUM, rodar, txt
from app.conversa import Etapa


def test_nota_resume_triagem():
    nota = cw.montar_nota("documento reprovado", {
        "nome": "Maria Ficticia", "cpf": "***.982.***-25", "processo": "00000.000001/2026-00",
        "etapa": "documento",
        "documento": {"tipo": "CNH", "nome_confere": True, "cpf_confere": False,
                      "rosto_perfil_confere": None}})
    assert "Motivo: documento reprovado" in nota
    assert "CPF: ❌ não confere" in nota and "não comparado" in nota


def test_repasse_no_chatwoot(monkeypatch):
    monkeypatch.setattr(settings, "chatwoot_token", "tk")
    chamadas = []

    def handler(req: httpx.Request):
        chamadas.append((req.method, req.url.path, req.content and json.loads(req.content)))
        assert req.headers["api_access_token"] == "tk"
        if req.url.path.endswith("/contacts/search"):
            return httpx.Response(200, json={"payload": [{"id": 7, "phone_number": "+" + NUM}]})
        if req.url.path.endswith("/contacts/7/conversations"):
            return httpx.Response(200, json={"payload": [
                {"id": 1, "last_activity_at": 10}, {"id": 2, "last_activity_at": 20}]})
        return httpx.Response(200, json={})

    cliente = cw.ClienteChatwoot(transport=httpx.MockTransport(handler))
    assert asyncio.run(cliente.repassar(NUM, "pedido da pessoa", {"etapa": "nome"}))
    caminhos = [c[1] for c in chamadas]
    assert caminhos[-3:] == ["/api/v1/accounts/1/conversations/2/messages",
                             "/api/v1/accounts/1/conversations/2/labels",
                             "/api/v1/accounts/1/conversations/2/toggle_status"]
    assert chamadas[-3][2]["private"] is True


def test_sem_token_nao_quebra(monkeypatch):
    monkeypatch.setattr(settings, "chatwoot_token", "")
    assert asyncio.run(cw.ClienteChatwoot().repassar(NUM, "x", {})) is False


def test_bot_volta_depois_do_prazo(monkeypatch):
    f = Falso()
    s, env = rodar(f, [txt("oi"), txt("atendente")])
    assert s.etapa == Etapa.ATENDENTE
    # simula que o repasse foi há 13 horas
    s.repassado_em = time.time() - 13 * 3600
    from app.conversa import Atendimento
    enviadas = []

    async def enviar(n, t):
        enviadas.append(t)
    a = Atendimento(enviar, None, None, f)
    a.sessoes[NUM] = s
    asyncio.run(a.processar(txt("oi de novo")))
    assert a.sessoes[NUM].etapa == Etapa.NOME and "Meg" in enviadas[0]
