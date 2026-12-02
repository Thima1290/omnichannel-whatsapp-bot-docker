"""Serviço SGP: recebe os webhooks da Evolution API e conduz o atendimento."""
import logging

from fastapi import BackgroundTasks, FastAPI, Request

from . import evolution
from .agente import AtendimentoIA
from .config import settings
from .conversa import Atendimento
from .mensagem import extrair

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sgp")

app = FastAPI(title="Serviço SGP")
_partes = (evolution.enviar_texto, evolution.baixar_midia, evolution.foto_perfil)
if settings.modo_atendimento == "agente" and settings.groq_api_key:
    atendimento = AtendimentoIA(*_partes)
    log.info("modo de atendimento: agente (IA conversando)")
else:
    atendimento = Atendimento(*_partes)
    log.info("modo de atendimento: roteiro")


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
