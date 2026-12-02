"""Serviço SGP: recebe os webhooks da Evolution API e conduz o atendimento."""
import logging

from fastapi import BackgroundTasks, FastAPI, Request

from . import evolution
from .conversa import Atendimento
from .mensagem import extrair

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sgp")

app = FastAPI(title="Serviço SGP")
atendimento = Atendimento(evolution.enviar_texto, evolution.baixar_midia, evolution.foto_perfil)


async def _processar(m):
    try:
        await atendimento.processar(m)
    except Exception:
        log.exception("erro ao processar mensagem de %s", m.numero[-4:])


@app.post("/webhook/evolution")
async def webhook(request: Request, tarefas: BackgroundTasks):
    m = extrair(await request.json())
    if m:
        # Responde rápido à Evolution e processa em segundo plano.
        tarefas.add_task(_processar, m)
    return {"ok": True}


@app.get("/saude")
async def saude():
    return {"status": "ok"}
